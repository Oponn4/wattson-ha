"""Preisquelle: Tibber (dynamischer Tarif) oder Festpreis mit Börsensignal.

Hintergrund (Dezember 2026): Über den Winter liefert ein Festpreistarif den
Strom (jede Viertelstunde kostet gleich viel). Tibber liefert dann keine
Preise mehr. Wattson soll trotzdem netzdienlich verschieben: Auto und T300
laden weiter in günstigen Börsenstunden. Das kostet uns nichts extra und
entlastet das Netz.

Darum zwei Größen, die vorher dieselbe waren:

* **Signalpreis** — woran Wattson Lasten ausrichtet. Im Festpreis-Zeitraum
  aus dem Day-Ahead-Börsenpreis (Nord Pool, Gebiet DE-LU) auf Tibber-Niveau
  umgerechnet, damit alle Schwellen in Cent (EEG 11,1 ct, Ladeschwelle,
  UC14-Spread) dieselbe Bedeutung behalten.
* **Kostenpreis** — was eine Kilowattstunde aus dem Netz wirklich kostet.
  Im Festpreis-Zeitraum konstant. Aktionen, die nur über den Preisunterschied
  Geld sparen (UC14: Akku aus dem Netz laden), sind dann reiner Verlust und
  bleiben aus.

Reine Funktionen ohne HA-Abhängigkeit — testbar ohne Home Assistant.
"""
from __future__ import annotations

from datetime import datetime, tzinfo

from .forecast import PriceSlot

# Umrechnung Börse → Tibber-Niveau, gefittet auf unsere Tibber-Rechnungen
# Jan–Okt 2026: Endpreis ≈ 21,54 ct + 0,97 × Börsenpreis (ct/kWh netto),
# inkl. Grundgebühr-Anteil. Genau muss das nicht sein — es geht um die Lage
# der Schwellen, nicht um Abrechnung.
SIGNAL_SOCKEL_CT = 21.54
SIGNAL_FAKTOR    = 0.97

# Preisstufen aus der Rangposition des Slots im eigenen Tag. Tibbers Stufen
# messen gegen den Schnitt der Vortage (siehe const.py, 28.10.2026) — die
# Rangposition ist saisonfest und braucht keine Historie.
LEVEL_GRENZEN: tuple[tuple[float, str], ...] = (
    (0.2, "very_cheap"),
    (0.4, "cheap"),
    (0.6, "normal"),
    (0.8, "expensive"),
)
LEVEL_OBEN = "very_expensive"


def signal_eur_kwh(spot_eur_mwh: float) -> float:
    """Börsenpreis (EUR/MWh netto) → Signalpreis auf Tibber-Niveau (EUR/kWh)."""
    spot_ct = spot_eur_mwh / 10.0
    return round((SIGNAL_SOCKEL_CT + SIGNAL_FAKTOR * spot_ct) / 100.0, 5)


def parse_nordpool_response(
    response: dict | None, area: str, tz: tzinfo | None = None,
) -> list[PriceSlot]:
    """Antwort von `nordpool.get_price_indices_for_date` → PriceSlots (Signalpreis).

    Erwartet 15-min-Auflösung. Einträge ohne Start oder Preis werden übersprungen.
    Nord Pool liefert UTC; mit `tz` werden die Starts in Ortszeit umgerechnet,
    damit Uhrzeiten in Begründungen und Sensoren stimmen (05.12.2026: „teuerste
    2h 14:15–16:15" stand für 15:15–17:15 Ortszeit).
    """
    if not response:
        return []
    items = response.get(area)
    if not isinstance(items, list):
        return []
    slots: list[PriceSlot] = []
    for item in items:
        try:
            slots.append(PriceSlot(
                start=(datetime.fromisoformat(item["start"]).astimezone(tz)
                       if tz else datetime.fromisoformat(item["start"])),
                price=signal_eur_kwh(float(item["price"])),
            ))
        except (KeyError, ValueError, TypeError):
            continue
    slots.sort(key=lambda s: s.start)
    # Doppelte Starts (zwei Abrufe überlappen) entfernen, erster gewinnt
    eindeutig: list[PriceSlot] = []
    for s in slots:
        if eindeutig and eindeutig[-1].start == s.start:
            continue
        eindeutig.append(s)
    return eindeutig


def viertelstunde_start(now: datetime) -> datetime:
    """Beginn der laufenden Viertelstunde — Startpunkt jeder Preisabfrage.

    Der laufende Slot muss in der Vorhersage stehen, sonst liegt das teuerste
    Fenster nie auf „jetzt" (siehe `_fetch_tibber_forecast`).
    """
    return now.replace(minute=now.minute - now.minute % 15, second=0, microsecond=0)


def festpreis_aktiv(now: datetime, ab: datetime | None, bis: datetime | None) -> bool:
    """Liegt `now` im Festpreis-Zeitraum [ab, bis)? Ohne `ab` nie."""
    if ab is None:
        return False
    if now < ab:
        return False
    return bis is None or now < bis


def aktueller_slot(slots: list[PriceSlot], now: datetime) -> PriceSlot | None:
    for s in slots:
        if s.start <= now < s.end:
            return s
    return None


def rang_im_tag(slots: list[PriceSlot], now: datetime) -> float | None:
    """Rangposition des aktuellen Slots unter allen Slots desselben Kalendertags.

    0.0 = günstigster Slot des Tages, 1.0 = teuerster. None ohne aktuellen Slot.
    Gleiche Preise teilen sich den Rang (Mittelrang), damit ein flacher Tag
    bei 0.5 landet und nicht künstlich „günstig" oder „teuer" wirkt.
    """
    jetzt = aktueller_slot(slots, now)
    if jetzt is None:
        return None
    tag = jetzt.start.astimezone(now.tzinfo).date() if now.tzinfo else jetzt.start.date()
    preise = [
        s.price for s in slots
        if (s.start.astimezone(now.tzinfo).date() if now.tzinfo else s.start.date()) == tag
    ]
    if len(preise) < 2:
        return 0.5
    billiger = sum(1 for p in preise if p < jetzt.price)
    gleich = sum(1 for p in preise if p == jetzt.price) - 1
    return round((billiger + gleich / 2) / (len(preise) - 1), 4)


def level_aus_rang(rang: float | None) -> str:
    """Rangposition → Preisstufe im Tibber-Vokabular. Ohne Rang: normal."""
    if rang is None:
        return "normal"
    for grenze, level in LEVEL_GRENZEN:
        if rang < grenze:
            return level
    return LEVEL_OBEN
