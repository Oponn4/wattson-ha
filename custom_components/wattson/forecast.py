"""Wattson Forecast — Helpers zum Analysieren von Preis-/PV-Vorhersagen."""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, tzinfo

from .const import ALL_DAY_DEPARTURE_HOUR, TRIP_ARRIVAL_RESERVE_SOC


@dataclass(frozen=True)
class PriceSlot:
    start: datetime  # tz-aware
    price: float     # EUR/kWh

    @property
    def end(self) -> datetime:
        return self.start + timedelta(minutes=15)


def parse_tibber_response(response: dict | None) -> list[PriceSlot]:
    """Parse dict von tibber.get_prices in sortierte PriceSlot-Liste."""
    if not response:
        return []
    prices = response.get("prices", {})
    slots: list[PriceSlot] = []
    for home_data in prices.values():
        if not isinstance(home_data, list):
            continue
        for item in home_data:
            try:
                slots.append(PriceSlot(
                    start=datetime.fromisoformat(item["start_time"]),
                    price=float(item["price"]),
                ))
            except (KeyError, ValueError, TypeError):
                continue
    slots.sort(key=lambda s: s.start)
    return slots


def upcoming_slots(
    slots: list[PriceSlot], now: datetime, hours: int
) -> list[PriceSlot]:
    """Slots die ab now bis now+hours laufen oder beginnen."""
    cutoff = now + timedelta(hours=hours)
    return [s for s in slots if s.end > now and s.start < cutoff]


def _best_window(
    slots: list[PriceSlot],
    duration_minutes: int,
    now: datetime,
    lookahead_hours: int,
    prefer_low: bool,
) -> tuple[datetime, datetime, float] | None:
    window_size = duration_minutes // 15
    if window_size < 1:
        return None
    upcoming = upcoming_slots(slots, now, lookahead_hours)
    if len(upcoming) < window_size:
        return None
    best_avg: float | None = None
    best_idx = 0
    for i in range(len(upcoming) - window_size + 1):
        window = upcoming[i:i + window_size]
        avg = sum(s.price for s in window) / window_size
        if best_avg is None or (avg < best_avg if prefer_low else avg > best_avg):
            best_avg = avg
            best_idx = i
    if best_avg is None:
        return None
    return (
        upcoming[best_idx].start,
        upcoming[best_idx + window_size - 1].end,
        best_avg,
    )


def cheapest_window(
    slots: list[PriceSlot], duration_minutes: int, now: datetime,
    lookahead_hours: int = 12,
) -> tuple[datetime, datetime, float] | None:
    return _best_window(slots, duration_minutes, now, lookahead_hours, prefer_low=True)


def most_expensive_window(
    slots: list[PriceSlot], duration_minutes: int, now: datetime,
    lookahead_hours: int = 12,
) -> tuple[datetime, datetime, float] | None:
    return _best_window(slots, duration_minutes, now, lookahead_hours, prefer_low=False)


def is_in_window(now: datetime, start: datetime, end: datetime) -> bool:
    return start <= now < end


def humidex(temp_c: float, rh_pct: float) -> float:
    """Gefühlte-Temperatur nach Humidex (Kanada). Robust für 0-100% RH und alle T.

    Formel: humidex = T + 0.5555 × (e − 10), e = 6.11 × exp(5417.7530 × (1/273.16 − 1/Td))
    Mit Dewpoint Td aus Magnus-Approx.
    """
    if rh_pct <= 0 or temp_c < -40:
        return temp_c
    rh = max(1.0, min(100.0, rh_pct)) / 100.0
    # Magnus dewpoint
    a, b = 17.27, 237.7
    alpha = (a * temp_c) / (b + temp_c) + math.log(rh)
    td = (b * alpha) / (a - alpha)
    # Wasserdampfdruck am Dewpoint (hPa)
    td_k = td + 273.15
    e = 6.11 * math.exp(5417.7530 * (1.0/273.16 - 1.0/td_k))
    return temp_c + 0.5555 * (e - 10.0)


def consecutive_cheap_minutes_from_now(
    slots: list[PriceSlot], now: datetime, max_price_eur_kwh: float,
) -> int:
    """Wie viele Minuten ab `now` durchgängig unter `max_price_eur_kwh` bleiben.

    Wenn der aktuelle (now-überdeckende) Slot bereits teurer ist: 0.
    Stoppt beim ersten Slot, der den Schwellwert überschreitet. Verwendet für
    UC14 Netzladen-Fenster-Detection.
    """
    sorted_slots = sorted(slots, key=lambda s: s.start)
    consecutive = 0
    started = False
    for slot in sorted_slots:
        if slot.end <= now:
            continue
        if slot.price > max_price_eur_kwh:
            break
        # Erster relevanter Slot: zähle nur den verbleibenden Teil bis end
        if not started:
            remaining = (slot.end - now).total_seconds() / 60
            consecutive += max(0, int(remaining))
            started = True
        else:
            consecutive += 15
    return consecutive


