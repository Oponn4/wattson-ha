"""Tests der Niedrig-SOC-Warnung (UC1).

Gewarnt wird einmal je Tiefstand und nur, wenn kein Kabel steckt. Der Merker
wird persistiert, damit ein HA-Neustart keine zweite Warnung auslöst
(so geschehen am 2026-12-12: drei Meldungen für eine Fahrt, zwei davon mit
Kabel dran nach zwei HA-Neustarts).
"""
from __future__ import annotations

from conftest import const, forecast

due = forecast.low_soc_warning_due
SCHWELLE = const.SOC_WARNUNG


def d(**over):
    base = {"car_soc": SCHWELLE - 5, "car_plugged": False, "threshold": SCHWELLE, "notified": False}
    return due(**{**base, **over})


def test_unter_schwelle_ohne_kabel_warnt_einmal():
    erst = d()
    assert erst.send is True
    assert erst.notified is True
    zweit = d(notified=erst.notified)
    assert zweit.send is False
    assert zweit.notified is True


def test_mit_kabel_keine_warnung():
    got = d(car_plugged=True)
    assert got.send is False
    assert got.notified is False


def test_abgesteckt_bei_weiter_niedrigem_stand_warnt_dann():
    angesteckt = d(car_plugged=True)
    abgesteckt = d(car_plugged=False, notified=angesteckt.notified)
    assert abgesteckt.send is True


def test_neustart_mit_persistiertem_merker_warnt_nicht_erneut():
    # Merker kommt aus dem Store, nicht aus dem Speicher des Vorlaufs.
    got = d(notified=True)
    assert got.send is False
    assert got.notified is True


def test_ueber_schwelle_setzt_zurueck():
    got = d(car_soc=SCHWELLE, notified=True)
    assert got.send is False
    assert got.notified is False


def test_nach_ruecksetzen_neuer_tiefstand_warnt_wieder():
    hoch = d(car_soc=SCHWELLE + 10, notified=True)
    tief = d(notified=hoch.notified)
    assert tief.send is True


def test_unbekannter_soc_aendert_nichts():
    for merker in (True, False):
        got = d(car_soc=0, notified=merker)
        assert got.send is False
        assert got.notified is merker


def test_negativprobe_knapp_ueber_schwelle_keine_warnung():
    got = d(car_soc=SCHWELLE + 0.5)
    assert got.send is False
