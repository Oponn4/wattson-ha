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


# ── Teuerstes Fenster liegt auf „jetzt" (v0.20.35) ────────────────────────────
# Absicht (Christian 05.12.2026): Der T300 heizt in den teuersten Stunden nicht.
# UC4a senkt dafür auf T300_TEMP_TEUER, solange `now` im teuersten 2h-Fenster
# liegt. Bei fallenden Abendpreisen wandert das Fenster mit „jetzt" mit, die
# Absenkung hält bis die Preise wieder steigen oder flach werden — gewollt.

most_expensive_window = forecast.most_expensive_window
is_in_window = forecast.is_in_window
viertelstunde_start = preisquelle.viertelstunde_start


def _abend_04_12():
    """Signalpreise 04.12.2026 ab 15:15 (Nord Pool, Tibber-Niveau, gerundet)."""
    preise = [0.93, 0.95, 0.98, 1.00, 1.02, 1.04, 1.01, 0.98, 0.96, 0.94, 0.92,
              0.90, 0.88, 0.86, 0.83, 0.80, 0.77, 0.74, 0.71, 0.68, 0.65, 0.62,
              0.60, 0.58, 0.56, 0.55, 0.54, 0.53, 0.52, 0.51, 0.50, 0.49, 0.48,
              0.47, 0.46, 0.45, 0.44, 0.43, 0.42, 0.41, 0.40, 0.40, 0.40, 0.40,
              0.41, 0.42, 0.43, 0.44, 0.45, 0.46, 0.47, 0.48]
    return _tag(preise, start=datetime(2026, 12, 4, 15, 15, tzinfo=TZ))


def test_teuerstes_fenster_wandert_bei_fallenden_preisen_mit():
    slots = _abend_04_12()
    # Ab Preisspitze (16:30) bis in den Abend: jedes Tick liegt im Fenster
    for minuten in range(75, 6 * 60, 15):
        now = slots[0].start + timedelta(minutes=minuten, seconds=50)
        laufend = [s for s in slots if s.end > now]
        w = most_expensive_window(laufend, 120, now, lookahead_hours=12)
        assert w is not None
        assert is_in_window(now, w[0], w[1]), now


def test_teuerstes_fenster_vor_der_spitze_in_der_zukunft():
    slots = _abend_04_12()
    now = slots[0].start + timedelta(minutes=1)   # 15:16, Preise steigen noch
    w = most_expensive_window(slots, 120, now, lookahead_hours=12)
    assert w[0] > now
    assert not is_in_window(now, w[0], w[1])


def test_ohne_laufenden_slot_nie_im_fenster():
    """Der alte Fehler: Vorhersage ab der nächsten Viertelstunde."""
    slots = _abend_04_12()
    for minuten in range(75, 6 * 60, 15):
        now = slots[0].start + timedelta(minutes=minuten, seconds=50)
        ohne_laufenden = [s for s in slots if s.start > now]
        w = most_expensive_window(ohne_laufenden, 120, now, lookahead_hours=12)
        assert not is_in_window(now, w[0], w[1])


def test_viertelstunde_start():
    assert viertelstunde_start(datetime(2026, 12, 5, 16, 32, 59, 7, tzinfo=TZ)) == \
        datetime(2026, 12, 5, 16, 30, tzinfo=TZ)
    assert viertelstunde_start(datetime(2026, 12, 5, 16, 45, tzinfo=TZ)) == \
        datetime(2026, 12, 5, 16, 45, tzinfo=TZ)
    # Mit dem Start der laufenden Viertelstunde ist der laufende Slot dabei
    now = datetime(2026, 12, 4, 17, 3, 1, tzinfo=TZ)
    slots = [s for s in _abend_04_12() if s.start >= viertelstunde_start(now)]
    assert slots[0].start <= now < slots[0].end


def test_nordpool_ortszeit():
    resp = {"GER": [{"start": "2026-12-04T14:15:00+00:00", "price": 700}]}
    slot = parse_nordpool_response(resp, "GER", TZ)[0]
    assert slot.start.strftime("%H:%M") == "15:15"
    assert slot.start == datetime(2026, 12, 4, 15, 15, tzinfo=TZ)