def parse_event_start(
    start_raw: object, tz: tzinfo | None, all_day_hour: int = ALL_DAY_DEPARTURE_HOUR,
) -> datetime | None:
    """Event-Start aus HA-Calendar-Response in tz-aware datetime.

    HA liefert zwei Formate: getimte Events als ISO-String mit Offset
    ("2026-07-26T12:00:00+02:00"), Ganztags-Events als reines Datum
    ("2026-07-26"). `fromisoformat` wirft beim Datum NICHT, sondern gibt ein
    naives datetime zurück — ein späterer Vergleich mit tz-aware `now` würfe
    dann TypeError. Darum hier immer tz-aware normalisieren.

    Ganztags-Events haben keine Abfahrtszeit. Statt sie zu verwerfen (echte
    Fahrten gingen verloren) wird `all_day_hour` lokal angenommen — früh genug,
    dass eher zu zeitig als zu spät geladen wird.
    """
    if not isinstance(start_raw, str) or not start_raw:
        return None
    try:
        parsed = datetime.fromisoformat(start_raw.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    if parsed.tzinfo is None:
        is_date_only = "T" not in start_raw
        if is_date_only:
            parsed = parsed.replace(hour=all_day_hour)
        parsed = parsed.replace(tzinfo=tz)
    return parsed


def event_key(ev: dict, tz: tzinfo | None) -> str:
    """Stabiler Schlüssel für einen Kalendertermin.

    Bevorzugt die uid des Kalenders. Fehlt sie (manche Quellen liefern keine),
    dient normalisierter Start + Titel als Ersatz. Die Normalisierung ist
    wichtig: Rohdaten nennen Ganztags-Termine "2026-07-26", der ausgewertete
    Kandidat dagegen "2026-07-26T08:00:00+02:00". Ohne gemeinsame Funktion
    gingen beide Seiten auseinander und ein gültiger Fahrplan würde als
    „Termin verschwunden" gelöscht.
    """
    uid = ev.get("uid")
    if uid:
        return str(uid)
    start = parse_event_start(ev.get("start"), tz)
    start_part = start.isoformat() if start else str(ev.get("start"))
    return f"{start_part}:{ev.get('summary', '?')}"


def next_relevant_event(
    events: list[dict], now: datetime, skip_keywords: tuple[str, ...]
) -> dict | None:
    """Erstes Event mit nutzbarem Location-Feld in der Zukunft.

    events: Liste von HA-Calendar-Events (jeweils dict mit start/end/summary/location/uid)
    Format der Service-Response: {"events": [{"start": "...", "summary": "...", "location": "..."}]}
    """
    relevant = relevant_events(events, now, skip_keywords)
    return relevant[0] if relevant else None


def relevant_events(
    events: list[dict], now: datetime, skip_keywords: tuple[str, ...]
) -> list[dict]:
    """Alle zukünftigen Events mit nutzbarer Location, nach Start sortiert.

    Jedes Event bekommt `_start_dt` (tz-aware) angehängt. Unparsbare Starts
    werden übersprungen, damit ein kaputtes Event nicht den Tick reißt.
    """
    skip_lower = tuple(k.lower() for k in skip_keywords)
    relevant: list[dict] = []
    for ev in events:
        loc = (ev.get("location") or "").strip()
        if not loc:
            continue
        if any(kw in loc.lower() for kw in skip_lower):
            continue
        start_dt = parse_event_start(ev.get("start"), now.tzinfo)
        if start_dt is None or start_dt <= now:
            continue
        relevant.append({**ev, "_start_dt": start_dt})
    relevant.sort(key=lambda e: e["_start_dt"])
    return relevant


def calculate_required_soc(
    distance_km: float,
    consumption_kwh_100km: float,
    capacity_kwh: float,
    safety_margin_percent: int,
    round_step: int = 5,
    arrival_reserve_percent: int = TRIP_ARRIVAL_RESERVE_SOC,
) -> int:
    """SOC% nötig für Hin+Rückfahrt + Puffer, gerundet auf round_step%.

    Der Puffer ist RELATIV zur Fahrt (v0.20.5). Vorher wurden die Prozentpunkte
    fix aufgeschlagen, und das skalierte falsch herum: „Sonjas Eltern kommen"
    (4 km, 2,6 % Fahrstrom) verlangte 35 % SOC, während 100 km mit denselben
    30 Punkten auskommen mussten. Umweg, Stau und Kälte wachsen aber mit der
    Strecke. Fix bleibt nur `arrival_reserve_percent`: was nach der Rückkehr
    im Akku stehen soll.
    """
    energy_needed_kwh = (distance_km * 2.0) * consumption_kwh_100km / 100.0
    soc_pct = (energy_needed_kwh / capacity_kwh) * 100.0
    soc_with_margin = soc_pct * (1.0 + safety_margin_percent / 100.0)
    soc_with_margin += arrival_reserve_percent
    soc_with_margin = max(soc_with_margin, 5)
    soc_with_margin = min(soc_with_margin, 100)
    # Aufrunden auf round_step. math.ceil, nicht der Integer-Trick
    # `(x + step - 1) // step` — der rundet bei Fließkomma-Resten unter 1 ab
    # (90.1 ergab 90 statt 95) und hat damit knappe Fahrten zu knapp geplant.
    return min(int(math.ceil(soc_with_margin / round_step) * round_step), 100)


@dataclass(frozen=True)
class TripCandidate:
    """Ein auswertbarer Kalender-Termin: Route bekannt, SOC-Bedarf gerechnet."""
    title: str
    location: str
    calendar: str
    start: datetime          # tz-aware, Termin-BEGINN (nicht Abfahrt)
    distance_km: float       # einfache Strecke
    required_soc: int        # für Hin+Rück inkl. Marge
    uid: str = ""
    travel_minutes: int = 0  # einfache Fahrzeit laut Routing

    def satisfied_by(self, car_soc: float) -> bool:
        return car_soc >= self.required_soc

    def departure(self, ready_buffer_minutes: int) -> datetime:
        """Spätester Zeitpunkt, zu dem das Auto geladen dastehen muss.

        Termin-Beginn minus Fahrzeit minus Fertigmach-Puffer. Ohne die
        Fahrzeit zielte der Ladeplan auf den Termin-Beginn — bei 71 min
        Anfahrt wäre das Auto erst fertig, wenn man längst unterwegs ist.
        """
        return self.start - timedelta(
            minutes=self.travel_minutes + ready_buffer_minutes
        )


@dataclass(frozen=True)
class BindingTrip:
    """Ergebnis der Trip-Auswahl.

    `deadline_trip` gibt die Zeit vor (früheste ungedeckte Fahrt),
    `required_soc` das Ziel (Maximum über alle ungedeckten Fahrten).
    Beide können aus verschiedenen Terminen stammen: steht morgens eine
    kleine und abends eine große Fahrt an, wird vor der kleinen schon auf
    das große Ziel geladen.
    """
    deadline_trip: TripCandidate
    required_soc: int
    soc_driver: TripCandidate    # Termin, der required_soc diktiert


def select_binding_trip(
    candidates: list[TripCandidate], car_soc: float
) -> BindingTrip | None:
    """Bindende Ladeanforderung über ALLE anstehenden Fahrten.

    Vorher wurde nur der zeitlich nächste Termin betrachtet — reichte dessen
    SOC, brach die Planung ab und spätere, größere Fahrten blieben unsichtbar
    (Vorfall 2026-07-25: „Tennis" 6 km maskierte eine 100-km-Fahrt am Folgetag).

    None, wenn keine Fahrt zusätzliche Ladung braucht.

    Vereinfachung: der Verbrauch der früheren Fahrten wird nicht vom SOC der
    späteren abgezogen. Das Ziel ist damit eher zu hoch als zu niedrig; nach
    jeder Fahrt rechnet der nächste Tick ohnehin neu.
    """
    unsatisfied = [c for c in candidates if not c.satisfied_by(car_soc)]
    if not unsatisfied:
        return None
    deadline_trip = min(unsatisfied, key=lambda c: c.start)
    soc_driver = max(unsatisfied, key=lambda c: c.required_soc)
    return BindingTrip(
        deadline_trip=deadline_trip,
        required_soc=soc_driver.required_soc,
        soc_driver=soc_driver,
    )


def charge_target_soc(
    *, festpreis: bool, evcc_limit: int | None, default: int, festpreis_ziel: int,
) -> int:
    """Ladeziel für UC6.

    Festpreis (v0.20.40): immer `festpreis_ziel` — evcc setzt sein Limit beim
    Abstecken auf 100 % zurück, das Ziel soll davon nicht abhängen. Sonst das
    evcc-Limit, ohne Wert `default`.
    """
    if festpreis:
        return festpreis_ziel
    return evcc_limit or default


def baseline_plan_needed(
    *,
    car_soc: float,
    candidates: list[TripCandidate],
    baseline_soc: int,
    floor_soc: int,
) -> bool:
    """Braucht es den Grundplan überhaupt noch?

    Der Grundplan ist ein Boden, keine Optimierung: er kennt den Strompreis
    nicht und zog bis v0.20.4 jeden Morgen stur auf `baseline_soc`. Am
    15.08.2026 um 06:02 hieß das 11 kW aus dem Netz zu 37,5 ct, um von 48 auf
    51 % zu kommen — obwohl die einzige Fahrt des Tages (13 km) 40 % brauchte
    und mittags 18 ct anstanden.

    Sind alle bekannten Fahrten vom aktuellen SOC gedeckt, ist der Boden
    überflüssig und der Preis darf entscheiden (UC6 lädt dann im Billigfenster).
    `floor_soc` bleibt als harte Reserve darunter: die Kandidatenliste kennt nur
    den Kalender, nicht die Spontanfahrt.

    Als reine Funktion herausgezogen — der Coordinator importiert Home
    Assistant und ist in den Tests nicht ladbar.
    """
    if car_soc >= baseline_soc:
        return False
    if car_soc < floor_soc:
        return True
    if not candidates:
        # Ohne Kalendereintrag sagt nichts, dass der SOC reicht — Boden bleibt.
        return True
    return any(not c.satisfied_by(car_soc) for c in candidates)


def baseline_ready_time(
    *,
    now: datetime,
    ready_hour: int,
    fixed_departures: list[datetime],
    buffer_minutes: int,
) -> tuple[datetime, datetime | None]:
    """Zielzeit des Grundplans und die feste Abfahrt, die sie bestimmt.

    Standard ist die nächste `ready_hour` (12:00). Bis dahin sucht evcc die
    günstigsten Slots — und legt sie bevorzugt in den Vormittag, wenn dort die
    Sonne den Preis drückt. Fährt das Auto vorher regelmäßig weg (Schulweg um
    07:05), lädt es also nach der Abfahrt. Am 13.11.2026 genau so passiert:
    Grundplan „50 % bis 12:00", ein Slot um 23:45, Abfahrt mit 28 %.

    Liegt eine feste Abfahrt vor der Standard-Zielzeit, gewinnt sie, minus
    `buffer_minutes` (wie beim Termin-Fahrplan). Abfahrten, deren Puffer schon
    angebrochen ist, zählen nicht: dafür bleibt keine Ladezeit, und eine
    Zielzeit in der Vergangenheit nimmt evcc nicht an.

    Rückgabe: (Zielzeit, maßgebliche Abfahrt oder None).
    """
    ready = now.replace(hour=ready_hour, minute=0, second=0, microsecond=0)
    if ready <= now:
        ready += timedelta(days=1)
    buffer = timedelta(minutes=buffer_minutes)
    candidates = sorted(
        d for d in fixed_departures if now < d - buffer < ready
    )
    if not candidates:
        return ready, None
    return candidates[0] - buffer, candidates[0]


SLOT_HOURS = 0.25  # PriceSlot-Länge


@dataclass(frozen=True)
class ChargePlanWindow:
    """Wann muss das Auto spätestens hängen, damit günstig geladen werden kann."""
    slots_needed: int
    best_cost_eur: float           # billigstmöglich bei Anstecken jetzt
    cost_now_eur: float            # = best_cost_eur (Referenz für Meldungen)
    price_deadline: datetime | None  # spätestes Anstecken im Toleranzrahmen
    latest_feasible: datetime | None  # spätestes Anstecken, das energetisch reicht
    truncated: bool                # Forecast reicht nicht bis zur Abfahrt

    def extra_cost_eur(self, cost_eur: float) -> float:
        return max(0.0, cost_eur - self.best_cost_eur)


def _cheapest_n_cost(
    slots: list[PriceSlot], start: datetime, end: datetime, n: int, kwh_per_slot: float,
) -> float | None:
    """Kosten der n günstigsten Slots in [start, end). None wenn zu wenige."""
    window = [s for s in slots if s.start >= start and s.end <= end]
    if len(window) < n:
        return None
    cheapest = sorted(s.price for s in window)[:n]
    return sum(p * kwh_per_slot for p in cheapest)


def plan_charge_window(
    slots: list[PriceSlot],
    now: datetime,
    departure: datetime,
    energy_kwh: float,
    power_kw: float,
    tolerance_eur_per_kwh: float,
) -> ChargePlanWindow | None:
    """Preis-Deadline fürs Anstecken bestimmen.

    Der Abstand zur Abfahrt ist als Trigger untauglich: liegt das billige
    Fenster 17 h vor der Abfahrt (Sommer-PV-Kurve) und die Nacht doppelt so
    teuer, ist eine „6 h vorher"-Erinnerung wertlos. Maßgeblich ist, wann die
    letzte noch bezahlbare Slot-Kombination wegfällt.

    Vorgehen: n = benötigte Slots. Referenz sind die n günstigsten Slots von
    jetzt bis Abfahrt. Dann vorwärts scannen — spätestes Anstecken, bei dem die
    n günstigsten des Restfensters nicht mehr als `tolerance_eur_per_kwh`
    teurer sind, ist die Deadline. Die Kostenfunktion steigt monoton, weil ein
    späterer Start nur Slots verlieren kann.

    None, wenn Abfahrt vergangen, keine Preise bekannt oder die Energie schon
    ab jetzt nicht mehr reinpasst.
    """
    if departure <= now or energy_kwh <= 0 or power_kw <= 0:
        return None
    kwh_per_slot = power_kw * SLOT_HOURS
    if kwh_per_slot <= 0:
        return None
    n = math.ceil(energy_kwh / kwh_per_slot)
    if n < 1:
        return None

    usable = sorted(
        (s for s in slots if s.end > now and s.start < departure),
        key=lambda s: s.start,
    )
    if not usable:
        return None
    horizon_end = usable[-1].end
    effective_end = min(departure, horizon_end)
    truncated = horizon_end < departure

    best = _cheapest_n_cost(usable, usable[0].start, effective_end, n, kwh_per_slot)
    if best is None:
        # Energie passt schon ab jetzt nicht mehr in die bekannten Slots
        return ChargePlanWindow(
            slots_needed=n, best_cost_eur=0.0, cost_now_eur=0.0,
            price_deadline=None, latest_feasible=None, truncated=truncated,
        )

    tolerance_total = tolerance_eur_per_kwh * energy_kwh
    price_deadline: datetime | None = None
    latest_feasible: datetime | None = None
    for slot in usable:
        cost = _cheapest_n_cost(usable, slot.start, effective_end, n, kwh_per_slot)
        if cost is None:
            break  # ab hier passt die Energie nicht mehr — Fenster zu klein
        latest_feasible = slot.start
        if cost - best <= tolerance_total:
            price_deadline = slot.start

    return ChargePlanWindow(
        slots_needed=n,
        best_cost_eur=best,
        cost_now_eur=best,
        price_deadline=price_deadline,
        latest_feasible=latest_feasible,
        truncated=truncated,
    )


def cost_from(
    slots: list[PriceSlot], start: datetime, departure: datetime,
    slots_needed: int, power_kw: float,
) -> float | None:
    """Was das Laden kostet, wenn erst ab `start` angesteckt wird."""
    usable = [s for s in slots if s.end > start and s.start < departure]
    if not usable:
        return None
    return _cheapest_n_cost(
        usable, min(s.start for s in usable), departure,
        slots_needed, power_kw * SLOT_HOURS,
    )


def pull_out_of_quiet_hours(
    when: datetime, quiet_start_h: int, quiet_end_h: int
) -> datetime:
    """Meldezeit aus der Nachtruhe nach VORNE ziehen, nicht unterdrücken.

    Eine Erinnerung, die um 03:30 fällig wäre, muss um 21:59 raus — sonst
    verschluckt die Nachtruhe genau die nachtkritischen Fälle (Billigfenster
    liegt nachts). Ein einfaches „in Nachtruhe → return" wäre hier fatal.
    """
    hour = when.hour
    in_quiet = hour >= quiet_start_h or hour < quiet_end_h
    if not in_quiet:
        return when
    boundary = when.replace(hour=quiet_start_h, minute=0, second=0, microsecond=0)
    if hour < quiet_end_h:
        boundary -= timedelta(days=1)   # frühmorgens → Grenze war am Vorabend
    return boundary - timedelta(minutes=1)


@dataclass(frozen=True)
class ChargeDecision:
    """Ergebnis der Lademodus-Entscheidung."""
    mode: str      # "now" | "minpv" | "pv"
    reason: str


def deadband_hold(
    *,
    value: float,
    threshold: float,
    band: float,
    active: bool,
    direction: str = "above",
    strict: bool = False,
) -> bool:
    """Schwellenvergleich mit Totband — der laufende Zustand ist das Gedächtnis.

    Das gemeinsame Muster hinter drei Vorfällen im Juli 2026, die alle gleich
    aussahen: ein blankes `>=`/`<=` gegen eine Schwelle, alle 5 Minuten neu
    ausgewertet, und ein Signal, das genau darum herum pendelt.

    * UC12 (27.07.): Abluft pendelte um die Hitze-Schwelle, Kühlung sägte
    * UC6  (28.07.): die *Schwelle* wanderte um den Preis, Lademodus kippte
    * UC14 (29.07.): EMHASS `p_batt` fiel kurz auf 0 und zurück

    Einschalten passiert immer an der nackten Schwelle; das Band verbreitert
    nur den Ausstieg. Andersherum würde es die Reaktion verschleppen.

    `direction="above"`  aktiv ab `value >= threshold`, aus unter `threshold - band`
    `direction="below"`  aktiv ab `value <= threshold`, aus über `threshold + band`
    `strict=True`        macht aus `>=`/`<=` ein `>`/`<` — UC14 braucht das, weil
                         `p_batt == 0` dort ausdrücklich "nicht laden" heißt.

    Wichtig: ein Band allein reicht nicht, wenn das Signal auf dem Sperrwert
    stehen bleiben kann. Dann hält es ewig. Für solche Fälle gehört eine
    Zähler-Kappe dazu, siehe `grid_charge_holds`.
    """
    if direction == "above":
        limit = threshold - band if active else threshold
        return value > limit if strict else value >= limit
    limit = threshold + band if active else threshold
    return value < limit if strict else value <= limit


def grid_charge_holds(
    *,
    p_batt_w: float,
    band_w: float,
    active: bool,
    nonneg_ticks: int,
    max_nonneg_ticks: int,
) -> bool:
    """UC14: hält das Netzladen — Totband gegen Zacken, Kappe gegen Hänger.

    EMHASS liefert `p_batt < 0` für "laden". Der Wert zappelt aber um die Null:
    am 29.07.2026 zwischen 09:30 und 11:40 real −1500, 0.00, −414, −189, −36,
    0.00, −11.89 … Jeder Nulldurchgang beendete UC14 und der nächste Tick
    startete es neu — fünf Schreibvorgänge an die E3DC in vier Stunden,
    während `sensor.wattson_netzladen_batterie_status` durchgehend "aktiv" war.

    Das Band allein wäre hier gefährlich: bleibt der Plan dauerhaft auf 0,00
    stehen (kommt vor, wenn EMHASS nicht neu publiziert), käme er nie über die
    Bandgrenze und UC14 liefe endlos mit 1500 W aus dem Netz. Deshalb zusätzlich
    die Kappe: `max_nonneg_ticks` Ticks in Folge ohne Ladewunsch beenden es
    trotzdem. Am 29.07. hätte genau das gegriffen — die kurzen Zacken um 10:35
    und 10:55 gehalten, die 30-Minuten-Null ab 11:00 beendet.
    """
    if nonneg_ticks >= max_nonneg_ticks:
        return False
    return deadband_hold(
        value=p_batt_w, threshold=0.0, band=band_w,
        active=active, direction="below", strict=True,
    )


def heat_active(
    *,
    abluft_c: float,
    heat_c: float,
    hysteresis_c: float,
    heat_forced: bool,
) -> bool:
    """Gilt "echte Hitze" — mit Totband gegen Schwingen.

    Einschalten ab `heat_c`, ausschalten erst unter `heat_c - hysteresis_c`.
    Ohne das entscheidet ein blankes `>=` über eine Schwelle, um die die
    Abluft herumpendelt: ein Tick sieht 25,4 und schaltet die Kühlung ein, der
    nächste sieht 25,1 und die Grundregel schaltet wieder aus. Am 27.07.2026
    lief das als Sägezahn — 5 min an, 25 min aus, ein Push pro Zyklus.

    `heat_forced` ist der laufende *Hitze*-Zustand, nicht der Schalter. Bis
    v0.20.8 hieß der Parameter `currently_cooling` und bekam genau den
    Schalter — damit erbte jede aus PV- oder Preisgründen laufende Freigabe das
    Totband und mit ihm das Recht, die Expensive-Sperre zu brechen. Am
    19.09.2026 lief die Kühlung deshalb ab 14:02 bis 20:56 durch und meldete um
    19:17 „Hitze 24.8°C ≥ 25.5°C": verglichen wurde gegen 24,5, echte Hitze gab
    es an dem Tag nie (Tagesmax 25,1 °C).
    """
    return deadband_hold(
        value=abluft_c, threshold=heat_c, band=hysteresis_c,
        active=heat_forced, direction="above",
    )


def anlage_heizt(
    *,
    zuluft_c: float | None,
    abluft_c: float,
    frischluft_c: float | None,
    delta_k: float,
) -> bool:
    """Heizt die FWT gerade? Dann ist jede Kühlung falsch (v0.20.17).

    Zwei Bedingungen, beide nötig:

    * Zuluft mindestens `delta_k` wärmer als Abluft — die Anlage bläst Wärme
      ins Haus. Am 12.10.2026 waren es 50 °C Zuluft gegen 24 °C Abluft, und
      selbst im Wärmepumpen-Zyklus (Zuluft kurz auf 34 °C) noch 8 K.
    * Draußen kälter als drinnen. Damit kann ein heißer Sommertag nie als
      Heizbetrieb gelten, auch wenn die Zuluft dann wärmer ist als die Abluft:
      dort entscheidet weiter die Hitze.

    Fehlt ein Fühler, gilt die Anlage als nicht heizend — die Sperre greift
    nur auf Grund von Messwerten, nie auf Verdacht.
    """
    if zuluft_c is None or frischluft_c is None:
        return False
    return zuluft_c - abluft_c >= delta_k and frischluft_c < abluft_c


def tages_max_aus_forecast(
    response: dict | None,
    entity_id: str,
    heute: date,
    tz: tzinfo,
) -> float | None:
    """Heutige Höchsttemperatur aus der Antwort von `weather.get_forecasts`.

    Genommen wird der Eintrag, dessen Datum (in `tz`) heute ist — nicht blind
    der erste: manche Anbieter liefern nach Mitternacht noch den Vortag oder
    fangen erst morgen an. Kein passender Eintrag, kein Wert: `None`. Ein
    Ersatzwert wäre die Falle, aus der dieser Parser stammt — bis v0.20.22
    rechnete Wattson monatelang mit einem Default von 20,0 °C, ohne dass es
    jemand sah.
    """
    if not isinstance(response, dict):
        return None
    eintrag = response.get(entity_id)
    if not isinstance(eintrag, dict):
        return None
    for tag in eintrag.get("forecast") or []:
        if not isinstance(tag, dict):
            continue
        try:
            zeit = datetime.fromisoformat(str(tag["datetime"]))
            temp = float(tag["temperature"])
        except (KeyError, TypeError, ValueError):
            continue
        if zeit.tzinfo is not None:
            zeit = zeit.astimezone(tz)
        if zeit.date() == heute and math.isfinite(temp):
            return temp
    return None


def tages_max_merken(
    *,
    tag: date | None,
    max_c: float | None,
    heute: date,
    wert: float | None,
) -> tuple[date | None, float | None]:
    """Tages-Höchstwert über mehrere Abrufe halten → (Tag, Höchstwert).

    met.no gibt für heute nur das Maximum der *restlichen* Stunden zurück: am
    15.10.2026 um 17 Uhr 12,1 °C, obwohl der Tag 20 °C hatte. Gehalten wird
    darum der höchste Wert des Tages; ein späterer Abruf senkt ihn nicht.
    Ein neuer Tag fängt neu an, ein fehlender Wert löscht nur einen Merker
    vom Vortag — sonst gälte gestern als heute.
    """
    if wert is None:
        return (tag, max_c) if tag == heute else (None, None)
    if tag == heute and max_c is not None:
        return heute, max(max_c, wert)
    return heute, wert


def hitze_uhr(
    *,
    seit: datetime | None,
    abluft_c: float,
    heat_c: float,
    now: datetime,
) -> tuple[datetime | None, float]:
    """Wie lange liegt die Abluft schon ununterbrochen auf/über `heat_c`?

    Gemessen von Tick zu Tick: der erste Tick über der Schwelle startet die
    Uhr, der erste darunter setzt sie zurück. Ein Ausreißer zwischen zwei Ticks
    zählt gar nicht, einer über einen Tick hinweg 0 Minuten.
    Returns (neues `seit`, Dauer in Minuten).
    """
    if abluft_c < heat_c:
        return None, 0.0
    if seit is None:
        seit = now
    return seit, (now - seit).total_seconds() / 60


#: Zweige, die nur Energie/Preis *optimieren*. Sie dürfen den Schalter nicht im
#: Tick-Takt umlegen, deshalb greift bei ihnen die Mindest-Verweildauer.
#:
#: Nicht dabei: Urlaub, Schlaf, unter Off-Schwelle, Hitze — und
#: `hysterese_gebrochen`. Letzteres ist kein Feinschliff, sondern die
#: Expensive-Sperre: sie beendet eine Kühlung, weil der Strom teuer geworden
#: ist. Unter der Kappe hätte sie bis zu vier Ticks Verzug — 20 Minuten Import
#: zum Tageshöchstpreis, um einen Schaltvorgang zu sparen.
SOFT_COOL_KINDS = (
    "pv", "cheapest", "hysterese", "cheapest_uc10", "aus", "saison",
)


@dataclass(frozen=True)
class CoolDecision:
    """Ergebnis der UC12-Kühlentscheidung.

    `heat_forced` und `pv_forced` sind die Totband-Gedächtnisse für den nächsten
    Tick: läuft die Freigabe *wegen Hitze* bzw. *wegen PV-Überschuss*? Ein Band
    gehört dem Grund, nicht dem Aktor — sonst erbt jeder andere Zweig es mit.
    """
    cool: bool
    reason: str
    kind: str            # welcher Zweig entschieden hat (s. SOFT_COOL_KINDS)
    heat_forced: bool
    pv_forced: bool
    heat_limit_c: float  # Hitze-Schwelle, gegen die dieser Tick verglichen hat


def cool_decision(
    *,
    abluft_c: float,
    trigger_c: float,
    heat_c: float,
    off_c: float,
    hysteresis_c: float,
    pv_surplus_w: int,
    pv_min_w: int,
    pv_band_w: int,
    pv_entry_delta_c: float,
    spread_eur: float,
    spread_threshold_eur: float,
    in_cheapest_4h: bool,
    expensive: bool,
    price_level: str,
    urlaub: bool,
    sleep: bool,
    cooling_on: bool,
    heat_forced: bool,
    pv_forced: bool,
    dwell_min: float | None,
    min_dwell_min: float,
    schwellen_info: str = "",
    zuluft_c: float | None = None,
    frischluft_c: float | None = None,
    heizbetrieb_delta_k: float = 5.0,
    hitze_dauer_min: float | None = None,
    hitze_min_dauer_min: float = 0.0,
    aussen_max_c: float | None = None,
    saison_max_c: float | None = None,
) -> CoolDecision:
    """UC12: soll die Kühl-Freigabe offen sein?

    Reihenfolge wie seit v0.18.7 — Urlaub, Schlaf, Hitze, Off-Schwelle, dann
    die Abwägung zwischen PV, Preis und Hysterese. Seit v0.20.9 als reine
    Funktion, damit der Verlauf eines ganzen Tages im Test durchgespielt werden
    kann statt nur die einzelne Schwelle.

    Zwei Dinge sind neu, beide aus dem 19.09.2026:

    * Der PV-Zweig bekommt ein Totband (`pv_band_w`) und die Entscheidung eine
      Mindest-Verweildauer (`dwell_min` / `min_dwell_min`). Vorher entschied
      ein blankes `pv_surplus >= 1500` alle 5 Minuten neu: zehn Schaltvorgänge
      zwischen 10:46 und 14:02, der Kompressor kam bei keinem davon zum Laufen.
    * `heat_forced` und `pv_forced` trennen „läuft" von „läuft aus diesem
      Grund". Jedes Totband hängt an seinem eigenen Merker, keines am Schalter:
      sonst erbt eine aus Preisgründen laufende Freigabe den gesenkten
      Einstieg des PV-Zweigs oder das Force-Recht des Hitze-Zweigs — und
      Letzteres bricht die Expensive-Sperre, die genau das verhindern soll.

    Beide Merker gelten nur, solange die Freigabe tatsächlich offen ist; der
    Aufrufer setzt sie nach dem Write (nicht nach der Entscheidung), damit ein
    nicht angekommener Write kein Band aufspannt.

    `dwell_min = None` heißt "Alter unbekannt" (Neustart, Entity fehlt) und
    hält nichts auf: eine falsche Entscheidung sofort ist besser als eine
    falsche Entscheidung 20 Minuten lang.

    Seit v0.20.17, aus dem 11. und 12.10.2026 (siehe `anlage_heizt`):

    * Heizt die Anlage, wird nicht gekühlt — vor jedem anderen Zweig außer
      Urlaub, denn auch der Hitze-Zweig darf das nicht brechen.
    * Hitze zählt erst, wenn die Abluft seit `hitze_min_dauer_min` über der
      Schwelle liegt (`hitze_dauer_min`, vom Aufrufer gemessen). Ein
      10-Minuten-Ausreißer reicht nicht mehr. Läuft die Kühlung schon wegen
      Hitze (`heat_forced`), gilt das Totband wie bisher ohne erneute Wartezeit.
      Die Trend-Korrektur bleibt: sie senkt die Schwelle, aber die Dauer muss
      trotzdem erreicht werden.

    Seit v0.20.23, aus dem 15.10.2026: liegt die Tagesvorhersage `aussen_max_c`
    unter `saison_max_c`, sind alle weichen Zweige zu (PV, cheapest_4h,
    Hysterese). Sonnenwärme an einem kühlen Tag bleibt im Haus. Fehlt die
    Vorhersage (`None`), sperrt nichts — wie bei `anlage_heizt` nur auf Grund
    von Messwerten.

    Seit v0.20.36, aus dem 05.12.2026: die Saisonsperre gilt auch für den
    Hitze-Zweig. Der Kamin im Wohnzimmer brachte die Abluft auf 26–27 °C bei
    4,9 °C draußen; der Hitze-Zweig brach Saisonsperre und `very_expensive`
    und schaltete die Kühlung ein. An einem kühlen Tag ist Lüften kostenlos,
    und die Wärme spart später Heizenergie. Ein Kompressor ist dafür nie die
    richtige Antwort.
    """
    # Hitze-Totband: Einstieg an der nackten Schwelle, Ausstieg erst
    # `hysteresis_c` darunter — aber nur, wenn die Hitze auch der Grund war.
    #
    # Das Band wird beschnitten, damit die effektive Hitze-Schwelle nicht unter
    # den Kühl-Trigger rutscht: `heat_c` ist adaptiv und kann per Trend-Korrektur
    # (C) bis auf `trigger + 0.5` sinken. Ungekappt vergliche der Hitze-Zweig
    # dann gegen einen Wert *unter* dem Trigger — und genau dieser Zweig bricht
    # die Expensive-Sperre. Gekappt wird das Band, nicht die Schwelle: eine
    # Kappe an `heat_c` (max(heat, trigger + 0.5 + Hysterese)) hätte Korrektur C
    # bei Trigger 24.0 vollständig aufgehoben.
    hysteresis_eff = min(hysteresis_c, max(0.0, heat_c - (trigger_c + 0.5)))
    heat_limit_c = heat_c - hysteresis_eff if heat_forced else heat_c
    ueber_schwelle = heat_active(
        abluft_c=abluft_c, heat_c=heat_c, hysteresis_c=hysteresis_eff,
        heat_forced=heat_forced,
    )
    lange_genug = heat_forced or (
        (hitze_dauer_min or 0.0) >= hitze_min_dauer_min
    )
    hitze = ueber_schwelle and lange_genug
    hitze_txt = f"Hitze {abluft_c:.1f}°C ≥ {heat_limit_c:.1f}°C"
    if heat_limit_c < heat_c:
        hitze_txt += f" (Totband, Schwelle {heat_c:.1f}°C)"
    heizt = anlage_heizt(
        zuluft_c=zuluft_c, abluft_c=abluft_c, frischluft_c=frischluft_c,
        delta_k=heizbetrieb_delta_k,
    )
    kuehler_tag = (
        aussen_max_c is not None and saison_max_c is not None
        and aussen_max_c < saison_max_c
    )
    saison = CoolDecision(
        cool=False,
        reason=(
            f"kühler Tag (Außen-Forecast max {aussen_max_c:.1f}°C < "
            f"{saison_max_c:.1f}°C) → keine Kühlung, auch nicht bei Hitze "
            f"(Abluft {abluft_c:.1f}°C, Heat-Schwelle {heat_c:.1f}°C)"
        ) if kuehler_tag else "",
        kind="saison", heat_forced=False, pv_forced=False,
        heat_limit_c=heat_limit_c,
    )

    if urlaub:
        # niemand zu Hause — leeres Haus kühlen ist Verschwendung, auch bei Hitze
        entscheidung = CoolDecision(
            cool=False,
            reason=f"Urlaubsmodus → aus (Abluft {abluft_c:.1f}°C)",
            kind="urlaub", heat_forced=False, pv_forced=False,
            heat_limit_c=heat_limit_c,
        )
    elif heizt:
        entscheidung = CoolDecision(
            cool=False,
            reason=(
                f"Anlage heizt (Zuluft {zuluft_c:.1f}°C, Abluft {abluft_c:.1f}°C, "
                f"draußen {frischluft_c:.1f}°C) → keine Kühlung"
            ),
            kind="heizbetrieb", heat_forced=False, pv_forced=False,
            heat_limit_c=heat_limit_c,
        )
    elif kuehler_tag:
        # v0.20.36: vor allen Hitze-Zweigen. An einem kühlen Tag bricht auch
        # Hitze die Sperre nicht (Kamin, 05.12.2026).
        entscheidung = saison
    elif ueber_schwelle and not lange_genug and not sleep:
        # Über der Schwelle, aber noch zu kurz: wie „unter Hitze" weiter
        # entscheiden, nur mit Hinweis — sonst sähe der Status aus, als hätte
        # UC12 die Abluft übersehen.
        entscheidung = _cool_soft_decision(
            abluft_c=abluft_c, trigger_c=trigger_c, heat_c=heat_c,
            heat_limit_c=heat_limit_c, pv_surplus_w=pv_surplus_w,
            pv_min_w=pv_min_w, pv_band_w=pv_band_w,
            pv_entry_delta_c=pv_entry_delta_c, spread_eur=spread_eur,
            spread_threshold_eur=spread_threshold_eur,
            in_cheapest_4h=in_cheapest_4h, expensive=expensive,
            price_level=price_level, pv_forced=pv_forced,
            cooling_on=cooling_on, schwellen_info=schwellen_info,
        )
        entscheidung = replace(
            entscheidung,
            reason=(
                f"{entscheidung.reason} — {hitze_txt} erst seit "
                f"{hitze_dauer_min or 0.0:.0f} von {hitze_min_dauer_min:.0f} min, "
                f"zählt noch nicht"
            ),
        )
    elif hitze and sleep:
        # Force-Hitze bricht den Schlafmodus nicht: aktive Kühlung treibt die
        # Lüfterstufe auf max. Kühlung startet nach Sleep-Ende.
        entscheidung = CoolDecision(
            cool=False,
            reason=f"{hitze_txt}, aber Schlafmodus → aus "
                   f"(Lüfter-Max nachts unerwünscht; kühlt nach Sleep-Ende)",
            kind="hitze_sleep", heat_forced=False, pv_forced=False,
            heat_limit_c=heat_limit_c,
        )
    elif hitze:
        grund_bruch = f"expensive ({price_level})" if expensive else None
        entscheidung = CoolDecision(
            cool=True,
            reason=(
                f"{hitze_txt} — Kühlung trotz {grund_bruch} ({schwellen_info})"
                if grund_bruch
                else f"{hitze_txt} ({schwellen_info})"
            ),
            kind="hitze", heat_forced=True, pv_forced=False,
            heat_limit_c=heat_limit_c,
        )
    elif sleep:
        entscheidung = CoolDecision(
            cool=False,
            reason=f"Schlafmodus → aus (Abluft {abluft_c:.1f}°C, "
                   f"Heat-Schwelle {heat_c:.1f}°C nicht erreicht)",
            kind="sleep", heat_forced=False, pv_forced=False,
            heat_limit_c=heat_limit_c,
        )
    elif abluft_c <= off_c:
        entscheidung = CoolDecision(
            cool=False,
            reason=f"Abluft {abluft_c:.1f}°C ≤ Off-Schwelle {off_c:.1f}°C "
                   f"({schwellen_info})",
            kind="unter_off", heat_forced=False, pv_forced=False,
            heat_limit_c=heat_limit_c,
        )
    else:
        entscheidung = _cool_soft_decision(
            abluft_c=abluft_c, trigger_c=trigger_c, heat_c=heat_c,
            heat_limit_c=heat_limit_c, pv_surplus_w=pv_surplus_w,
            pv_min_w=pv_min_w, pv_band_w=pv_band_w,
            pv_entry_delta_c=pv_entry_delta_c, spread_eur=spread_eur,
            spread_threshold_eur=spread_threshold_eur,
            in_cheapest_4h=in_cheapest_4h, expensive=expensive,
            price_level=price_level, pv_forced=pv_forced,
            cooling_on=cooling_on, schwellen_info=schwellen_info,
        )

    if (
        entscheidung.kind in SOFT_COOL_KINDS
        and entscheidung.cool != cooling_on
        and dwell_min is not None
        and dwell_min < min_dwell_min
    ):
        # Gehalten wird der *bestehende* Zustand, also gilt auch kein Grund
        # dieses Ticks: beide Merker fallen. Gehalten-an heißt „ein weicher
        # Zweig wollte aus", gehalten-aus heißt „es läuft ohnehin nichts" —
        # in beiden Fällen darf kein Band aufgespannt bleiben.
        return CoolDecision(
            cool=cooling_on,
            reason=f"{entscheidung.reason} — gehalten: erst {dwell_min:.0f} von "
                   f"{min_dwell_min:.0f} min im Zustand "
                   f"{'an' if cooling_on else 'aus'}",
            kind="dwell", heat_forced=False, pv_forced=False,
            heat_limit_c=heat_limit_c,
        )
    return entscheidung


def _cool_soft_decision(
    *,
    abluft_c: float,
    trigger_c: float,
    heat_c: float,
    heat_limit_c: float,
    pv_surplus_w: int,
    pv_min_w: int,
    pv_band_w: int,
    pv_entry_delta_c: float,
    spread_eur: float,
    spread_threshold_eur: float,
    in_cheapest_4h: bool,
    expensive: bool,
    price_level: str,
    pv_forced: bool,
    cooling_on: bool,
    schwellen_info: str,
) -> CoolDecision:
    """Abluft zwischen Off- und Hitze-Schwelle: Energie und Preis abwägen.

    Ausgelagert, damit `cool_decision` die harten Zweige und das Totband der
    Verweildauer an einem Stück zeigt.

    Das PV-Totband hängt an `pv_forced`, nicht an `cooling_on`: eine Freigabe,
    die aus `cheapest_4h` oder aus der Hysterese heraus offen ist, darf den
    gesenkten Einstieg nicht erben. Sonst hält ein Überschuss, der die Schwelle
    nie erreicht hat, die Kühlung durch ein teures Fenster — dieselbe Erbschaft,
    die am 19.09.2026 am Hitze-Zweig die Expensive-Sperre ausgehebelt hat.
    """
    pv_limit_w = pv_min_w - pv_band_w if pv_forced else pv_min_w
    pv_frei = deadband_hold(
        value=pv_surplus_w, threshold=pv_min_w, band=pv_band_w,
        active=pv_forced, direction="above",
    )
    # Einschalten erst ab `trigger_c - pv_entry_delta_c`; wer schon wegen PV
    # läuft, läuft weiter bis zur Off-Schwelle. Ohne diese Grenze reichte ein
    # Zehntel über der Off-Schwelle: am 22.09.2026 um 10:28 ging die Kühlung bei
    # 23,1 °C an, während der Trigger bei 24,0 stand.
    pv_temp_ok = pv_forced or abluft_c >= trigger_c - pv_entry_delta_c
    if pv_frei and pv_temp_ok:
        pv_txt = f"PV-Überschuss {pv_surplus_w}W ≥ {pv_limit_w}W"
        if pv_limit_w < pv_min_w:
            pv_txt += f" (Totband, Schwelle {pv_min_w}W)"
        return CoolDecision(
            cool=True,
            reason=f"{pv_txt} (Abluft {abluft_c:.1f}°C, {schwellen_info})",
            kind="pv", heat_forced=False, pv_forced=True,
            heat_limit_c=heat_limit_c,
        )

    if in_cheapest_4h and spread_eur < spread_threshold_eur:
        return CoolDecision(
            cool=True,
            reason=f"cheapest_4h, spread {spread_eur*100:.1f}ct < "
                   f"{spread_threshold_eur*100:.1f}ct → UC12 Priorität "
                   f"(Abluft {abluft_c:.1f}°C)",
            kind="cheapest", heat_forced=False, pv_forced=False,
            heat_limit_c=heat_limit_c,
        )

    if cooling_on and abluft_c > trigger_c:
        # Hysterese: läuft + noch über Trigger → weiter, aber nur bei
        # nicht-teurem Strom (sonst macht sie unbegrenzt durch)
        if expensive:
            return CoolDecision(
                cool=False,
                reason=f"Hysterese gebrochen: expensive ({price_level}) ohne PV "
                       f"(Abluft {abluft_c:.1f}°C, Heat-Schwelle {heat_c:.1f}°C "
                       f"nicht erreicht)",
                kind="hysterese_gebrochen", heat_forced=False, pv_forced=False,
                heat_limit_c=heat_limit_c,
            )
        return CoolDecision(
            cool=True,
            reason=f"Hysterese: läuft + Abluft {abluft_c:.1f}°C > "
                   f"Trigger {trigger_c:.1f}°C, Preis {price_level} ok",
            kind="hysterese", heat_forced=False, pv_forced=False,
            heat_limit_c=heat_limit_c,
        )

    if in_cheapest_4h:
        return CoolDecision(
            cool=False,
            reason=f"cheapest_4h, aber spread {spread_eur*100:.1f}ct ≥ "
                   f"{spread_threshold_eur*100:.1f}ct → UC10 Priorität "
                   f"(Abluft {abluft_c:.1f}°C)",
            kind="cheapest_uc10", heat_forced=False, pv_forced=False,
            heat_limit_c=heat_limit_c,
        )

    return CoolDecision(
        cool=False,
        reason=f"kein PV-Überschuss + nicht in cheapest_4h "
               f"(Abluft {abluft_c:.1f}°C, Preis {price_level}, {schwellen_info})",
        kind="aus", heat_forced=False, pv_forced=False,
        heat_limit_c=heat_limit_c,
    )


def charge_threshold_ct(
    slots: list[PriceSlot],
    *,
    needed_kwh: float,
    power_kw: float,
    now: datetime,
    until: datetime | None = None,
    floor_ct: float = 0.0,
) -> float | None:
    """Ab welchem Preis lohnt Laden — aus Bedarf und Kurve, nicht aus Geschmack.

    Nimmt die günstigsten Slots im Fenster, bis der Bedarf gedeckt ist, und
    gibt den Preis des teuersten davon zurück. Alles darunter ist "günstig
    genug", alles darüber nicht.

    Das ersetzt sowohl feste Cent-Grenzen als auch Tibbers Level. Eine feste
    Grenze altert (20 ct sind im Sommer günstig und im Winter unerreichbar),
    und Tibbers Level hängen am gleitenden Mittel statt am eigenen Bedarf.
    Diese Schwelle wandert von selbst mit Saison, Kurve und Ladezustand: viel
    nachzuladen weitet sie, wenig verengt sie.

    Gibt None, wenn keine Preisdaten vorliegen — dann bleibt nur der Fahrplan.
    """
    if needed_kwh <= 0 or power_kw <= 0:
        return floor_ct or None

    window = [
        sl for sl in slots
        if sl.end > now and (until is None or sl.start < until)
    ]
    if not window:
        return None

    slot_hours = 0.25  # PriceSlot ist eine Viertelstunde
    needed_slots = max(1, math.ceil(needed_kwh / (power_kw * slot_hours)))

    prices = sorted(sl.price * 100.0 for sl in window)
    if needed_slots >= len(prices):
        # Fenster reicht ohnehin nicht — dann ist jeder Slot nötig.
        return max(prices[-1], floor_ct)

    return max(prices[needed_slots - 1], floor_ct)


def decide_charge_mode(
    *,
    car_connected: bool,
    plan_active: bool,
    plan_at_risk: bool,
    price_ct: float | None,
    threshold_ct: float | None,
    eeg_ct: float,
    pv_surplus_w: int,
    car_soc: float,
    limit_soc: int,
    pv_surplus_min_w: int,
    current_mode: str | None = None,
    threshold_band_ct: float = 0.0,
    reserve_soc: int = 0,
) -> ChargeDecision:
    """Lademodus bestimmen.

    Vier Regime, jedes mit einem Grund statt einer Geschmacksgrenze:

    * Fahrplan kippt zeitlich      -> `now`, überstimmt alles
    * Preis unter Einspeisevergütung -> `now`, Netzstrom ist dann billiger als
      die eigene Sonne. Greift selten (2 von 7 Monaten 2026, nur bei
      Negativpreisen im Frühjahr) und kostet nichts, wenn nicht.
    * Preis unter der Bedarfsschwelle -> `minpv`, Netzminimum plus alle Sonne.
      Das Arbeitspferd, besonders im Winter, wo "relativ günstig" absolut
      immer noch teuer ist.
    * sonst                        -> `pv`, nur Überschuss.

    Warum nicht `smartCostLimit` in evcc statt `now`: das Limit ist dort ein
    Schalter auf Volllast unabhängig von der Sonne. Für das EEG-Regime ist das
    genau richtig, für das Winter-Regime falsch — ein Knopf kann beide nicht.
    Also entscheidet Wattson und evcc führt aus.

    `threshold_band_ct` ist das Totband der Bedarfsschwelle (v0.20.2): läuft
    bereits `minpv`, darf der Preis bis `Schwelle + Band` steigen, bevor auf
    `pv` zurückgefallen wird. Der laufende Modus ist hier das Gedächtnis und
    reicht als solches, weil er eindeutig zu genau einem Grund gehört — anders
    als der Kühl-Schalter, den mehrere UC12-Zweige stellen und der seit v0.20.9
    deshalb eigene Merker braucht (`heat_forced`, `pv_forced`). Nötig, weil hier
    nicht der Messwert um die Schwelle pendelt, sondern die Schwelle um den
    Messwert: sie wird jeden Tick neu gerechnet und springt in Slot-Schritten.
    """
    if not car_connected:
        return ChargeDecision("pv", "Auto nicht angeschlossen")

    if plan_active and plan_at_risk:
        return ChargeDecision("now", "Fahrplan schafft es zeitlich nicht mehr")

    # Reserve (v0.20.40, Festpreis): ohne Grundplan sorgt nur sie dafür, dass
    # für Ungeplantes Reichweite dasteht. Darunter nicht auf das Börsenfenster
    # warten. 0 = aus (Tibber-Zeitraum, dort hält der Grundplan die Reserve).
    if reserve_soc and car_soc < reserve_soc:
        return ChargeDecision(
            "now", f"SOC {car_soc:.0f}% unter Reserve {reserve_soc}% — sofort laden"
        )

    if car_soc >= limit_soc:
        return ChargeDecision("pv", f"SOC {car_soc:.0f}% ≥ Limit {limit_soc}%")

    if price_ct is None:
        return ChargeDecision("pv", "keine Preisdaten — nur PV-Überschuss")

    if price_ct <= eeg_ct:
        return ChargeDecision(
            "now", f"{price_ct:.1f} ct ≤ Einspeisevergütung {eeg_ct:.1f} ct"
        )

    if threshold_ct is not None:
        # Totband nur nach oben und nur, solange minpv schon läuft: der
        # Einstieg bleibt bei der gerechneten Schwelle, der Ausstieg bekommt
        # Luft. Umgekehrt würde das Band die Freigabe verschleppen.
        band = threshold_band_ct if current_mode == "minpv" else 0.0
        if deadband_hold(
            value=price_ct, threshold=threshold_ct, band=band,
            active=current_mode == "minpv", direction="below",
        ):
            im_band = band > 0.0 and price_ct > threshold_ct
            grund = (
                f"{price_ct:.1f} ct ≤ Bedarfsschwelle {threshold_ct:.1f} ct"
                f" + Totband {band:.1f} ct"
                if im_band
                else f"{price_ct:.1f} ct ≤ Bedarfsschwelle {threshold_ct:.1f} ct"
            )
            return ChargeDecision("minpv", grund)

    sun = pv_surplus_w >= pv_surplus_min_w
    if plan_active:
        return ChargeDecision("pv", "Fahrplan aktiv — evcc wählt die Slots")

    if threshold_ct is None:
        return ChargeDecision("pv", f"{price_ct:.1f} ct, keine Schwelle bekannt")

    hint = f", PV {pv_surplus_w} W" if sun else ""
    return ChargeDecision(
        "pv", f"{price_ct:.1f} ct > Schwelle {threshold_ct:.1f} ct{hint}"
    )


def plan_is_stale(
    *,
    stored_uid: str | None,
    event_uids: list[str],
    baseline_uid: str,
) -> bool:
    """Ist der gespeicherte Fahrplan verwaist — gehört er zu keinem Termin mehr?

    Der Grundplan ist ausgenommen. Er stammt bewusst aus keinem Kalendertermin,
    also findet die Suche nach seiner uid nie etwas, und die Aufräumroutine
    hielt ihn für einen abgesagten Termin. Ergebnis am 27.07.2026 ab 21:36:
    UC2 setzte den Grundplan, der nächste Tick löschte ihn wieder, im Wechsel
    bis in die Nacht — die Zusage "50 % bis 07:00" stand nie wirklich in evcc.

    Als reine Funktion herausgezogen, weil der Coordinator Home Assistant
    importiert und in den Tests nicht ladbar ist.
    """
    if stored_uid is None:
        return False
    if stored_uid == baseline_uid:
        return False
    return stored_uid not in event_uids


def foreign_plan_note(
    *,
    plan_soc: int | None,
    plan_time: datetime | None,
    stored: dict | None,
    now: datetime | None = None,
    tolerance_s: int = 60,
) -> str | None:
    """Hält evcc einen Fahrplan, den Wattson nicht gesetzt hat? Dann beschreibe ihn.

    Zweites Netz neben der Override-Erkennung, und das belastbarere: es hängt an
    der Existenz des fremden Plans, nicht an einem Cooldown, der abläuft. Am
    19.09.2026 um 18:54 trug Christian „100 % bis 20.09 10:45" in evcc ein,
    Wattson erkannte den Eingriff korrekt und sperrte sich — bis Mitternacht.
    Um **00:01:08** war der Cooldown vorbei und der Grundplan überschrieb den
    Plan, 68 Sekunden nach Ablauf. Ein Fahrplan mit Zielzeit 10:45 ist um
    Mitternacht aber mitten in seinem Wirkungszeitraum.

    Verglichen werden Ziel-SOC und Zielzeit gegen das, was Wattson zuletzt
    selbst geschrieben und in `misc.uc2_plan` hinterlegt hat. `tolerance_s`
    fängt Rundung auf volle Minuten ab.

    Kein Plan in evcc (`plan_soc` 0/None) → None: dann gibt es nichts zu
    schützen. Kein eigener Plan hinterlegt, aber einer in evcc → fremd; das
    sperrt Wattson bewusst aus, bis der Plan weg ist oder ihm gehört.

    Zielzeit vorbei (`plan_time <= now`) → None (v0.20.31). evcc löscht einen
    abgelaufenen Plan nicht, er bleibt am Fahrzeug hinterlegt. Am 07.11.2026
    stand dort abends noch „20 % bis 07.11 09:10" und hätte Wattson ohne diese
    Prüfung dauerhaft gesperrt — ein Plan, dessen Zielzeit vorbei ist, hat
    nichts mehr zu schützen. Ohne `now` bleibt es beim alten Verhalten.
    """
    if not plan_soc:
        return None
    if now is not None and plan_time is not None and plan_time <= now:
        return None
    if _plan_matches(stored, plan_soc, plan_time, tolerance_s):
        return None
    if plan_time is None:
        return f"{plan_soc}% ohne Zielzeit"
    return f"{plan_soc}% bis {plan_time.strftime('%d.%m %H:%M')}"


def _plan_matches(
    stored: dict | None, plan_soc: int, plan_time: datetime | None, tolerance_s: int,
) -> bool:
    """Ist der Plan in evcc der, den Wattson zuletzt geschrieben hat?"""
    if not stored:
        return False
    try:
        if int(stored.get("soc")) != int(plan_soc):
            return False
    except (TypeError, ValueError):
        return False
    stored_raw = stored.get("abfahrt")
    if not stored_raw or plan_time is None:
        # Ohne vergleichbare Zeit entscheidet der SOC allein nicht: zwei Pläne
        # mit 50 % zu verschiedenen Zeiten sind verschiedene Pläne.
        return False
    try:
        stored_dt = datetime.fromisoformat(str(stored_raw))
    except (TypeError, ValueError):
        return False
    if stored_dt.tzinfo is None or plan_time.tzinfo is None:
        return False
    return abs((stored_dt - plan_time).total_seconds()) <= tolerance_s


def needs_forced_charging(
    plan_set: bool,
    trip_start: datetime | None,
    latest_feasible: datetime | None,
    now: datetime,
    fallback_hours: int,
) -> bool:
    """Muss sofort geladen werden, statt dem Fahrplan zu vertrauen?

    Früher rein zeitlich („Abfahrt < N h"). Das ist falsch, weil der
    Sofort-Modus den tarifoptimierten Fahrplan überstimmt und preisblind lädt.
    Maßgeblich ist, ob der Plan zeitlich noch durchkommt: erst ab
    `latest_feasible` reicht die verbleibende Zeit nicht mehr.

    Ohne bekannte Grenze (keine Preis-/Bedarfsdaten) bleibt die alte
    Zeitregel als Rückfallebene.
    """
    if not plan_set or trip_start is None:
        return False
    if latest_feasible is not None:
        return now >= latest_feasible
    return (trip_start - now) <= timedelta(hours=fallback_hours)


@dataclass(frozen=True)
class PluginReminder:
    """Eine Erinnerung, das Auto anzustecken."""
    kind: str      # "ankunft" | "fahrt"
    title: str
    message: str
    urgent: bool


def effective_car_soc(
    *, connected: bool, evcc_soc: float | None, car_soc: float | None,
) -> float:
    """SOC des Autos aus der Quelle, die gerade stimmt.

    evcc kennt den SOC nur, solange das Auto am Ladepunkt hängt. Abgesteckt
    hält es den letzten Wert noch eine Weile und fällt dann auf 0 — ein
    leerer Akku, den es nicht gibt. Deshalb: angesteckt evcc (frisch, weil
    evcc beim Laden selbst nachfragt), sonst der Wert direkt vom Auto.

    0 heißt "unbekannt", nie "leer". Ein ORA mit wirklich 0 % fährt nicht
    mehr heim, und genau so behandelt die Akku-Warnung den Wert schon immer.
    """
    if connected and evcc_soc is not None and evcc_soc > 0:
        return evcc_soc
    if car_soc is not None and car_soc > 0:
        return car_soc
    if evcc_soc is not None and evcc_soc > 0:
        return evcc_soc
    return 0.0


def plugin_reminder_due(
    *,
    car_home: bool,
    car_plugged: bool,
    car_soc: float,
    comfort_soc: int,
    trip_required_soc: int | None,
    trip_title: str,
    trip_at_risk: bool,
    minutes_since_arrival: float | None,
    arrival_window_min: int,
) -> PluginReminder | None:
    """Ist eine Anstecken-Erinnerung fällig?

    Bewusst EINE Sorte Meldung statt gestaffelter Preis-Eskalation. Das Einzige,
    was ein Mensch beisteuern muss, ist das Kabel — alles andere entscheidet das
    System selbst. Also gibt es auch nur eine Bitte, und die heißt "steck an".

    Der Zeitpunkt trägt die halbe Wirkung: beim Heimkommen steht man neben dem
    Auto, das Kabel ist zwei Meter weg. Dieselbe Meldung abends auf dem Sofa
    wird weggewischt. Deshalb ist das Ankunftsfenster der Normalfall; ohne
    Ankunftsbezug meldet nur noch die gefährdete Fahrt.

    Seltenheit ist Teil der Funktion: eine Erinnerung, die oft kommt, wird
    ignoriert — und mit ihr die eine wichtige. Darum liegt `comfort_soc`
    bewusst niedrig.
    """
    if not car_home or car_plugged:
        return None
    # SOC unbekannt: lieber schweigen als "0 %" melden. Eine falsche Bitte
    # kostet mehr als eine fehlende — sie bringt bei, die echte wegzuwischen.
    if car_soc <= 0:
        return None

    braucht_fahrt = (
        trip_required_soc is not None and car_soc < trip_required_soc
    )

    # Gefährdete Fahrt meldet unabhängig von der Ankunft — sonst verpasst man
    # sie, wenn das Auto schon länger ungenutzt dasteht.
    if braucht_fahrt and trip_at_risk:
        return PluginReminder(
            kind="fahrt",
            title="Auto anstecken — Zeit wird knapp",
            message=(
                f"{trip_title}: gebraucht {trip_required_soc} %, "
                f"drin sind {car_soc:.0f} %. Bitte anstecken."
            ),
            urgent=True,
        )

    frisch_angekommen = (
        minutes_since_arrival is not None
        and minutes_since_arrival <= arrival_window_min
    )
    if not frisch_angekommen:
        return None

    if braucht_fahrt:
        return PluginReminder(
            kind="ankunft",
            title="Auto anstecken",
            message=(
                f"ORA bei {car_soc:.0f} % — {trip_title} braucht "
                f"{trip_required_soc} %. Bitte anstecken."
            ),
            urgent=False,
        )
    if car_soc < comfort_soc:
        return PluginReminder(
            kind="ankunft",
            title="Auto anstecken",
            message=f"ORA bei {car_soc:.0f} % — bitte anstecken.",
            urgent=False,
        )
    return None


@dataclass(frozen=True)
class DeferrableSlot:
    """Ein EMHASS 30-min-Slot mit geplanter Deferrable-Leistung."""
    start: datetime  # tz-aware
    power: float     # W

    @property
    def end(self) -> datetime:
        return self.start + timedelta(minutes=30)


def parse_deferrable_schedule(
    attr_data: list | None, key: str = "p_deferrable0",
) -> list[DeferrableSlot]:
    """Parse EMHASS `deferrables_schedule`-Attribut in typisierte Slot-Liste.

    Eingabe: Liste von Dicts mit "date" (ISO-Datetime) + key (Power als String/Float).
    Output: aufsteigend nach Startzeit sortierte DeferrableSlot-Liste.
    """
    if not attr_data:
        return []
    slots: list[DeferrableSlot] = []
    for item in attr_data:
        try:
            start = datetime.fromisoformat(item["date"])
            power = float(item[key])
            slots.append(DeferrableSlot(start=start, power=power))
        except (KeyError, ValueError, TypeError):
            continue
    slots.sort(key=lambda s: s.start)
    return slots


def deferrable_slot_at(
    slots: list[DeferrableSlot], now: datetime,
) -> DeferrableSlot | None:
    """Slot der `now` enthält (start ≤ now < end), oder None."""
    for s in slots:
        if s.start <= now < s.end:
            return s
    return None


def notify_ziel(
    target: str,
    dienst_da: Callable[[str], bool],
) -> tuple[str | None, bool]:
    """Welcher Notify-Aufruf erreicht `target`? (v0.20.18)

    Die Option „Benachrichtigungs-Empfänger" wählt seit dem 25.07.2026
    Notify-*Entities* (`notify.ios_hw23x69q47`). Aufgerufen wurden sie aber als
    alter Notify-*Dienst*, und der heißt bei der Mobile App anders
    (`notify.mobile_app_ios_hw23x69q47`). Folge: keine einzige
    Anstecken-Erinnerung kam an, am 12.10. sechzehn Fehlschläge im Log.

    Reihenfolge: genau so benannter Dienst, dann `mobile_app_<name>` — beide
    können `data` (tag, url, time-sensitive) —, zuletzt `send_message` an die
    Entity, das nur Titel und Text kennt.
    Returns (Dienstname, an_entity) oder (None, False), wenn nichts passt.
    """
    name = target.split(".", 1)[1] if "." in target else target
    if dienst_da(name):
        return name, False
    if dienst_da(f"mobile_app_{name}"):
        return f"mobile_app_{name}", False
    if target.startswith("notify.") and dienst_da("send_message"):
        return "send_message", True
    return None, False


def heizstab_block_text(
    *,
    block_end: str,
    slot_power_w: float | None,
    published_now_w: float | None,
) -> str:
    """Begründung für „Heizstab ein, Plan will heizen" (v0.20.18).

    Seit v0.20.11 kann der Plan auch dann „ein" sagen, wenn kein Slot `now`
    enthält — dann trägt der publizierte Wert (`p_deferrable0`) die Auskunft.
    Bis v0.20.17 griff die Begründung trotzdem auf `current_slot.power` zu:
    `AttributeError` am 12.10.2026 zwischen 12:18 und 13:49, sieben Mal, und
    jedes Mal fiel der ganze Wattson-Tick aus, nicht nur UC4b.
    """
    if slot_power_w is not None:
        return f"EMHASS-Block bis {block_end} (Slot {slot_power_w:.0f}W)"
    if published_now_w is not None:
        return (f"EMHASS-Block bis {block_end} "
                f"(kein Slot, Plan-Wert jetzt {published_now_w:.0f}W)")
    return f"EMHASS-Block bis {block_end}"


def heizstab_plan_signal(
    *,
    slot_power_w: float | None,
    published_now_w: float | None,
    min_on_w: float,
) -> str:
    """Was sagt der EMHASS-Plan für *jetzt*: "on", "off" oder "unbekannt"?

    `slot_power_w` ist der Slot des Forward-Plans, der `now` enthält — oder None,
    wenn keiner ihn enthält. Genau das ist der Normalfall kurz vor jeder
    Halbstunden-Grenze: EMHASS veröffentlicht den Plan ab der **nächsten**
    Grenze, der laufende Slot fehlt (am 20.09.2026 um 14:58 war der erste
    Eintrag 15:00). Bis v0.20.10 galt „kein Slot" als „Plan sagt aus", und der
    Heizstab taktete im 30-Minuten-Rhythmus gegen einen Plan, der durchgehend
    1500 W wollte.

    `published_now_w` ist der von EMHASS für den aktuellen Slot publizierte Wert
    (`sensor.p_deferrable0`) — die Gegenwart, während der Forward-Plan eine
    Vorhersage ist. Fehlt der Slot, entscheidet er.

    Fehlt beides, lautet die Antwort "unbekannt": der Aufrufer hält dann den
    Zustand. Nichts zu wissen ist kein Grund abzuschalten.
    """
    if slot_power_w is not None:
        return "on" if slot_power_w >= min_on_w else "off"
    if published_now_w is not None:
        return "on" if published_now_w >= min_on_w else "off"
    return "unbekannt"


def t300_speicherfenster(
    *,
    plan_signal: str,
    tank_c: float,
    storage_target_c: float,
    expensive: bool,
) -> bool:
    """Soll der T300-Sollwert für ein geplantes Speicherfenster hoch?

    Der Hebel für „günstige Energie in den Tank" ist der **Sollwert**, nicht die
    Heizstab-Freigabe: der T300 heizt nur unter seinem Sollwert, und dann nimmt
    er zuerst die Wärmepumpe (COP ≈ 3) und den Stab bloß als Nachhilfe. Am
    19.09.2026 stand der Sollwert auf 52 °C bei 54,8 °C Tank — EMHASS plante
    1500 W, Wattson gab den Stab acht Mal frei, und es floss nichts. Die
    Freigabe allein ist kein Auftrag zu heizen.

    Bedingungen, alle nötig:

    * der EMHASS-Plan will jetzt heizen (`plan_signal == "on"`),
    * der Strom ist nicht gerade teuer — Rückfalltür, falls der Plan aus einer
      kaputten Optimierung kommt; netzdienlich vor eigenoptimiert,
    * der Tank liegt unter dem Vorrats-Ziel, sonst schafft auch ein höherer
      Sollwert keinen Bedarf. Genau daran scheiterte die erste Fassung dieses
      Fixes: mit dem Billig-Ziel (55 °C) blieben bei 54,8 °C Tank 0,2 K Luft,
      die die Bedarfs-Marge sofort wieder auffrisst. Vorrat braucht ein eigenes,
      höheres Ziel (`T300_TEMP_SPEICHER`).
    """
    if plan_signal != "on" or expensive:
        return False
    return tank_c < storage_target_c


def heizstab_kann_wirken(
    *, tank_c: float, e_heiz_ziel_c: float | None, hysterese_c: float,
) -> bool:
    """Springt der Stab bei einer Freigabe überhaupt an?

    Maßgeblich ist der Abstand zum **E-Heiz-Ziel** (Reg 2003), nicht der
    Warmwasser-Sollwert. Gemessen bei Ziel 59 °C: 56,9 → aus, 54,8 → aus,
    53,8 → an (binnen drei Sekunden, +2,5 K in 20 min). Am 19.09.2026 gab
    Wattson acht Mal frei, während der Tank 4,2 K unter dem Ziel stand — der
    Stab blieb aus, geheizt hat die Wärmepumpe (0,166 kWh in 2 h 08).

    Die erste Fassung dieses Gates verglich gegen den Sollwert (52 °C) und
    hätte damit den wirksamen Lauf vom 20.09. unterdrückt: der Tank lag mit
    53,8 °C darüber.

    Ohne bekanntes Ziel wird True geliefert — lieber eine wirkungslose Freigabe
    als eine unterdrückte wirksame.
    """
    if e_heiz_ziel_c is None:
        return True
    return tank_c <= e_heiz_ziel_c - hysterese_c



def heizstab_reminder_faellig(
    *, price_level: str, price_ranking: float,
    expensive_levels: tuple[str, ...], min_ranking: float,
    festpreis: bool,
) -> bool:
    """Lohnt die Warnung „Heizstab läuft bei teurem Strom"?

    Teuer heißt hier zweierlei: Tibbers Preisstufe ist teuer **und** die
    Stunde gehört nicht zum günstigsten Teil des Tages. Die Preisstufe allein
    vergleicht mit den Vortagen. An einem teuren Tag stand sie am 28.10.2026
    von früh bis mittags auf teuer, und Wattson warnte fünf Minuten nach dem
    eigenen Einschalten im billigsten Slot des Tages (Rang 0,125). Billiger
    ging es an dem Tag nicht, ausschalten hätte nichts gespart.

    Im Festpreis-Zeitraum gibt es keine Warnung. Preisstufe und Rang kommen
    dann aus dem Börsen-Signalpreis, gezahlt wird aber jede kWh gleich. Am
    23.12.2026 meldete Wattson „teurer Strom (37,5 ct)", obwohl Ausschalten
    nichts gespart hätte.
    """
    if festpreis:
        return False
    if price_level not in expensive_levels:
        return False
    return price_ranking > min_ranking
def next_deferrable_on_block(
    slots: list[DeferrableSlot], now: datetime, threshold_w: float,
) -> tuple[datetime, datetime] | None:
    """Findet das nächste oder aktuelle On-Block (start, end).

    Ein Block ist eine Sequenz zusammenhängender Slots mit power ≥ threshold_w.
    Returns None wenn kein On-Block im verbleibenden Plan existiert.
    """
    if not slots:
        return None
    # Filter: nur Slots ab/nach now relevant (laufender Slot zählt mit)
    relevant = [s for s in slots if s.end > now]
    if not relevant:
        return None
    block_start: datetime | None = None
    block_end: datetime | None = None
    for s in relevant:
        if s.power >= threshold_w:
            if block_start is None:
                block_start = s.start
            block_end = s.end
        else:
            if block_start is not None:
                # Block abgeschlossen
                return (block_start, block_end)  # type: ignore[return-value]
    if block_start is not None:
        return (block_start, block_end)  # type: ignore[return-value]
    return None


# ── UC10: wer hat maxDischargePower geändert? ─────────────────────────────────

def evcc_batterie_einfluss(
    modus: str | None,
    seit_min: float | None,
    frist_min: float,
    halten: frozenset[str],
) -> str | None:
    """Steuert evcc gerade die Hausbatterie, oder hat es das eben getan?

    `modus` ist der Zustand von `sensor.evcc_battery_mode_value`, `seit_min`
    die Zeit seit dessen letzter Änderung. Rückgabe:

    - "haelt": evcc sperrt oder lädt die Batterie (Auto lädt mit
      batteryDischargeControl). UC10 darf dann nicht schreiben, sonst hebt es
      evccs Sperre auf (24.10. 16:29: 264 W während das Auto lud).
    - "kuerzlich": der Modus hat sich vor weniger als `frist_min` geändert,
      auch durch einen evcc-Neustart (`unknown`). Eine Rückkehr auf das
      Maximum kommt dann von evcc.
    - None: evcc hält still, jede Abweichung ist fremd.
    """
    if modus in halten:
        return "haelt"
    if seit_min is not None and 0 <= seit_min < frist_min:
        return "kuerzlich"
    return None


def uc10_fremdaenderung(
    ist_w: int,
    gebucht_w: int | None,
    evcc: str | None,
    max_w: int,
    toleranz_w: int = 50,
) -> str | None:
    """Ordnet eine Abweichung von Wattsons letztem Wert einem Verursacher zu.

    None heißt keine Abweichung (oder nichts gebucht). "evcc" heißt: evcc hält
    die Batterie gerade selbst, oder hat nach einem Moduswechsel auf das
    Maximum zurückgesetzt — kein Override. Jeder andere Wert, auch innerhalb
    der Frist, bleibt ein Hand-Eingriff ("user").
    """
    if gebucht_w is None or abs(ist_w - gebucht_w) <= toleranz_w:
        return None
    if evcc == "haelt":
        return "evcc"
    if evcc == "kuerzlich" and abs(ist_w - max_w) <= toleranz_w:
        return "evcc"
    return "user"


def uc10_evcc_abgleich(
    ziel_w: int,
    auto_laedt: bool,
    evcc: str | None,
) -> tuple[int | None, str | None]:
    """Passt UC10s Ziel an das Laden des Autos an.

    Wattson ist die einzige Stelle, die maxDischargePower schreibt. Lädt das
    Auto, sperrt UC10 die Entladung selbst, damit der Hausspeicher nicht ins
    Auto fließt (25.07.2026: 68 % → 13 % in 80 min).

    Rückgabe (Ziel, Grund):
    - (0, Grund): Auto lädt, Sperre statt Plan.
    - (None, Grund): evcc hält die Batterie selbst noch (batteryDischargeControl
      an) und UC10 wollte freigeben. Nicht schreiben, sonst hebt UC10 die
      Sperre auf (24.10. 16:29, 264 W).
    - (ziel_w, None): unverändert.
    """
    if auto_laedt:
        return 0, "Auto lädt — Hausspeicher gesperrt"
    if evcc == "haelt" and ziel_w > 0:
        return None, "evcc hält die Batterie — UC10 pausiert"
    return ziel_w, None


@dataclass(frozen=True)
class LowSocDecision:
    """Ergebnis der Niedrig-SOC-Prüfung (UC1)."""

    send: bool
    notified: bool


def low_soc_warning_due(
    *,
    car_soc: float,
    car_plugged: bool,
    threshold: int,
    notified: bool,
) -> LowSocDecision:
    """Entscheidet, ob UC1 vor niedrigem Akkustand warnt.

    Gewarnt wird einmal je Tiefstand und nur ohne Kabel. Mit Kabel kümmert sich
    evcc ums Laden; eine Warnung bringt dann nichts. Wird das Auto später bei
    weiterhin niedrigem Stand abgesteckt, kommt die Warnung dann.

    `notified` wird vom Aufrufer persistiert, damit ein HA-Neustart nicht zu
    einer zweiten Warnung für denselben Tiefstand führt. Zurückgesetzt wird es
    erst, wenn der Akku wieder auf oder über der Schwelle liegt.

    Ein SOC von 0 oder weniger gilt als unbekannt (Sensor noch leer nach einem
    Neustart) und ändert nichts.
    """
    if car_soc <= 0:
        return LowSocDecision(send=False, notified=notified)
    if car_soc >= threshold:
        return LowSocDecision(send=False, notified=False)
    if car_plugged or notified:
        return LowSocDecision(send=False, notified=notified)
    return LowSocDecision(send=True, notified=True)
