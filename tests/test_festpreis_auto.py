"""Festpreis-Zeitraum: Auto immer auf 90 %, Zeitpunkt nach Börsensignal.

Anlass 27.12.2026: Auto mit 13 % angesteckt, Wattson setzte den Grundplan
„50 % bis 12:00". evcc kennt im Festpreis-Zeitraum nur den festen Preis und
legte die Slots so spät wie möglich statt in die günstigen Börsenstunden.
Christians Vorgabe: „Immer 90 %, nur die Zeiten (wenn sinnvoll) netzdienlich."

Seit v0.20.40 im Festpreis-Zeitraum:
- Ziel fest FESTPREIS_ZIEL_SOC, unabhängig vom evcc-Limit,
- kein Grundplan (Coordinator, `_run_baseline_plan`),
- unter BASELINE_FLOOR_SOC sofort laden (`reserve_soc`).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from conftest import const, forecast

decide = forecast.decide_charge_mode
ziel = forecast.charge_target_soc
threshold = forecast.charge_threshold_ct
PriceSlot = forecast.PriceSlot

BASE = {
    "car_connected": True,
    "plan_active": False,
    "plan_at_risk": False,
    "price_ct": 30.0,
    "threshold_ct": 20.0,
    "eeg_ct": const.EEG_VERGUETUNG_CT,
    "pv_surplus_w": 0,
    "car_soc": 13.0,
    "limit_soc": 90,
    "pv_surplus_min_w": const.UC6_SUN_SURPLUS_MIN_W,
    "current_mode": None,
    "threshold_band_ct": const.CHARGE_THRESHOLD_HYSTERESE_CT,
}


def mode(**over) -> str:
    return decide(**{**BASE, **over}).mode


def test_konstanten():
    assert const.FESTPREIS_ZIEL_SOC == 90
    assert const.BASELINE_FLOOR_SOC == 30


# ── Ziel ────────────────────────────────────────────────────────────────────

def test_festpreis_ziel_ignoriert_evcc_limit():
    """evcc setzt das Limit beim Abstecken auf 100 % zurück."""
    for limit in (100, 80, 50, None):
        assert ziel(festpreis=True, evcc_limit=limit, default=80,
                    festpreis_ziel=90) == 90


def test_ohne_festpreis_evcc_limit():
    assert ziel(festpreis=False, evcc_limit=70, default=80, festpreis_ziel=90) == 70
    assert ziel(festpreis=False, evcc_limit=None, default=80, festpreis_ziel=90) == 80


# ── Reserve ─────────────────────────────────────────────────────────────────

def test_unter_reserve_sofort():
    d = decide(**{**BASE, "reserve_soc": 30})
    assert d.mode == "now"
    assert "Reserve" in d.reason


def test_negativprobe_ohne_reserve_wartet():
    """Ohne Reserve (Tibber-Zeitraum) bleibt es beim Preisvergleich."""
    assert mode() == "pv"
    assert mode(reserve_soc=0) == "pv"


def test_ab_reserve_entscheidet_der_preis():
    assert mode(car_soc=30.0, reserve_soc=30) == "pv"
    assert mode(car_soc=30.0, reserve_soc=30, price_ct=18.0) == "minpv"


def test_reserve_nur_mit_kabel():
    assert mode(car_connected=False, reserve_soc=30) == "pv"


# ── Zeitpunkt: mehr Bedarf, mehr Börsenstunden ──────────────────────────────

def test_ziel_90_holt_mehr_billige_stunden_als_50():
    """Die Schwelle wächst mit dem Bedarf: 13 → 90 % braucht mehr Slots als
    13 → 50 %, also liegt die Schwelle höher, bleibt aber unter dem Tagesmax."""
    tz = timezone(timedelta(hours=1))
    now = datetime(2026, 12, 27, 10, 0, tzinfo=tz)
    slots = [
        PriceSlot(start=now + timedelta(minutes=15 * i),
                  price=(20.0 + (i % 32)) / 100)
        for i in range(96)
    ]
    cap = 63
    kwh = lambda soc: (soc - 13) / 100 * cap
    t50 = threshold(slots, needed_kwh=kwh(50), power_kw=const.WALLBOX_POWER_KW,
                    now=now, until=now + timedelta(hours=24))
    t90 = threshold(slots, needed_kwh=kwh(90), power_kw=const.WALLBOX_POWER_KW,
                    now=now, until=now + timedelta(hours=24))
    assert t50 is not None and t90 is not None
    assert t90 > t50
    assert t90 < max(s.price for s in slots) * 100
