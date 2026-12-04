"""Preisquelle: Börsensignal + Festpreis-Zeitraum (Winter 2026/27)."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from conftest import forecast, preisquelle

PriceSlot = forecast.PriceSlot
aktueller_slot = preisquelle.aktueller_slot
festpreis_aktiv = preisquelle.festpreis_aktiv
level_aus_rang = preisquelle.level_aus_rang
parse_nordpool_response = preisquelle.parse_nordpool_response
rang_im_tag = preisquelle.rang_im_tag
signal_eur_kwh = preisquelle.signal_eur_kwh

TZ = ZoneInfo("Europe/Berlin")


def test_signal_auf_tibber_niveau():
    # 0 €/MWh → nur Sockel 21,54 ct
    assert signal_eur_kwh(0) == 0.2154
    # 700 €/MWh (70 ct netto, 04.12.2026 Nachmittag) → ~89 ct, Tibber zeigte 90,19
    assert abs(signal_eur_kwh(700) - 0.8944) < 1e-4


def test_signal_negativ_unter_eeg():
    # Stark negative Börse fällt unter die EEG-Schwelle 11,1 ct
    assert signal_eur_kwh(-120) * 100 < 11.1
    # Leicht negativ nicht
    assert signal_eur_kwh(-50) * 100 > 11.1


def test_parse_nordpool():
    resp = {"GER": [
        {"start": "2026-12-04T23:15:00+00:00", "end": "x", "price": 304},
        {"start": "2026-12-04T23:00:00+00:00", "end": "x", "price": 322.94},
        {"start": "2026-12-04T23:00:00+00:00", "end": "x", "price": 1},   # Dublette
        {"start": "kaputt", "price": 1},
        {"price": 5},
    ]}
    slots = parse_nordpool_response(resp, "GER")
    assert [s.start.minute for s in slots] == [0, 15]
    assert slots[0].price == signal_eur_kwh(322.94)


def test_parse_nordpool_leer_und_falsches_gebiet():
    assert parse_nordpool_response(None, "GER") == []
    assert parse_nordpool_response({}, "GER") == []
    assert parse_nordpool_response({"FR": []}, "GER") == []


def test_festpreis_zeitraum():
    ab = datetime(2026, 12, 18, tzinfo=TZ)
    bis = datetime(2027, 4, 1, tzinfo=TZ)
    assert not festpreis_aktiv(datetime(2026, 12, 17, 23, 59, tzinfo=TZ), ab, bis)
    assert festpreis_aktiv(datetime(2026, 12, 18, 0, 0, tzinfo=TZ), ab, bis)
    assert festpreis_aktiv(datetime(2027, 3, 31, 23, 59, tzinfo=TZ), ab, bis)
    assert not festpreis_aktiv(datetime(2027, 4, 1, 0, 0, tzinfo=TZ), ab, bis)
    assert not festpreis_aktiv(datetime(2027, 1, 1, tzinfo=TZ), None, bis)
    assert festpreis_aktiv(datetime(2030, 1, 1, tzinfo=TZ), ab, None)


def _tag(preise, start=datetime(2026, 12, 20, 0, 0, tzinfo=TZ)):
    return [PriceSlot(start=start + timedelta(minutes=15 * i), price=p)
            for i, p in enumerate(preise)]


def test_rang_billigster_und_teuerster():
    slots = _tag([0.3, 0.5, 0.4, 0.9])
    t0 = slots[0].start
    assert rang_im_tag(slots, t0 + timedelta(minutes=1)) == 0.0
    assert rang_im_tag(slots, t0 + timedelta(minutes=46)) == 1.0


def test_rang_flacher_tag_ist_mitte():
    slots = _tag([0.36] * 96)
    assert rang_im_tag(slots, slots[10].start) == 0.5
    assert level_aus_rang(0.5) == "normal"


def test_rang_nur_eigener_tag():
    # Folgetag mit sehr billigen Preisen darf den heutigen Rang nicht verschieben
    heute = _tag([0.5, 0.6])
    morgen = _tag([0.1, 0.1], start=datetime(2026, 12, 21, 0, 0, tzinfo=TZ))
    assert rang_im_tag(heute + morgen, heute[0].start) == 0.0


def test_rang_ohne_aktuellen_slot():
    slots = _tag([0.3, 0.4])
    assert rang_im_tag(slots, datetime(2026, 12, 25, tzinfo=TZ)) is None
    assert level_aus_rang(None) == "normal"
    assert aktueller_slot([], datetime(2026, 12, 25, tzinfo=TZ)) is None


def test_rang_utc_slots_lokaler_tag():
    # Nord Pool liefert UTC; der lokale Tag beginnt 23:00 UTC am Vortag
    start = datetime(2026, 12, 19, 23, 0, tzinfo=timezone.utc)
    slots = [PriceSlot(start=start + timedelta(minutes=15 * i), price=p)
             for i, p in enumerate([0.9, 0.2, 0.5])]
    now = datetime(2026, 12, 20, 0, 1, tzinfo=TZ)   # = 23:01 UTC, erster Slot
    assert rang_im_tag(slots, now) == 1.0


def test_level_grenzen():
    assert level_aus_rang(0.0) == "very_cheap"
    assert level_aus_rang(0.2) == "cheap"
    assert level_aus_rang(0.59) == "normal"
    assert level_aus_rang(0.6) == "expensive"
    assert level_aus_rang(0.8) == "very_expensive"
    assert level_aus_rang(1.0) == "very_expensive"
