"""Wattson DataUpdateCoordinator — Entscheidungslogik."""
from __future__ import annotations

import asyncio
import logging
from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    AWAY_LONG_HOURS,
    BASELINE_FLOOR_SOC,
    BASELINE_PLAN_UID,
    BASELINE_READY_HOUR,
    BASELINE_SOC,
    BATTERIE_KAPAZITAT_KWH,
    BATTERY_FULL,
    BATTERY_NOT_FULL,
    CHARGE_THRESHOLD_HORIZON_H,
    CHARGE_THRESHOLD_HYSTERESE_CT,
    CLIMATE_COOL_OFFSET_C,
    CLIMATE_ECO_OFFSET_C,
    CLIMATE_PEAK_OFFSET_C,
    CLIMATE_PRECOOL_OFFSET_C,
    COOL_ABLUFT_HEAT_C,
    COOL_ABLUFT_HYSTERESE_C,
    COOL_ABLUFT_TRIGGER_C,
    COOL_HEAT_MAX_C,
    COOL_HEAT_MIN_C,
    COOL_HEAT_MIN_DAUER_MIN,
    COOL_HEIZBETRIEB_DELTA_K,
    COOL_HUMIDEX_RH_PCT,
    COOL_HUMIDEX_TRIGGER_DELTA,
    COOL_MIN_DWELL_MIN,
    COOL_OUTSIDE_REF_C,
    COOL_OUTSIDE_SLOPE,
    COOL_PV_ENTRY_DELTA_C,
    COOL_PV_HYSTERESE_W,
    COOL_SAISON_MAX_C,
    COOL_TREND_HEAT_DELTA,
    COOL_TREND_RISE_C_PER_H,
    COOL_TRIGGER_MAX_C,
    COOL_TRIGGER_MIN_C,
    DEFAULT_EVCC_URL,
    DOMAIN,
    E3DC_MAX_DISCHARGE_W,
    EEG_VERGUETUNG_CT,
    EMHASS_BATT_DISCHARGE_MIN_W,
    EMHASS_DEFERRABLE_ON_MIN_W,
    EMHASS_MAX_PLAN_AGE_H,
    EMHASS_OPTIM_OK,
    ENTITY_BATTERY_SOC,
    ENTITY_CAR_LOCATION,
    ENTITY_CAR_SOC,
    ENTITY_COOL_SNOOZE,
    ENTITY_EMHASS_OPTIM_STATUS,
    ENTITY_EMHASS_P_BATT_FORECAST,
    ENTITY_EMHASS_P_DEFERRABLE0,
    ENTITY_EVCC_BATTERY_MODE,
    ENTITY_EVCC_CHARGING,
    ENTITY_EVCC_CONNECTED,
    ENTITY_EVCC_LIMIT_SOC,
    ENTITY_EVCC_MAX_CURRENT,
    ENTITY_EVCC_MODE,
    ENTITY_EVCC_PHASES,
    ENTITY_EVCC_PLAN_SOC,
    ENTITY_EVCC_RANGE,
    ENTITY_EVCC_SOC,
    ENTITY_EVCC_VEHICLE_PLAN_SOC,
    ENTITY_EVCC_VEHICLE_PLAN_TIME,
    ENTITY_FRISCHLUFT,
    ENTITY_HT_OFFICE_HUMIDITY,
    ENTITY_HT_OFFICE_TEMP,
    ENTITY_HT_SCHLAFZIMMER_HUMIDITY,
    ENTITY_HT_SCHLAFZIMMER_TEMP,
    ENTITY_HUMIDITY_PROXY,
    ENTITY_KLIMA_OFFICE,
    ENTITY_KLIMA_SCHLAFZIMMER,
    ENTITY_PERSON_CHRISTIAN,
    ENTITY_PERSON_SONJA,
    ENTITY_PRICE,
    ENTITY_PRICE_LEVEL,
    ENTITY_PRICE_RANKING,
    ENTITY_PROXON_ABLUFT,
    ENTITY_PROXON_CLIMATE_OFFICE,
    ENTITY_PROXON_CLIMATE_SCHLAFZIMMER,
    ENTITY_PROXON_COOL_ENABLE,
    ENTITY_PROXON_ZULUFT,
    ENTITY_PV_FC_HOUR,
    ENTITY_PV_FC_NEXT_HOUR,
    ENTITY_PV_FC_NOW,
    ENTITY_PV_FC_REMAINING,
    ENTITY_PV_FC_TOMORROW,
    ENTITY_PV_PEAK_TODAY,
    ENTITY_PV_PEAK_TOMORROW,
    ENTITY_PV_POWER,
    ENTITY_PV_SURPLUS,
    ENTITY_SAUNA_STATUS,
    ENTITY_SLEEP,
    ENTITY_T300_BOOST_TEMP,
    ENTITY_T300_HEIZSTAB,
    ENTITY_T300_SETPOINT,
    ENTITY_T300_SOLL,
    ENTITY_T300_TANK,
    ENTITY_URLAUB_MODE,
    ENTITY_WEATHER_FORECAST,
    ENTITY_WINDOW_OFFICE_LINKS,
    EVCC_BATTERY_GRACE_MIN,
    EVCC_BATTERY_MODES_HALTEN,
    EVCC_PLAN_BUFFER_MINUTES,
    FESTPREIS_ZIEL_SOC,
    FIXED_DEPARTURE_ENTITIES,
    FORECAST_REFRESH_MIN,
    HEIZSTAB_FAILSAFE_NOTIFY_COOLDOWN_MIN,
    HEIZSTAB_MAX_CONTINUOUS_H,
    HOT_FORECAST_THRESHOLD_C,
    HUMIDEX_INSIDE_OUTSIDE_MIN_DELTA,
    HUMIDEX_UNCOMFORTABLE,
    HUMIDEX_WARM_THRESHOLD,
    LEGIONELLA_BOOST_TEMP_C,
    LEGIONELLA_EARLY_PV_DAYS,
    LEGIONELLA_HARD_DAYS,
    LEGIONELLA_INTERVAL_DAYS,
    LEGIONELLA_MAX_RUNTIME_H,
    LEGIONELLA_PV_GRACE_DAYS,
    LEGIONELLA_PV_START_BEFORE_H,
    LEGIONELLA_TARGET_C,
    MIN_SPREAD_EUR,
    MISC_UC1_GEWARNT,
    MISC_UC2_PLAN,
    NORDPOOL_AREA,
    NOTIFY_SERVICE,
    OUTDOOR_WARM_MIN_C,
    PLUGIN_ARRIVAL_WINDOW_MIN,
    PLUGIN_COMFORT_SOC,
    PLUGIN_REMINDER_COOLDOWN_MIN,
    PV_BYPASS_FACTOR,
    PV_COOLING_MIN_W,
    PV_KLIMA_MIN_W,
    PV_SURPLUS_OFF,
    PV_SURPLUS_ON,
    SAUNA_AUFHEIZ_DAUER_MIN,
    SAUNA_AUFHEIZ_KW,
    SAUNA_AUFHEIZ_VORLAUF_MIN,
    SAUNA_CALENDARS,
    SAUNA_HALTEN_KW,
    SAUNA_KALENDER_ABEND_H,
    SAUNA_KALENDER_INTERVALL_ABEND_MIN,
    SAUNA_KALENDER_INTERVALL_MIN,
    SAUNA_LOOKAHEAD_H,
    SAUNA_NACHLAUF_MIN,
    SAUNA_NUTZ_MIN,
    SAUNA_STICHWORT,
    SAUNA_VERFALL_MIN,
    SCAN_INTERVAL_SECONDS,
    SKIP_LOCATION_KEYWORDS,
    SLEEP_EXEMPT_UCS,
    SMART_SPREAD_THRESHOLD_EUR,
    SOC_BATTERY_RESERVE,
    SOC_TARGET,
    SOC_WARNUNG,
    T300_TANK_MAX,
    T300_TARGET_MAX_C,
    T300_TEMP_CHEAP,
    T300_TEMP_MIN,
    T300_TEMP_NORMAL,
    T300_TEMP_SPEICHER,
    T300_TEMP_TEUER,
    TARIF_FEST_AB,
    TARIF_FEST_BIS,
    TARIF_FEST_EUR_KWH,
    TREND_MIN_SPAN_MINUTES,
    TREND_WINDOW_MINUTES,
    TRIP_CHARGE_LOSS_FACTOR,
    TRIP_CHARGE_POWER_FALLBACK_KW,
    TRIP_MAX_EVENTS_EVALUATED,
    TRIP_REMINDER_TOLERANCE_EUR_PER_KWH,
    UC4B_CONFIRMATION_CYCLES,
    UC4B_ELEMENT_HYSTERESE_C,
    UC4B_MIN_DWELL_MIN,
    UC4B_REMINDER_COOLDOWN_MIN,
    UC4B_REMINDER_MIN_RANKING,
    UC6_DOWNSHIFT_CONFIRMATION_CYCLES,
    UC6_MODE_HOLD_MINUTES,
    UC6_NOW_TRIP_URGENT_HOURS,
    UC6_SUN_SURPLUS_MIN_W,
    UC11_AUS_HYSTERESE_K,
    UC11_AUS_MIN_LAUFZEIT_MIN,
    UC11_AUTO_ACTION_OFFICE,
    UC11_AUTO_ACTION_SCHLAF,
    UC11_NOTIFY_COOLDOWN_MIN,
    UC11_QUIET_END_H,
    UC11_QUIET_START_H,
    UC12_EXPENSIVE_LEVELS,
    UC12_HEAT_NOTIFY_COOLDOWN_MIN,
    UC12_REMINDER_COOLDOWN_MIN,
    UC14_BAT_CAPACITY_KWH,
    UC14_CHARGE_POWER_KW,
    UC14_FORCE_CHARGE_W,
    UC14_MIN_SPREAD_CT_KWH,
    UC14_MIN_WINDOW_MINUTES,
    UC14_P_BATT_DEADBAND_W,
    UC14_P_BATT_HOLD_CYCLES,
    UC14_SOC_MAX_PCT,
    UC14_TOPUP_OVERHEAD_FACTOR,
    UC_DEFINITIONS,
    WALLBOX_POWER_KW,
    WRITE_CALL_TIMEOUT_S,
)
from .e3dc_client import E3DCClient
from .evcc_client import EvccClient
from .evcc_modes import (
    ALWAYS_CHARGE_OPTIONS,
    ROLE_ALWAYS_CHARGE,
    ROLE_MODE,
    is_new_scheme,
    normalize_mode,
    plan_writes,
)
from .forecast import (
    CoolDecision,
    DeferrableSlot,
    PluginReminder,
    PriceSlot,
    TripCandidate,
    baseline_plan_needed,
    baseline_ready_time,
    calculate_required_soc,
    charge_target_soc,
    charge_threshold_ct,
    cheapest_window,
    consecutive_cheap_minutes_from_now,
    cool_decision,
    cost_from,
    decide_charge_mode,
    deferrable_slot_at,
    effective_car_soc,
    evcc_batterie_einfluss,
    event_key,
    foreign_plan_note,
    grid_charge_holds,
    heizstab_block_text,
    heizstab_kann_wirken,
    heizstab_plan_signal,
    heizstab_reminder_faellig,
    hitze_uhr,
    humidex,
    is_in_window,
    low_soc_warning_due,
    most_expensive_window,
    needs_forced_charging,
    next_deferrable_on_block,
    notify_ziel,
    parse_deferrable_schedule,
    parse_tibber_response,
    plan_charge_window,
    plan_is_stale,
    plugin_reminder_due,
    relevant_events,
    select_binding_trip,
    t300_speicherfenster,
    tages_max_aus_forecast,
    tages_max_merken,
    uc10_evcc_abgleich,
    uc10_fremdaenderung,
    upcoming_slots,
)
from .gmaps import GoogleMapsClient
from .kalender import abruf_faellig, abruf_intervall_min, termine_holen
from .klima import auto_aus_grund, kuehlsperre, raumtemperatur
from .override import OverrideManager, UCDefinition, is_unknown, values_equal
from .preisquelle import (
    festpreis_aktiv,
    level_aus_rang,
    parse_nordpool_response,
    rang_im_tag,
    viertelstunde_start,
)
from .sauna import (
    SaunaPlan,
    SaunaProfil,
    SaunaTermin,
    betriebsbeginn,
    ist_sauna_termin,
    sauna_plan,
    sauna_termine,
)
from .schreiben import schreiben_bestaetigt
from .start import NEUER_VERSUCH_S, fehlende_abhaengigkeiten, start_freigabe

_LOGGER = logging.getLogger(__name__)


@dataclass
class WattsonTripConfig:
    """Config-Werte für UC2 (Calendar-basiertes Vorladen)."""
    gmaps: GoogleMapsClient | None
    home_address: str
    auto_calendars: list[str]    # Kalender deren Termine als Auto-Fahrt gelten
    vehicle_consumption: float   # kWh/100km
    vehicle_capacity: float      # kWh
    safety_margin: int           # %
    evcc_vehicle_name: str
    lookahead_hours: int
    # Empfänger der Plug-in-Erinnerungen (Default nur Christian, per UI erweiterbar)
    notify_services: list[str] = field(default_factory=list)


@dataclass
class WattsonData:
    """Aktueller Systemzustand + Wattson-Status."""
    # Tibber
    price: float = 0.0
    price_ranking: float = 0.5
    price_level: str = "normal"
    # Festpreis-Zeitraum: `price` ist dann der Börsen-Signalpreis, `kosten_eur_kwh`
    # der echte Arbeitspreis (siehe preisquelle.py). Sonst ist beides Tibber.
    tarif: str = "tibber"            # "tibber" | "festpreis"
    preisquelle: str = "tibber"      # "tibber" | "nordpool" | "keine"
    kosten_eur_kwh: float | None = None

    # PV / E3DC
    pv_power: int = 0
    battery_soc: int = 0
    pv_surplus: int = 0

    # T300
    t300_tank_temp: float = 50.0
    t300_solltemperatur: float = 52.0
    t300_heizstab_on: bool = False
    # v0.20.11: Sollwert, mit dem der T300 arbeitet, und ob daraus überhaupt
    # Heizbedarf folgt. Ohne Bedarf ist die Heizstab-Freigabe zahnlos.
    t300_setpoint: float = 52.0
    t300_e_heiz_ziel: float | None = None
    t300_demand: bool = True

    # evcc / Auto
    car_connected: bool = False
    car_soc: float = 0.0
    car_range: int = 0
    evcc_mode: str = "pv"

    # Guards
    sleep_mode: bool = False

    # Wattson-Status (für Sensoren)
    dry_run: bool = True
    last_actions: list[str] = field(default_factory=list)
    t300_target: float = 52.0
    t300_reason: str = ""
    evcc_target: str = "pv"
    evcc_reason: str = ""

    # PV-Forecast (forecast.solar)
    pv_fc_now: int = 0                       # W aktuell erwartet
    pv_fc_current_hour: float = 0.0          # kWh diese Stunde
    pv_fc_next_hour: float = 0.0             # kWh nächste Stunde
    pv_fc_today_remaining: float = 0.0       # kWh Rest heute
    pv_fc_tomorrow: float = 0.0              # kWh morgen
    pv_peak_today: datetime | None = None
    pv_peak_tomorrow: datetime | None = None

    # UC2 — nächste Fahrt (trip_* = bindende Fahrt, sonst die nächste)
    trip_title: str = ""
    trip_location: str = ""
    trip_calendar: str = ""
    trip_start: datetime | None = None       # Termin-Beginn
    trip_departure: datetime | None = None   # Abfahrt = Beginn − Fahrzeit − Puffer
    charge_threshold_ct: float | None = None  # v0.20: gerechnete Ladefreigabe
    trip_travel_minutes: int | None = None
    trip_distance_km: float | None = None
    trip_required_soc: int | None = None
    trip_plan_set: bool = False
    trip_reason: str = ""
    # Alle ausgewerteten Fahrten im Lookahead — damit im Sensor sichtbar ist,
    # was UC2 kennt, und nicht nur der eine gewählte Termin
    trips: list[dict] = field(default_factory=list)
    # Plug-in-Reminder: Deadline + Stand der Eskalation (für Sensor/Diagnose)
    trip_plugin_deadline: datetime | None = None
    trip_plugin_latest_feasible: datetime | None = None
    trip_extra_cost_eur: float | None = None
    plugin_reminder_kind: str = ""   # "" | "ankunft" | "fahrt"

    # Forecast (Tibber)
    forecast_slots: list[PriceSlot] = field(default_factory=list)
    cheapest_2h_start: datetime | None = None
    cheapest_2h_end: datetime | None = None
    cheapest_2h_avg: float | None = None
    expensive_2h_start: datetime | None = None
    expensive_2h_end: datetime | None = None
    expensive_2h_avg: float | None = None
    cheapest_4h_start: datetime | None = None
    cheapest_4h_end: datetime | None = None
    cheapest_4h_avg: float | None = None
    expensive_4h_start: datetime | None = None
    expensive_4h_end: datetime | None = None
    expensive_4h_avg: float | None = None

    # UC10
    uc10_spread_eur: float = 0.0
    uc10_idle_active: bool = False
    uc14_active: bool = False
    uc14_spread_ct: float = 0.0
    uc14_window_minutes: int = 0
    uc14_needed_minutes: int = 0

    # UC12 — Kühlung
    cooling_active: bool = False    # ob UC12 die Freigabe gerade gegeben hat
    abluft_temp: float = 0.0
    zuluft_temp: float | None = None  # v0.20.17 Heizbetrieb-Erkennung (UC12)
    abluft_trend_c_per_h: float | None = None  # v0.17.2 Trend-Tracker (None = zu wenig Samples)
    humidity_proxy_pct: float = 50.0           # OG max(HT-Office, HT-Schlaf) oder TP357-Fallback (UC12 B)
    ht_office_temp: float | None = None        # v0.18: Shelly BLU H&T Office
    ht_office_rh: float | None = None
    ht_schlaf_temp: float | None = None        # v0.18: BTHome H&T Schlafzimmer
    ht_schlaf_rh: float | None = None
    # v0.20.29: Median aus H&T, Klimaanlage und Proxon-Panel (siehe klima.py)
    raum_office_temp: float | None = None
    raum_schlaf_temp: float | None = None
    cool_enable_on: bool = False    # tatsächlicher Switch-Status
    cool_snooze_until: datetime | None = None  # Reminder-Snooze (aus Helper)
    # v0.20.9: läuft die Freigabe *wegen Hitze* bzw. *wegen PV-Überschuss*?
    # Jedes Totband hängt an seinem eigenen Grund, keines am Schalter. Nach
    # Neustart beide False — die sichere Richtung, weil die Bänder dann erst
    # wieder an der nackten Schwelle einrasten.
    cool_heat_forced: bool = False
    cool_pv_forced: bool = False

    # EMHASS — externer LP-Optimizer (v0.9.0)
    emhass_status: str = "unknown"           # "Optimal" wenn EMHASS bereit
    emhass_p_batt_plan: float = 0.0          # W, EMHASS-Plan für jetzt
    emhass_p_deferrable0_plan: float = 0.0   # W, T300-Heizstab Plan (current slot)
    heizstab_schedule: list[DeferrableSlot] = field(default_factory=list)  # 24h Forward-Plan
    heizstab_plan_signal: str = "unbekannt"  # "on" | "off" | "unbekannt" (v0.20.11)
    emhass_available: bool = False           # ob EMHASS-Daten nutzbar

    # Sauna-Plan (v0.20.26) — Eingabe für EMHASS, Wattson schaltet nichts
    sauna_plan: SaunaPlan | None = None
    sauna_grund: str = "kein Termin, Sauna aus"

    # UC11 — Klimaanlagen OG
    urlaub_mode: bool = False
    frischluft_temp: float = 20.0            # Außen via Proxon
    forecast_max_temp_c: float | None = None  # heutiger Höchstwert, None = unbekannt
    klima_office_target: float = 23.0
    klima_office_current: float = 22.0
    klima_office_hvac: str = "off"
    klima_schlaf_target: float = 23.0
    klima_schlaf_current: float = 22.0
    klima_schlaf_hvac: str = "off"
    proxon_soll_office: float = 21.0
    proxon_soll_schlaf: float = 21.0
    # UC11 v2 — Anwesenheit
    christian_home: bool = True
    sonja_home: bool = True
    all_away: bool = False
    all_away_since: datetime | None = None  # für Long-Away-Erkennung

    # UC-Status (für Sensoren) — string-werte: aktiv / disabled / user-override / dry-run
    uc_status: dict[str, str] = field(default_factory=dict)
    uc_reason: dict[str, str] = field(default_factory=dict)

    # intern
    low_soc_notified: bool = False


class WattsonCoordinator(DataUpdateCoordinator[WattsonData]):

    def __init__(self, hass: HomeAssistant, dry_run: bool,
                 trip_cfg: WattsonTripConfig | None = None,
                 e3dc: E3DCClient | None = None,
                 evcc: EvccClient | None = None) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=SCAN_INTERVAL_SECONDS),
        )
        self._dry_run = dry_run
        self._trip_cfg = trip_cfg
        self._e3dc = e3dc
        self._evcc = evcc or EvccClient(hass, DEFAULT_EVCC_URL)
        self._prev: WattsonData = WattsonData(dry_run=dry_run)
        # UC2-Fahrplan liegt persistiert im OverrideManager (MISC_UC2_PLAN),
        # damit ein HA-Restart keinen manuell gelöschten Plan neu setzt.
        # Anstecken-Erinnerung: seit wann steht das Auto zuhause, wann zuletzt erinnert
        self._car_home_since: datetime | None = None
        # Ankunft zählt nur nach gesehenem "weg". Nach einem Neustart steht
        # das Auto oft längst da — das ist kein Heimkommen.
        self._car_was_away = False
        self._plugin_reminder_sent_at: datetime | None = None
        self._last_max_discharge: int | None = None  # für UC10 override-detection
        self._all_away_since: datetime | None = None  # Tracking für UC11 v2
        # UC6-Hysterese: verhindert 5-min-Mode-Oszillation
        self._uc6_last_mode_change_utc: datetime | None = None
        self._uc6_last_set_target: str | None = None
        # evcc-alwaysCharge-Selector (neues Mode-Schema), lazy erkannt
        self._evcc_always_charge_id: str | None = None
        # UC14-Grid-Charge: Memo für POST-verify (nächster cycle prüft ob persistiert)
        self._uc14_active: bool = False
        # Ticks in Folge ohne EMHASS-Ladewunsch — Kappe gegen den
        # Hänger, wenn p_batt dauerhaft auf 0.00 stehen bleibt.
        self._uc14_nonneg_ticks: int = 0
        self._last_max_charge: int | None = None
        # UC11-Advisor: Notify-Cooldown pro Raum
        self._uc11_last_notify_utc: dict[str, datetime] = {}
        # EMHASS-Staleness: Notify einmal pro Stale-Phase
        self._emhass_stale_notified: bool = False
        # UC12-Kühl-Reminder: Notify-Cooldown (Override-Pfad)
        self._uc12_last_reminder_utc: datetime | None = None
        # UC12-Heat-Notify: Notify-Cooldown (Auto-Pfad, Force-Hitze v0.17)
        self._uc12_last_heat_notify_utc: datetime | None = None
        # v0.20.9 Mindest-Verweildauer: Zeitpunkt des letzten *eigenen* Writes
        # auf die Kühl-Freigabe. Nicht `last_changed` des Switch: das setzt HA
        # bei jedem `unavailable`-Blip zurück (Proxon-Modbus flappt), und dann
        # liefe die Sperre gegen ihren Zweck — sie soll das eigene Takten
        # bremsen, nicht auf Fremdzustände reagieren. None = noch nie
        # geschaltet (auch nach Restart) → hält nichts auf.
        self._uc12_last_switch_at: datetime | None = None
        # v0.20.17: seit wann die Abluft ununterbrochen über der Hitze-Schwelle liegt
        self._uc12_hitze_seit: datetime | None = None
        # v0.20.23: Tagesvorhersage, stündlich geholt — Tag, Höchstwert, Abrufzeit
        self._forecast_tag: date | None = None
        self._forecast_max_c: float | None = None
        self._forecast_geholt: datetime | None = None
        self._forecast_fehler_gemeldet: bool = False
        # v0.20.13: Schreib-Ziel-Prüfung einmalig im ersten Tick nach dem Hochlauf
        self._entities_checked: bool = False
        # Sauna: zuletzt gelesene Termine — antwortet der Kalender nicht, wird
        # mit ihnen weitergerechnet (nicht der alte Plan eingefroren: ein
        # selbst erkannter Plan muss enden, sobald die Sauna aus ist)
        self._sauna_termine: list[SaunaTermin] = []
        self._sauna_kalender_versuch: datetime | None = None
        self._sauna_kalender_ok = True
        self._sauna_plan: SaunaPlan | None = None
        # v0.20.20: Start-Freigabe — erst handeln, wenn Kern-Sensoren/Dienste da
        self._running_seit: datetime | None = None
        self._start_freigegeben: bool = False
        self._start_retry_unsub = None
        # v0.17.2 Trend-Tracker: Abluft-Samples (ts, °C) der letzten Stunde.
        # v0.17.3: wird nach Restart einmalig aus der Recorder-Historie geseedet.
        self._abluft_samples: deque[tuple[datetime, float]] = deque(maxlen=24)
        self._trend_seeded: bool = False
        # UC4b plan-aware: Anti-Jitter-Counter + Safety-Reminder-Cooldown
        self._uc4b_off_signal_count: int = 0
        # UC6 plan-aware: Downshift-Confirmation-Counter (v0.17.1)
        self._uc6_downshift_count: int = 0
        self._uc4b_last_reminder_utc: datetime | None = None
        # v0.20.11: Zeitpunkt des letzten eigenen Heizstab-Writes (Verweildauer)
        self._uc4b_last_switch_at: datetime | None = None
        # v0.18.8: Heizstab-Failsafe-Push-Cooldown + laufende Legionellen-Aufheizung
        self._heizstab_failsafe_notify_utc: datetime | None = None
        self._legionella_active: bool = False
        self._override = OverrideManager(
            hass,
            [UCDefinition(uc_id, display, default)
             for uc_id, _slug, display, default in UC_DEFINITIONS],
        )

    @property
    def override(self) -> OverrideManager:
        return self._override

    def on_uc_resume(self, uc_id: str) -> None:
        """Hook: ein UC-Resume wurde gedrückt — Coordinator-Memory-State zurücksetzen
        damit nächster Cycle nicht wieder "Override neu erkannt" detected.

        Notwendig weil UC10/UC14 ihren Override-Detect über coordinator-Memory
        (`_last_max_discharge`, `_last_max_charge`) machen, nicht über den
        OverrideManager's `_actions` Dict.
        """
        if uc_id == "uc10":
            self._last_max_discharge = None
        if uc_id == "uc14":
            self._last_max_charge = None
            self._uc14_active = False
            self._uc14_nonneg_ticks = 0
        if uc_id == "uc6":
            # Mode-Hysterese vergessen damit nächster Cycle sauber neu greift
            self._uc6_last_mode_change_utc = None
            self._uc6_last_set_target = None
        _LOGGER.info("Coordinator state reset für UC %s nach Resume", uc_id)

    #: Entities, auf die Wattson *schreibt*. Fehlt eine, ist der zugehörige UC
    #: stumm wirkungslos — `_fval` liefert den Default, `_try_act` ruft einen
    #: Service auf eine Entity, die es nicht gibt, und meldet trotzdem Erfolg.
    #: Genau so stand der T300-Sollwert 14 Tage auf 52,0, während UC4a
    #: „günstigste 2h → 55 °C" protokollierte (gefunden 20.09.2026).
    CRITICAL_WRITE_ENTITIES: tuple[str, ...] = (
        ENTITY_T300_SOLL,
        ENTITY_T300_BOOST_TEMP,
        ENTITY_T300_HEIZSTAB,
        ENTITY_PROXON_COOL_ENABLE,
        ENTITY_EVCC_MODE,
        ENTITY_KLIMA_OFFICE,
        ENTITY_KLIMA_SCHLAFZIMMER,
    )

    #: Ohne diese Werte entscheidet Wattson auf Ersatzwerten. Gewartet wird
    #: auf einen *Wert*, nicht nur auf die Entity — Proxon legt seine Entities
    #: an, bevor der erste Poll durch ist. Die Klimaanlagen fehlen bewusst:
    #: stromlos (Winter) sind sie dauerhaft `unavailable`.
    START_ENTITIES: tuple[str, ...] = (
        ENTITY_PROXON_ABLUFT,
        ENTITY_PROXON_ZULUFT,
        ENTITY_PROXON_COOL_ENABLE,
        ENTITY_T300_TANK,
        ENTITY_T300_SOLL,
        ENTITY_T300_HEIZSTAB,
        ENTITY_BATTERY_SOC,
        ENTITY_PV_POWER,
        ENTITY_PRICE,
        ENTITY_PRICE_LEVEL,
        ENTITY_EVCC_MODE,
    )
    #: Dienste, die ein Tick aufruft und die erst mit ihrer Integration kommen.
    START_DIENSTE: tuple[str, ...] = (
        "tibber.get_prices",
        "calendar.get_events",
        NOTIFY_SERVICE,
    )

    def _start_pruefen(self, now: datetime) -> tuple[bool, str]:
        """Start-Freigabe (siehe start.py). Einmal erteilt, gilt sie bis zum Neustart."""
        if self._start_freigegeben:
            return True, ""
        if self._running_seit is None:
            self._running_seit = now
        entities, dienste = self._start_abhaengigkeiten(now)
        fehlend = fehlende_abhaengigkeiten(
            entities=entities,
            dienste=dienste,
            zustand=lambda e: self._raw_state(e),
            dienst_da=self.hass.services.has_service,
        )
        wartet_min = (now - self._running_seit).total_seconds() / 60
        frei, grund = start_freigabe(fehlend=fehlend, wartet_min=wartet_min)
        if frei:
            self._start_freigegeben = True
            if fehlend:
                _LOGGER.warning("Wattson: %s", grund)
            else:
                _LOGGER.info("Wattson: Start-Freigabe nach %.1f min", wartet_min)
        else:
            _LOGGER.info("Wattson: %s", grund)
            self._start_retry_planen()
        return frei, grund

    def _start_abhaengigkeiten(self, now: datetime) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """Im Festpreis-Zeitraum gibt es keine Tibber-Preise — dann Nord Pool statt Tibber."""
        if not festpreis_aktiv(now, TARIF_FEST_AB, TARIF_FEST_BIS):
            return self.START_ENTITIES, self.START_DIENSTE
        tibber_entities = (ENTITY_PRICE, ENTITY_PRICE_LEVEL)
        entities = tuple(e for e in self.START_ENTITIES if e not in tibber_entities)
        dienste = tuple(
            "nordpool.get_price_indices_for_date" if d == "tibber.get_prices" else d
            for d in self.START_DIENSTE
        )
        return entities, dienste

    def _raw_state(self, entity_id: str) -> str | None:
        st = self.hass.states.get(entity_id)
        return st.state if st is not None else None

    def _start_retry_planen(self) -> None:
        """Während des Wartens nicht 5 min bis zum nächsten Tick stehen."""
        if self._start_retry_unsub is not None:
            return

        @callback
        def _erneut(_now) -> None:
            self._start_retry_unsub = None
            self.hass.async_create_task(self.async_request_refresh())

        self._start_retry_unsub = async_call_later(
            self.hass, NEUER_VERSUCH_S, _erneut,
        )

    async def async_shutdown(self) -> None:
        if self._start_retry_unsub is not None:
            self._start_retry_unsub()
            self._start_retry_unsub = None
        await super().async_shutdown()

    def _nur_lesend(self, s: WattsonData, grund: str) -> WattsonData:
        """Tick ohne Eingriff: Sensoren zeigen Werte, kein UC handelt."""
        s.t300_target = s.t300_solltemperatur
        s.t300_reason = grund
        for uc_id, _slug, _display, _default in UC_DEFINITIONS:
            s.uc_status[uc_id] = "startet"
            s.uc_reason[uc_id] = f"{grund} — kein Eingriff"
        s.last_actions = [f"{grund} — kein Eingriff"]
        self._prev = s
        return s

    async def async_setup(self) -> None:
        """Wird vom __init__ vor first_refresh aufgerufen."""
        await self._override.async_load()

    def _warn_missing_entities(self) -> None:
        """Schreib-Ziele prüfen, die es gar nicht gibt.

        Kostet einen Log-Eintrag und hätte den UC4a-Ausfall am ersten Tag
        sichtbar gemacht statt nach Monaten. Kein harter Abbruch: ein stummer
        UC ist besser als ein Wattson, der gar nicht hochkommt.

        ⚠️ Läuft im **ersten Tick nach dem Hochlauf**, nicht in `async_setup`.
        v0.20.12 prüfte dort — und meldete beim ersten echten Start am
        22.09.2026 prompt alle sieben Ziele als fehlend, obwohl jedes existierte:
        proxon, evcc und die Klima-Integration legen ihre Entities später an.
        Ein Wächter, der immer anschlägt, sagt nichts.
        """
        fehlend = [
            entity_id for entity_id in self.CRITICAL_WRITE_ENTITIES
            if self.hass.states.get(entity_id) is None
        ]
        self._entities_checked = True
        if fehlend:
            _LOGGER.warning(
                "Wattson: %d Schreib-Ziel(e) existieren nicht — die zugehörigen "
                "UCs laufen wirkungslos: %s", len(fehlend), ", ".join(fehlend),
            )
        else:
            _LOGGER.info(
                "Wattson: alle %d Schreib-Ziele vorhanden",
                len(self.CRITICAL_WRITE_ENTITIES),
            )

    @property
    def dry_run(self) -> bool:
        return self._dry_run

    @dry_run.setter
    def dry_run(self, value: bool) -> None:
        self._dry_run = value
        if self.data:
            self.data.dry_run = value

    def _state(self, entity_id: str, default=None):
        state = self.hass.states.get(entity_id)
        if state is None or state.state in ("unknown", "unavailable"):
            return default
        return state.state

    # ── evcc-Mode-Schema (siehe evcc_modes) ──────────────────────────────────

    def _evcc_new_scheme(self) -> bool:
        return is_new_scheme(self._attr(ENTITY_EVCC_MODE, "options"))

    def _evcc_always_charge_entity(self) -> str | None:
        """Den `alwaysCharge`-Selector der Ladepunkt-Device finden.

        Nicht als Konstante: die Entity-ID entsteht aus dem übersetzten Namen
        ("Mit min. laden"), und sie existiert erst, nachdem evcc auf das neue
        Schema gesprungen ist. Erkannt wird sie an ihrem Optionssatz, der im
        evcc-Namensraum eindeutig ist. Ergebnis wird gecacht, die Suche läuft
        also einmal nach dem Upgrade.
        """
        cached = self._evcc_always_charge_id
        if cached and self.hass.states.get(cached) is not None:
            return cached
        for state in self.hass.states.async_all("select"):
            if not state.entity_id.startswith("select.evcc_"):
                continue
            if set(state.attributes.get("options") or []) == set(ALWAYS_CHARGE_OPTIONS):
                self._evcc_always_charge_id = state.entity_id
                _LOGGER.info("evcc: alwaysCharge-Selector erkannt — %s", state.entity_id)
                return state.entity_id
        return None

    def _evcc_mode_normalized(self) -> str:
        """Ist-Modus in Wattsons Vokabular, egal welches evcc-Schema läuft."""
        raw = self._state(ENTITY_EVCC_MODE, "pv") or "pv"
        always_charge = None
        if raw == "smart":
            ac_entity = self._evcc_always_charge_entity()
            if ac_entity is None:
                _LOGGER.warning(
                    "evcc steht auf 'smart', aber kein alwaysCharge-Selector "
                    "gefunden — lese als 'pv'"
                )
            else:
                always_charge = self._state(ac_entity)
        return normalize_mode(raw, always_charge)

    def _von_hand_seit(self, entity_id: str, seit: datetime) -> bool:
        """Hat ein Mensch die Entity nach `seit` angefasst?

        Anders als `_user_touch_at` zählt auch eine reine Attribut-Änderung
        (z.B. Sollwert von Hand verstellt): die ändert `last_updated` und den
        Context, nicht aber `last_changed`.
        """
        state = self.hass.states.get(entity_id)
        if state is None or state.context is None or not state.context.user_id:
            return False
        return state.last_updated > seit

    def _user_touch_at(self, entity_id: str) -> datetime | None:
        """Zeitpunkt der letzten Änderung, die HA einem Menschen zuschreibt.

        HA hängt an jeden State den Context des auslösenden Vorgangs. Ein Klick
        im Dashboard, in der App oder per Sprachbefehl trägt eine `user_id`;
        Service-Calls aus Integrationen (also auch Wattsons eigene) tragen keine.
        Damit ist ein Hand-Eingriff eindeutig erkennbar — im Gegensatz zum
        Wertevergleich, der „User schaltet zurück" und „Write kam nicht an"
        nicht unterscheiden kann.
        """
        state = self.hass.states.get(entity_id)
        if state is None or state.context is None or not state.context.user_id:
            return None
        return state.last_changed

    def _uc12_dwell_minutes(self, now: datetime) -> float | None:
        """Minuten seit Wattsons letztem Schalten der Kühl-Freigabe.

        Grundlage der Mindest-Verweildauer (v0.20.9). Gemessen wird der eigene
        Write, nicht `last_changed` des Switch: HA setzt `last_changed` auch bei
        `unavailable` und beim Restore nach Neustart, und der Proxon-Modbus
        flappt (Stale-Frame-Debt). Eine Sperre, die bei jedem Blip von vorn
        zählt, hält irgendwann alles auf — sie soll aber nur das eigene Takten
        bremsen. None (noch nie geschaltet, auch nach Restart) hält nichts auf.
        """
        if self._uc12_last_switch_at is None:
            return None
        return (now - self._uc12_last_switch_at).total_seconds() / 60

    def _uc12_hitze_dauer_minutes(
        self, abluft_c: float, heat_c: float, now: datetime,
    ) -> float:
        """Minuten über der Hitze-Schwelle (siehe `forecast.hitze_uhr`).

        Nach einem Neustart beginnt die Messung neu.
        """
        self._uc12_hitze_seit, dauer = hitze_uhr(
            seit=self._uc12_hitze_seit, abluft_c=abluft_c, heat_c=heat_c, now=now,
        )
        return dauer

    def _uc4b_dwell_minutes(self, now: datetime) -> float | None:
        """Minuten seit Wattsons letztem Schalten des Heizstabs. None = unbekannt."""
        if self._uc4b_last_switch_at is None:
            return None
        return (now - self._uc4b_last_switch_at).total_seconds() / 60

    def _attr(self, entity_id: str, attribute: str, default=None):
        state = self.hass.states.get(entity_id)
        if state is None:
            return default
        return state.attributes.get(attribute, default)

    def _fval(self, entity_id: str, default: float = 0.0) -> float:
        try:
            return float(self._state(entity_id, default))
        except (TypeError, ValueError):
            return default

    def _fval_or_none(self, entity_id: str) -> float | None:
        raw = self._state(entity_id)
        if raw is None:
            return None
        try:
            return float(raw)
        except (TypeError, ValueError):
            return None

    def _attr_fval_or_none(self, entity_id: str, attribute: str) -> float | None:
        state = self.hass.states.get(entity_id)
        if state is None or state.state in ("unavailable", "unknown"):
            return None
        try:
            return float(state.attributes.get(attribute))
        except (TypeError, ValueError):
            return None

    def _ival(self, entity_id: str, default: int = 0) -> int:
        return int(self._fval(entity_id, default))

    def _dtval(self, entity_id: str) -> datetime | None:
        raw = self._state(entity_id)
        if not raw:
            return None
        try:
            return datetime.fromisoformat(raw)
        except (ValueError, TypeError):
            return None

    async def _forecast_tages_max(self) -> float | None:
        """Heutige Höchsttemperatur, höchstens alle `FORECAST_REFRESH_MIN` geholt.

        Gehalten wird der höchste Wert des Tages (`tages_max_merken`), weil
        met.no für heute nur die restlichen Stunden zählt.

        Nur ein Erfolg startet die Wartezeit. v0.20.23 merkte auch den
        Fehlschlag: beim HA-Start war `weather.gerdihome` im ersten Tick noch
        nicht geladen, und die Vorhersage fehlte danach eine Stunde lang
        (17.10.2026, 21:21). Jetzt wird jeden Tick neu gefragt, gewarnt aber
        nur einmal bis zum nächsten Erfolg.
        """
        now = dt_util.now()
        heute = now.date()
        if (
            self._forecast_tag == heute
            and self._forecast_geholt is not None
            and now - self._forecast_geholt < timedelta(minutes=FORECAST_REFRESH_MIN)
        ):
            return self._forecast_max_c
        try:
            response = await self.hass.services.async_call(
                "weather", "get_forecasts",
                {"entity_id": ENTITY_WEATHER_FORECAST, "type": "daily"},
                blocking=True, return_response=True,
            )
        except HomeAssistantError as e:
            _LOGGER.debug("Wetter-Vorhersage nicht verfügbar: %s", e)
            response = None
        wert = tages_max_aus_forecast(
            response, ENTITY_WEATHER_FORECAST, heute, now.tzinfo,
        )
        if wert is None:
            if not self._forecast_fehler_gemeldet:
                _LOGGER.warning(
                    "Keine Tages-Höchsttemperatur für %s aus %s — frage jeden Tick neu",
                    heute, ENTITY_WEATHER_FORECAST,
                )
                self._forecast_fehler_gemeldet = True
        else:
            self._forecast_geholt = now
            self._forecast_fehler_gemeldet = False
        self._forecast_tag, self._forecast_max_c = tages_max_merken(
            tag=self._forecast_tag, max_c=self._forecast_max_c,
            heute=heute, wert=wert,
        )
        return self._forecast_max_c

    async def _fetch_price_forecast(self, s: WattsonData, now: datetime) -> list[PriceSlot]:
        """Preis-Slots für die Planung, je nach Tarif aus Tibber oder Nord Pool.

        Festpreis-Zeitraum: immer Nord Pool (Signalpreis, preisquelle.py).
        Sonst Tibber; liefert Tibber nichts (Vertrag beendet, Ausfall), springt
        Nord Pool ein — fehlende Preise sind nicht neutral (start.py).
        """
        if festpreis_aktiv(now, TARIF_FEST_AB, TARIF_FEST_BIS):
            s.tarif = "festpreis"
            s.kosten_eur_kwh = TARIF_FEST_EUR_KWH
            slots = await self._fetch_nordpool_forecast(now)
            s.preisquelle = "nordpool" if slots else "keine"
            return slots
        slots = await self._fetch_tibber_forecast()
        if slots:
            s.preisquelle = "tibber"
            return slots
        slots = await self._fetch_nordpool_forecast(now)
        s.preisquelle = "nordpool" if slots else "keine"
        return slots

    async def _fetch_nordpool_forecast(self, now: datetime) -> list[PriceSlot]:
        """Day-Ahead DE-LU von heute + morgen (morgen ab ~13 Uhr), 15-min-Slots."""
        entries = self.hass.config_entries.async_entries("nordpool")
        if not entries:
            _LOGGER.warning("Nord Pool nicht eingerichtet — keine Börsenpreise")
            return []
        entry_id = entries[0].entry_id
        heute = now.date()
        slots: list[PriceSlot] = []
        for tag in (heute, heute + timedelta(days=1)):
            try:
                response = await self.hass.services.async_call(
                    "nordpool", "get_price_indices_for_date",
                    {
                        "config_entry": entry_id,
                        "date": tag.isoformat(),
                        "areas": [NORDPOOL_AREA],
                        "currency": "EUR",
                        "resolution": 15,
                    },
                    blocking=True, return_response=True,
                )
            except HomeAssistantError as e:
                # Morgen fehlt vor ~13 Uhr regulär — nur heute ist ein Fehler
                if tag == heute:
                    _LOGGER.warning("Nord Pool nicht verfügbar: %s", e)
                continue
            slots.extend(parse_nordpool_response(response, NORDPOOL_AREA, now.tzinfo))
        slots.sort(key=lambda x: x.start)
        if not slots:
            _LOGGER.warning("Nord-Pool-Forecast leer")
        return slots

    def _preis_aus_slots(self, s: WattsonData, now: datetime) -> None:
        """Aktueller Preis, Rang und Stufe aus den Slots statt aus Tibber-Sensoren."""
        rang = rang_im_tag(s.forecast_slots, now)
        aktuell = next(
            (x for x in s.forecast_slots if x.start <= now < x.end), None,
        )
        if aktuell is None:
            return
        s.price = aktuell.price
        s.price_ranking = rang if rang is not None else 0.5
        s.price_level = level_aus_rang(rang)

    async def _fetch_tibber_forecast(self) -> list[PriceSlot]:
        # Default-Call liefert nur aktuellen Tag — explizit start/end angeben
        # damit auch morgige Day-Ahead-Preise enthalten sind (ab ~13:00 verfügbar)
        #
        # Start am Beginn der laufenden Viertelstunde (v0.20.35): mit `start=now`
        # fehlte der laufende Slot. Das teuerste 2h-Fenster lag dadurch immer
        # mindestens eine Viertelstunde in der Zukunft, „jetzt" war nie drin —
        # UC4a senkte den T300 in den teuersten Stunden nie ab (zwei Wochen bis
        # 04.12.2026 kein einziges Mal 45 °C). Nord Pool liefert den ganzen Tag.
        now = dt_util.now()
        start = viertelstunde_start(now)
        end = (now + timedelta(days=2)).replace(
            hour=0, minute=0, second=0, microsecond=0,
        )
        try:
            response = await self.hass.services.async_call(
                "tibber", "get_prices",
                {"start": start.isoformat(), "end": end.isoformat()},
                blocking=True, return_response=True,
            )
        except HomeAssistantError as e:
            _LOGGER.warning("Tibber-Forecast nicht verfügbar: %s", e)
            return []
        slots = parse_tibber_response(response)
        if not slots:
            _LOGGER.warning("Tibber-Forecast leer")
        return slots

    async def _act(self, domain: str, service: str, **kwargs) -> str:
        """Ungetrackte Aktion (z.B. Notify) — kein Override-Check."""
        desc = f"{domain}.{service}({kwargs})"
        if self._dry_run:
            _LOGGER.info("[DRY-RUN] %s", desc)
        else:
            await self.hass.services.async_call(domain, service, kwargs, blocking=False)
            _LOGGER.info("Aktion: %s", desc)
        return desc

    def _uc6_hysteresis_block(self, new_target: str, now: datetime) -> str | None:
        """Returns block-reason wenn UC6-Mode-Switch wegen Hysterese unterdrückt wird,
        sonst None (= darf wechseln).

        Logik: nach Wattson-eigenem Mode-Set muss UC6_MODE_HOLD_MINUTES vergehen
        bevor erneut gewechselt werden darf. Verhindert 5-min-Oszillation wenn
        EMHASS-Plan an der Schwelle pendelt. Erzwungener Wechsel wird erst nach
        Ablauf erlaubt — User-Override-Pfad (externe Änderung) bleibt unberührt.
        """
        if self._uc6_last_mode_change_utc is None:
            return None
        # neuer Target identisch zu zuletzt gesetztem → kein Wechsel, kein Block
        if new_target == self._uc6_last_set_target:
            return None
        elapsed = dt_util.utcnow() - self._uc6_last_mode_change_utc
        hold = timedelta(minutes=UC6_MODE_HOLD_MINUTES)
        if elapsed >= hold:
            return None
        remaining = int((hold - elapsed).total_seconds() // 60) + 1
        return (f"letzter Set {self._uc6_last_set_target!r} vor "
                f"{int(elapsed.total_seconds()//60)} min, "
                f"min-Halt {UC6_MODE_HOLD_MINUTES} min (Rest {remaining} min)")

    def _uc_idle_status(self, uc_id: str) -> str:
        """Status wenn UC im Tick aktiv geblieben ist aber keine Aktion nötig war."""
        if not self._override.is_enabled(uc_id):
            return "disabled"
        if self._override.in_cooldown(uc_id):
            remaining = self._override.cooldown_remaining_minutes(uc_id)
            return f"user-override ({remaining}min Rest)"
        return "aktiv"

    async def _try_act(
        self, uc_id: str, entity_id: str, value_for_track,
        domain: str, service: str, service_data: dict,
        extra_writes: list[tuple[str, object, str, str, dict]] | None = None,
    ) -> tuple[bool, str]:
        """Override-bewusste Aktion. Returns (acted, reason).

        `extra_writes` sind weitere Writes, die zu *derselben* Entscheidung
        gehören und deshalb gemeinsam stehen oder fallen müssen — je Eintrag
        `(entity_id, value_for_track, domain, service, service_data)`. Nötig
        seit evcc den Lademodus auf zwei Selectors verteilt (siehe
        `evcc_modes`): ein Override auf einem der beiden muss auch den anderen
        stoppen, sonst schriebe Wattson einen halben Modus.
        """
        if not self._override.is_enabled(uc_id):
            return False, "disabled"

        if self._override.in_cooldown(uc_id):
            remaining = self._override.cooldown_remaining_minutes(uc_id)
            return False, f"user-override ({remaining}min Rest)"

        writes = [(entity_id, value_for_track, domain, service, service_data)]
        writes.extend(extra_writes or [])

        # User-Eingriff seit letzter Wattson-Aktion? (v0.18.7: dreiwertig —
        # ein nie angekommener Write ist KEIN Override, sondern Retry-Fall)
        # Erst alle prüfen, dann alle schreiben: ein Abbruch mittendrin ließe
        # `mode` und `alwaysCharge` in einer Kombination zurück, die niemand
        # entschieden hat.
        currents: list = []
        for w_entity, *_ in writes:
            current = self._state(w_entity)
            currents.append(current)
            verdict = await self._override.async_check_action(
                w_entity, current,
                user_touch_at=self._user_touch_at(w_entity), uc_id=uc_id,
            )
            if verdict == "override":
                await self._override.async_record_override(uc_id, w_entity, current)
                remaining = self._override.cooldown_remaining_minutes(uc_id)
                return False, f"user-override neu erkannt ({remaining}min Rest)"

        desc = " + ".join(
            f"{w_domain}.{w_service}({w_data})"
            for _, _, w_domain, w_service, w_data in writes
        )
        if self._dry_run:
            _LOGGER.info("[DRY-RUN] %s", desc)
            return True, f"DRY-RUN: {desc}"

        for (w_entity, w_value, w_domain, w_service, w_data), current in zip(
            writes, currents
        ):
            # Auf die Antwort warten und den Zielwert zurücklesen, bei Bedarf
            # bis zu dreimal (siehe schreiben.py). Gebucht wird nur, was
            # angekommen ist — ein verlorener Write kann so nie zum
            # Phantom-Override werden.
            fehler = await schreiben_bestaetigt(
                lambda d=w_domain, sv=w_service, data=w_data: self._call_blocking(
                    d, sv, data,
                ),
                lambda e=w_entity: self._state(e),
                lambda ist, ziel=w_value: values_equal(ziel, ist),
            )
            if fehler is not None:
                _LOGGER.error(
                    "UC %s: Write %s.%s auf %s nicht angekommen (%s) — "
                    "nächster Tick versucht es erneut",
                    uc_id, w_domain, w_service, w_entity, fehler,
                )
                # HA-MELDUNG: Hier wäre die Stelle für eine Benachrichtigung
                # (persistent_notification oder Push), falls sich zeigt, dass
                # das Log allein nicht reicht. Sinnvoll erst, wenn derselbe
                # Write über mehrere Ticks scheitert.
                return False, f"Write nicht angekommen: {w_entity} ({fehler})"
            await self._override.async_record_action(
                uc_id, w_entity, w_value, prev_value=current, confirmed=True,
            )
        _LOGGER.info("Aktion: %s", desc)
        return True, desc

    async def _set_plan_bestaetigt(
        self, cfg: WattsonTripConfig, soc: int, when: datetime,
    ) -> str | None:
        """evcc-Fahrplan setzen und erst gelten lassen, wenn HA ihn zeigt (v0.20.21).

        evcc quittiert den Plan in der API-Antwort, der Override-Abgleich liest
        aber den HA-Sensor — und der zieht erst beim nächsten Poll von
        evcc_intg nach. Bis v0.20.20 wurde der Plan sofort unbestätigt gebucht;
        kam der Sensor nicht nach, lief er in dieselbe Grace-Falle wie der
        Heizstab am 08.10. Jetzt: API, Sensor gezielt aktualisieren,
        zurücklesen, bei Bedarf bis zu dreimal (siehe schreiben.py).
        Returns None bei Erfolg, sonst den Grund.
        """
        async def _setzen() -> None:
            if not await self._evcc.set_vehicle_plan(cfg.evcc_vehicle_name, soc, when):
                raise HomeAssistantError("evcc-API hat den Plan nicht bestätigt")
            try:
                await self._call_blocking(
                    "homeassistant", "update_entity",
                    {"entity_id": ENTITY_EVCC_PLAN_SOC},
                )
            except Exception as err:  # noqa: BLE001 — Zurücklesen entscheidet
                _LOGGER.debug("UC2: update_entity fehlgeschlagen: %s", err)

        fehler = await schreiben_bestaetigt(
            _setzen,
            lambda: self._state(ENTITY_EVCC_PLAN_SOC),
            lambda ist: values_equal(soc, ist),
        )
        if fehler is not None:
            _LOGGER.error(
                "UC2: Fahrplan %d%% bis %s nicht angekommen (%s) — "
                "nächster Tick versucht es erneut",
                soc, when.strftime("%d.%m %H:%M"), fehler,
            )
            # HA-MELDUNG: Stelle für eine Benachrichtigung, siehe `_try_act`.
        return fehler

    async def _call_blocking(self, domain: str, service: str, data: dict) -> None:
        """Service-Call, der auf die Ausführung wartet — mit Obergrenze."""
        async with asyncio.timeout(WRITE_CALL_TIMEOUT_S):
            await self.hass.services.async_call(domain, service, data, blocking=True)

    async def _async_update_data(self) -> WattsonData:
        s = WattsonData(dry_run=self._dry_run)

        if not self._trend_seeded:
            await self._seed_abluft_trend_from_history()

        # Zustand lesen
        s.price         = self._fval(ENTITY_PRICE)
        s.price_ranking = float(self._attr(ENTITY_PRICE_RANKING, "intraday_price_ranking", 0.5) or 0.5)
        s.price_level   = self._state(ENTITY_PRICE_LEVEL, "normal") or "normal"
        s.pv_power      = round(self._fval(ENTITY_PV_POWER) * 1000)  # kW → W
        s.battery_soc   = self._ival(ENTITY_BATTERY_SOC)
        s.pv_surplus    = self._ival(ENTITY_PV_SURPLUS)
        s.t300_tank_temp       = self._fval(ENTITY_T300_TANK, 50.0)
        s.t300_solltemperatur  = self._fval(ENTITY_T300_SOLL, 52.0)
        s.t300_heizstab_on     = self._state(ENTITY_T300_HEIZSTAB) == "on"
        s.t300_setpoint        = self._fval(ENTITY_T300_SETPOINT, s.t300_solltemperatur)
        s.t300_e_heiz_ziel     = self._fval_or_none(ENTITY_T300_BOOST_TEMP)
        s.t300_demand          = heizstab_kann_wirken(
            tank_c=s.t300_tank_temp, e_heiz_ziel_c=s.t300_e_heiz_ziel,
            hysterese_c=UC4B_ELEMENT_HYSTERESE_C,
        )
        s.car_connected        = self._state(ENTITY_EVCC_CONNECTED) == "on"
        if not s.car_connected:
            await self._forget_evcc_mode_after_unplug()
        s.car_soc              = effective_car_soc(
            connected=s.car_connected,
            evcc_soc=self._fval_or_none(ENTITY_EVCC_SOC),
            car_soc=self._fval_or_none(ENTITY_CAR_SOC),
        )
        s.car_range            = self._ival(ENTITY_EVCC_RANGE)
        s.evcc_mode            = self._evcc_mode_normalized()
        s.sleep_mode           = self._state(ENTITY_SLEEP) == "on"
        s.low_soc_notified     = self._prev.low_soc_notified
        s.cool_heat_forced     = self._prev.cool_heat_forced
        s.cool_pv_forced       = self._prev.cool_pv_forced
        s.abluft_temp          = self._fval(ENTITY_PROXON_ABLUFT, 22.0)
        s.zuluft_temp          = self._fval_or_none(ENTITY_PROXON_ZULUFT)
        s.abluft_trend_c_per_h = self._track_abluft_trend(s.abluft_temp)
        s.ht_office_temp = self._fval_or_none(ENTITY_HT_OFFICE_TEMP)
        s.ht_office_rh   = self._fval_or_none(ENTITY_HT_OFFICE_HUMIDITY)
        s.ht_schlaf_temp = self._fval_or_none(ENTITY_HT_SCHLAFZIMMER_TEMP)
        s.ht_schlaf_rh   = self._fval_or_none(ENTITY_HT_SCHLAFZIMMER_HUMIDITY)
        og_rhs = [v for v in (s.ht_office_rh, s.ht_schlaf_rh) if v is not None]
        s.humidity_proxy_pct = max(og_rhs) if og_rhs else self._fval(ENTITY_HUMIDITY_PROXY, 50.0)
        s.cool_enable_on       = self._state(ENTITY_PROXON_COOL_ENABLE) == "on"
        snooze_ts = self._attr(ENTITY_COOL_SNOOZE, "timestamp", None)
        try:
            s.cool_snooze_until = (
                dt_util.utc_from_timestamp(float(snooze_ts)) if snooze_ts else None
            )
        except (TypeError, ValueError):
            s.cool_snooze_until = None

        # EMHASS State lesen — wenn nicht "Optimal" oder Sensor weg → fallback heuristik
        s.emhass_status = self._state(ENTITY_EMHASS_OPTIM_STATUS, "unknown") or "unknown"
        s.emhass_p_batt_plan = self._fval(ENTITY_EMHASS_P_BATT_FORECAST, 0.0)
        s.emhass_p_deferrable0_plan = self._fval(ENTITY_EMHASS_P_DEFERRABLE0, 0.0)
        # UC4b: Forward-Plan aus EMHASS-Attribut (deferrables_schedule)
        s.heizstab_schedule = parse_deferrable_schedule(
            self._attr(ENTITY_EMHASS_P_DEFERRABLE0, "deferrables_schedule", []),
            key="p_deferrable0",
        )
        # v0.20.11: Plan-Signal für *jetzt* an einer Stelle bestimmen — UC4a
        # (Sollwert-Vorrat) und UC4b (Freigabe) müssen dieselbe Auskunft sehen.
        s.heizstab_plan_signal = heizstab_plan_signal(
            slot_power_w=(
                slot.power
                if (slot := deferrable_slot_at(s.heizstab_schedule, dt_util.now()))
                else None
            ),
            published_now_w=s.emhass_p_deferrable0_plan,
            min_on_w=EMHASS_DEFERRABLE_ON_MIN_W,
        )
        # deferrable1 ist seit v0.20.26 die Sauna (fest eingeplant, siehe
        # sauna.py) — kein Plan, dem Wattson folgt. Die Wallbox ist seit
        # v0.19 kein EMHASS-Deferrable mehr.
        s.emhass_available = s.emhass_status == EMHASS_OPTIM_OK
        if s.emhass_available:
            bsp = self._attr(ENTITY_EMHASS_P_BATT_FORECAST, "battery_scheduled_power", [])
            if bsp:
                try:
                    plan_dt = dt_util.parse_datetime(bsp[0]["date"])
                    age_h = (dt_util.utcnow() - plan_dt.astimezone(dt_util.UTC)).total_seconds() / 3600
                    if age_h > EMHASS_MAX_PLAN_AGE_H:
                        s.emhass_available = False
                        _LOGGER.warning("EMHASS-Plan veraltet (%.1fh) — Heuristik-Fallback", age_h)
                        if not self._emhass_stale_notified and not self._dry_run:
                            self._emhass_stale_notified = True
                            await self.hass.services.async_call(
                                "notify", NOTIFY_SERVICE.split(".", 1)[1],
                                {"title": "Wattson ⚠️ EMHASS-Plan veraltet",
                                 "message": f"EMHASS liefert {age_h:.0f}h alten Plan — optimize.sh prüfen!"},
                                blocking=False,
                            )
                except Exception as ex:  # noqa: BLE001
                    _LOGGER.debug("EMHASS-Stale-Notify fehlgeschlagen: %s", ex)
            else:
                s.emhass_available = False
        if s.emhass_available:
            self._emhass_stale_notified = False

        # UC11 — Klima State
        s.urlaub_mode = self._state(ENTITY_URLAUB_MODE) == "on"
        s.frischluft_temp = self._fval(ENTITY_FRISCHLUFT, 20.0)
        s.proxon_soll_office = float(self._attr(ENTITY_PROXON_CLIMATE_OFFICE, "temperature", 21.0) or 21.0)
        s.proxon_soll_schlaf = float(self._attr(ENTITY_PROXON_CLIMATE_SCHLAFZIMMER, "temperature", 21.0) or 21.0)
        s.klima_office_hvac = self._state(ENTITY_KLIMA_OFFICE, "off") or "off"
        s.klima_office_current = float(self._attr(ENTITY_KLIMA_OFFICE, "current_temperature", 22.0) or 22.0)
        s.klima_office_target = float(self._attr(ENTITY_KLIMA_OFFICE, "temperature", 23.0) or 23.0)
        s.klima_schlaf_hvac = self._state(ENTITY_KLIMA_SCHLAFZIMMER, "off") or "off"
        s.klima_schlaf_current = float(self._attr(ENTITY_KLIMA_SCHLAFZIMMER, "current_temperature", 22.0) or 22.0)
        s.klima_schlaf_target = float(self._attr(ENTITY_KLIMA_SCHLAFZIMMER, "temperature", 23.0) or 23.0)
        s.raum_office_temp = raumtemperatur(
            s.ht_office_temp,
            self._attr_fval_or_none(ENTITY_KLIMA_OFFICE, "current_temperature"),
            self._attr_fval_or_none(ENTITY_PROXON_CLIMATE_OFFICE, "current_temperature"),
        )
        s.raum_schlaf_temp = raumtemperatur(
            s.ht_schlaf_temp,
            self._attr_fval_or_none(ENTITY_KLIMA_SCHLAFZIMMER, "current_temperature"),
            self._attr_fval_or_none(ENTITY_PROXON_CLIMATE_SCHLAFZIMMER, "current_temperature"),
        )
        # Heute-Höchsttemperatur (UC11 Pre-Cool, UC12 Schwellen + Saisonsperre)
        s.forecast_max_temp_c = await self._forecast_tages_max()
        # Anwesenheit (UC11 v2)
        s.christian_home = self._state(ENTITY_PERSON_CHRISTIAN, "unknown") == "home"
        s.sonja_home = self._state(ENTITY_PERSON_SONJA, "unknown") == "home"
        s.all_away = not (s.christian_home or s.sonja_home)
        if s.all_away:
            if self._all_away_since is None:
                self._all_away_since = dt_util.now()
            s.all_away_since = self._all_away_since
        else:
            self._all_away_since = None
            s.all_away_since = None

        # ── PV-Forecast (forecast.solar) ─────────────────────────────────────
        s.pv_fc_now            = self._ival(ENTITY_PV_FC_NOW)
        s.pv_fc_current_hour   = self._fval(ENTITY_PV_FC_HOUR)
        s.pv_fc_next_hour      = self._fval(ENTITY_PV_FC_NEXT_HOUR)
        s.pv_fc_today_remaining = self._fval(ENTITY_PV_FC_REMAINING)
        s.pv_fc_tomorrow       = self._fval(ENTITY_PV_FC_TOMORROW)
        s.pv_peak_today        = self._dtval(ENTITY_PV_PEAK_TODAY)
        s.pv_peak_tomorrow     = self._dtval(ENTITY_PV_PEAK_TOMORROW)

        # ── Tibber-Forecast holen + Fenster berechnen ─────────────────────────
        # Im Aufwärm-Tick (HA noch nicht `running`) gibt es `tibber.get_prices`
        # meist noch nicht — der Aufruf lieferte nur eine Warnung ins Log. Der
        # Tick handelt ohnehin nicht (v0.20.21).
        now = dt_util.now()
        s.forecast_slots = (
            await self._fetch_price_forecast(s, now)
            if self.hass.state is CoreState.running else []
        )
        if s.preisquelle == "nordpool":
            # Tibber-Sensoren sind dann leer oder veraltet
            self._preis_aus_slots(s, now)
        if s.forecast_slots:
            if (w := cheapest_window(s.forecast_slots, 120, now, lookahead_hours=12)):
                s.cheapest_2h_start, s.cheapest_2h_end, s.cheapest_2h_avg = w
            if (w := most_expensive_window(s.forecast_slots, 120, now, lookahead_hours=12)):
                s.expensive_2h_start, s.expensive_2h_end, s.expensive_2h_avg = w
            if (w := cheapest_window(s.forecast_slots, 240, now, lookahead_hours=24)):
                s.cheapest_4h_start, s.cheapest_4h_end, s.cheapest_4h_avg = w
            if (w := most_expensive_window(s.forecast_slots, 240, now, lookahead_hours=24)):
                s.expensive_4h_start, s.expensive_4h_end, s.expensive_4h_avg = w
            if s.cheapest_2h_start and s.expensive_2h_start:
                _LOGGER.info(
                    "Tibber-Forecast — günstigste 2h: %s–%s (%.3f€) | teuerste 2h: %s–%s (%.3f€) | günstigste 4h: %s–%s (%.3f€)",
                    s.cheapest_2h_start.strftime("%H:%M"),
                    s.cheapest_2h_end.strftime("%H:%M"), s.cheapest_2h_avg,
                    s.expensive_2h_start.strftime("%H:%M"),
                    s.expensive_2h_end.strftime("%H:%M"), s.expensive_2h_avg,
                    s.cheapest_4h_start.strftime("%H:%M") if s.cheapest_4h_start else "?",
                    s.cheapest_4h_end.strftime("%H:%M") if s.cheapest_4h_end else "?",
                    s.cheapest_4h_avg if s.cheapest_4h_avg else 0.0,
                )

        _LOGGER.info(
            "PV-Forecast — jetzt %dW | diese Std %.1fkWh | nächste Std %.1fkWh | Rest heute %.1fkWh | morgen %.1fkWh | Peak heute: %s",
            s.pv_fc_now, s.pv_fc_current_hour, s.pv_fc_next_hour,
            s.pv_fc_today_remaining, s.pv_fc_tomorrow,
            s.pv_peak_today.strftime("%H:%M") if s.pv_peak_today else "?",
        )

        actions: list[str] = []
        prefix = "[DRY-RUN] " if self._dry_run else ""

        _LOGGER.info(
            "%sZyklus — PV:%dW Bat:%d%% Überschuss:%dW | "
            "Tibber:%.3f€ Rank:%.2f (%s) | "
            "T300:%.1f°C Soll:%.1f°C | Auto:%.0f%% %s evcc:%s",
            prefix,
            s.pv_power, s.battery_soc, s.pv_surplus,
            s.price, s.price_ranking, s.price_level,
            s.t300_tank_temp, s.t300_solltemperatur,
            s.car_soc, "an" if s.car_connected else "weg", s.evcc_mode,
        )

        if self.hass.state is not CoreState.running:
            # Warmup: der erste Tick kommt aus async_config_entry_first_refresh
            # und lief am 15.08.2026 sieben Sekunden zu früh — weder
            # calendar.get_events noch tibber.get_prices waren da ("Action not
            # found"), UC2 meldete `fehler`. Gelesen wird trotzdem, damit die
            # Sensoren Werte zeigen; gehandelt nicht. Eine Entscheidung aus
            # halb geladenem Zustand ist schlechter als gar keine: ohne Tibber
            # fällt die Schwelle weg und UC6 kippte auf `pv`, ohne Kalender
            # sähe UC2 keine Fahrt. Sobald HA läuft, stößt __init__ sofort
            # einen echten Tick an (async_at_started) — kein Warten auf die
            # nächsten 5 Minuten.
            _LOGGER.info("HA startet noch (%s) — Tick nur lesend", self.hass.state)
            return self._nur_lesend(s, "HA startet noch")

        # v0.20.20: `running` heißt nur „Start-Ablauf durch", nicht „jede
        # Integration liefert". Erst handeln, wenn die Kern-Sensoren Werte und
        # die Dienste da sind — längstens START-Wartezeit (siehe start.py).
        frei, start_grund = self._start_pruefen(now)
        if not frei:
            return self._nur_lesend(s, f"Start: {start_grund}")

        if not self._entities_checked:
            # nach der Start-Freigabe, damit die Warnung etwas bedeutet
            self._warn_missing_entities()

        # Vor dem Schlafmodus: der Plan ist reine Eingabe für EMHASS, er
        # schaltet nichts und muss auch nachts stimmen.
        await self._update_sauna_plan(s, now)

        if s.sleep_mode:
            _LOGGER.info(
                "Schlafmodus — stille Planung (%s) + UC12 nur ausschalten",
                ", ".join(SLEEP_EXEMPT_UCS),
            )
            s.t300_target = s.t300_solltemperatur
            s.t300_reason = "Schlafmodus"
            for uc_id, _slug, _display, _default in UC_DEFINITIONS:
                if uc_id in SLEEP_EXEMPT_UCS:
                    continue
                s.uc_status[uc_id] = "schlafmodus"
                s.uc_reason[uc_id] = "Schlafmodus aktiv"
            # UC2 und UC6 rechnen weiter: nachts liegen die günstigen Stunden,
            # und beide sind lautlos — UC2 setzt einen evcc-Plan, UC6 einen
            # select-Wert. Keine Hausaktorik, kein Push. Der Plugin-Reminder
            # bleibt draußen, der würde wecken.
            sleep_actions: list[str] = []
            # v0.20.9: UC12 darf nachts ausschalten. Einfrieren war keine
            # Ruhe, sondern eine Entscheidung ohne Ablauf: eine um 22:49 offene
            # Kühl-Freigabe stand am 19.09.2026 bis 09:16 durch. Zuschalten
            # bleibt gesperrt (`sleep_only_off`) — das treibt die Lüfterstufe
            # auf max und weckt. Schließen ist leise.
            await self._handle_uc12_cooling(
                s, now, sleep_actions, sleep_only_off=True,
            )
            # v0.20.30: UC11 darf nachts ausschalten, was Wattson selbst
            # eingeschaltet hat — Abschalten ist leise (Christian, 31.10.).
            await self._handle_uc11_klima(
                s, now, sleep_actions, sleep_only_off=True,
            )
            await self._run_trip_planning(s, now, sleep_actions)
            await self._run_charge_mode(s, now, sleep_actions)
            s.last_actions = ["Schlafmodus aktiv", *sleep_actions]
            self._prev = s
            return s

        # ── UC4a: T300 Solltemperatur vorausschauend ─────────────────────────
        # Notfall vor Forecast — Tank zu kalt → immer heizen
        if s.t300_tank_temp < T300_TEMP_MIN:
            new_temp = T300_TEMP_NORMAL
            reason = f"Notfall (Tank {s.t300_tank_temp:.1f}°C<{T300_TEMP_MIN}°C)"
        elif t300_speicherfenster(
            plan_signal=s.heizstab_plan_signal,
            tank_c=s.t300_tank_temp,
            storage_target_c=T300_TEMP_SPEICHER,
            expensive=s.price_level in UC12_EXPENSIVE_LEVELS,
        ):
            # v0.20.11: EMHASS will jetzt speichern — dann muss der Sollwert mit
            # hoch, sonst hat der T300 keinen Bedarf und die Heizstab-Freigabe
            # von UC4b läuft ins Leere (gemessen 19.09.2026: Sollwert 52 °C bei
            # 54,8 °C Tank, acht Freigaben, 0 kWh Heizarbeit).
            new_temp = T300_TEMP_SPEICHER
            reason = (f"EMHASS-Speicherfenster → Vorrat {T300_TEMP_SPEICHER:.0f}°C "
                      f"(Tank {s.t300_tank_temp:.1f}°C, Preis {s.price_level})")
        elif s.cheapest_2h_start and is_in_window(now, s.cheapest_2h_start, s.cheapest_2h_end):
            new_temp = T300_TEMP_CHEAP
            reason = (f"günstigste 2h "
                      f"{s.cheapest_2h_start.strftime('%H:%M')}–{s.cheapest_2h_end.strftime('%H:%M')} "
                      f"@ {s.cheapest_2h_avg * 100:.1f}ct")
        elif s.expensive_2h_start and is_in_window(now, s.expensive_2h_start, s.expensive_2h_end):
            new_temp = T300_TEMP_TEUER
            reason = (f"teuerste 2h "
                      f"{s.expensive_2h_start.strftime('%H:%M')}–{s.expensive_2h_end.strftime('%H:%M')} "
                      f"@ {s.expensive_2h_avg * 100:.1f}ct")
        elif not s.forecast_slots:
            # Forecast nicht verfügbar — Fallback reaktiv
            if s.price_ranking <= 0.33:
                new_temp = T300_TEMP_CHEAP
                reason = f"günstig reaktiv (Rank {s.price_ranking:.2f}, kein Forecast)"
            elif s.price_ranking >= 0.67:
                new_temp = T300_TEMP_TEUER
                reason = f"teuer reaktiv (Rank {s.price_ranking:.2f}, kein Forecast)"
            else:
                new_temp = T300_TEMP_NORMAL
                reason = f"normal reaktiv (Rank {s.price_ranking:.2f}, kein Forecast)"
        else:
            new_temp = T300_TEMP_NORMAL
            reason = f"normal (Rank {s.price_ranking:.2f})"

        # Verbrühungsschutz (v0.20.11): ohne Mischer ist die Tanktemperatur die
        # Armaturentemperatur. Der Deckel steht am Ende der Kette, damit ihn
        # kein neuer Zweig versehentlich umgeht.
        if new_temp > T300_TARGET_MAX_C:
            reason = (f"{reason} — gedeckelt auf {T300_TARGET_MAX_C:.0f}°C "
                      f"(Runaway-Schutz, kein Mischer im Haus)")
            new_temp = T300_TARGET_MAX_C

        s.t300_target = new_temp
        s.t300_reason = reason
        if abs(new_temp - s.t300_solltemperatur) >= 1.0:
            _LOGGER.info("T300: %.1f°C → %.1f°C (%s)", s.t300_solltemperatur, new_temp, reason)
            acted, act_desc = await self._try_act(
                "uc4a", ENTITY_T300_SOLL, new_temp,
                # v0.20.11: `number`, nicht `input_number` — die T300-Entity ist
                # eine Modbus-`number`. Mit der falschen Domain lief der Call ins
                # Leere und UC4a meldete trotzdem Erfolg.
                "number", "set_value",
                {"entity_id": ENTITY_T300_SOLL, "value": new_temp},
            )
            if acted:
                actions.append(act_desc)
                s.uc_status["uc4a"] = "aktiv"
                s.uc_reason["uc4a"] = reason
            else:
                _LOGGER.info("UC4a übersprungen: %s", act_desc)
                s.uc_status["uc4a"] = act_desc
                s.uc_reason["uc4a"] = f"{reason} (geblockt: {act_desc})"
        else:
            _LOGGER.info("T300: %.1f°C OK (%s)", s.t300_solltemperatur, reason)
            # Aktiv aber nichts zu tun — Status reflektiert das
            s.uc_status.setdefault("uc4a", self._uc_idle_status("uc4a"))
            s.uc_reason["uc4a"] = reason

        # ── UC4b: E-Heizstab (Failsafe → Urlaub/Legionellen → EMHASS-Plan) ──
        await self._handle_uc4b_heizstab(s, now, actions)

        # ── UC12: Proxon Kühlung (läuft vor UC10 weil UC10 das Ergebnis braucht) ──
        await self._handle_uc12_cooling(s, now, actions)

        # ── UC11: Klimaanlagen OG (Office + Schlafzimmer) ──
        await self._handle_uc11_klima(s, now, actions)

        # ── UC14: Netzladen bei großem Spread (läuft VOR UC10, setzt s.uc14_active) ──
        await self._handle_uc14_grid_charge(s, now, actions)

        # ── UC10: E3DC Discharge-Sperre in günstigen Stunden ──
        await self._handle_uc10_discharge_lock(s, now, actions)

        # ── UC2: Kalender-basiertes Vorladen (vor UC6/7 weil setzt Plan-Mode-Hinweis) ──
        await self._run_trip_planning(s, now, actions)

        # ── Anstecken-Erinnerung (v0.19) — braucht keinen Termin ──────────
        await self._handle_plugin_reminder(s, now, actions)

        # ── UC6/UC7: evcc Modus (siehe _run_charge_mode) ──────────────────
        await self._run_charge_mode(s, now, actions)

        # ── UC1: Niedrig-SOC Warnung ──────────────────────────────────────────
        # Einmal je Tiefstand, nur ohne Kabel; der Merker überlebt HA-Neustarts.
        gewarnt = bool(self._override.get_misc(MISC_UC1_GEWARNT))
        uc1 = low_soc_warning_due(
            car_soc=s.car_soc, car_plugged=s.car_connected,
            threshold=SOC_WARNUNG, notified=gewarnt,
        )
        if uc1.send:
            msg = f"ORA 03 Akku niedrig: {s.car_soc:.0f}% ({s.car_range} km)"
            _LOGGER.warning("UC1: %s", msg)
            actions.append(await self._act(
                "notify", NOTIFY_SERVICE.split(".")[1],
                message=msg, title="⚡ Wattson: Niedriger Ladestand",
            ))
        if uc1.notified != gewarnt:
            await self._override.async_set_misc(MISC_UC1_GEWARNT, uc1.notified)
        s.low_soc_notified = uc1.notified

        s.last_actions = actions if actions else ["Keine Änderungen"]
        self._prev = s
        return s

    def _charge_threshold(
        self, s: WattsonData, now: datetime, limit_soc: int
    ) -> float | None:
        """Bedarfsschwelle in ct — ab wann ist Laden günstig genug?

        Bedarf ist der Weg bis zum Ladelimit; Fenster ist die nächste Abfahrt,
        sonst CHARGE_THRESHOLD_HORIZON_H. Ohne Fahrzeugkapazität oder ohne
        Preisforecast gibt es keine Schwelle — dann bleibt der Fahrplan.

        Eine bereits verstrichene Abfahrt darf das Fenster NICHT begrenzen:
        `s.trip_departure` bleibt nach dem Termin stehen, das Fenster wäre leer
        und die Schwelle dauerhaft None — UC6 fiele stumm auf `pv` zurück.
        Aufgefallen beim Lauf gegen Livedaten am 27.07.2026 um 19:57, Abfahrt
        war 17:18.
        """
        cfg = self._trip_cfg
        if cfg is None or not s.forecast_slots:
            return None
        missing_pct = max(0.0, limit_soc - s.car_soc)
        if missing_pct <= 0:
            return None
        needed_kwh = missing_pct / 100.0 * cfg.vehicle_capacity
        horizon = now + timedelta(hours=CHARGE_THRESHOLD_HORIZON_H)
        until = (
            s.trip_departure
            if s.trip_departure is not None and s.trip_departure > now
            else horizon
        )
        return charge_threshold_ct(
            s.forecast_slots,
            needed_kwh=needed_kwh,
            power_kw=WALLBOX_POWER_KW,
            now=now,
            until=until,
        )

    async def _forget_evcc_mode_after_unplug(self) -> None:
        """Eigene evcc-Modus-Records vergessen, sobald das Auto abgesteckt ist.

        evcc setzt beim Abstecken Lademodus und `alwaysCharge` auf den
        Standard aus `evcc.yaml` zurück. Bis v0.20.38 blieb Wattsons Record
        (z. B. `now` von der letzten Nachtladung) stehen; beim nächsten Write
        nach dem Wiederanstecken galt der zurückgesetzte Modus als
        Hand-Eingriff und sperrte UC6 bis Mitternacht. Am 27.12.2026 blieb das
        Auto so mit 16 % über Nacht ungeladen.

        Verworfen wird nur, was vor dem Abstecken geschrieben wurde
        (`last_changed` des Connected-Sensors). Writes danach und echte
        Hand-Eingriffe (State-Context mit user_id) bleiben erkennbar.
        """
        st = self.hass.states.get(ENTITY_EVCC_CONNECTED)
        if st is None or st.state != "off":
            return
        entities = [ENTITY_EVCC_MODE]
        ac_entity = self._evcc_always_charge_entity()
        if ac_entity:
            entities.append(ac_entity)
        dropped = await self._override.async_drop_actions_before(
            entities, st.last_changed,
        )
        if dropped:
            _LOGGER.info(
                "UC6: Auto abgesteckt, evcc-Modus zurückgesetzt — Records "
                "verworfen: %s", ", ".join(dropped),
            )

    async def _write_evcc_mode(self, target_mode: str) -> tuple[bool, str]:
        """Wattson-Modus nach evcc schreiben — ein oder zwei Selectors.

        Im neuen Schema (`off|smart|now` + `alwaysCharge`) hängt eine
        Entscheidung an zwei Entities. Beide gehen durch denselben
        `_try_act`-Aufruf, damit Override-Erkennung und Cooldown den Modus als
        Ganzes sehen.
        """
        new_scheme = self._evcc_new_scheme()
        ac_id = self._evcc_always_charge_entity() if new_scheme else None
        ac_state = self._state(ac_id) if ac_id else None
        writes = plan_writes(
            target_mode, new_scheme=new_scheme,
            always_charge_available=not is_unknown(ac_state),
        )

        ac_entity = None
        if any(role == ROLE_ALWAYS_CHARGE for role, _ in writes):
            ac_entity = self._evcc_always_charge_entity()
            if ac_entity is None:
                # Ohne den Schalter wäre `smart` allein zweideutig: es hieße
                # `pv`, auch wenn `minpv` gemeint war. Lieber gar nicht
                # schreiben als still den falschen Modus fahren.
                _LOGGER.error(
                    "evcc: Ziel %s braucht den alwaysCharge-Selector, der aber "
                    "nicht gefunden wurde — UC6 übersprungen", target_mode,
                )
                return False, "alwaysCharge-Selector nicht gefunden"

        calls = [
            (
                ENTITY_EVCC_MODE if role == ROLE_MODE else ac_entity,
                option,
                "select",
                "select_option",
                {
                    "entity_id": ENTITY_EVCC_MODE if role == ROLE_MODE else ac_entity,
                    "option": option,
                },
            )
            for role, option in writes
        ]
        head, *rest = calls
        return await self._try_act("uc6", *head, extra_writes=rest or None)

    async def _run_charge_mode(
        self, s: WattsonData, now: datetime, actions: list[str]
    ) -> None:
        """UC6/UC7: evcc-Lademodus setzen.

        Eigene Methode, weil der Schlafzweig sie ebenfalls braucht: der
        Modus ist lautlos (ein select-Write, kein Push, keine Hausaktorik),
        und nachts liegen die günstigen Stunden. Vor v0.19.1 lief UC6 im
        Schlafmodus nicht und die Preisregel war bis zum manuellen
        "Guten Morgen" wirkungslos.
        """
        # ── UC6/UC7: evcc Modus — v0.17.1: 3-Level + plan-aware ──────────
        # 3-phasig + 5.2 kWp PV → pv lädt selten autonom; minpv ist Workhorse.
        # now nur bei echtem Notfall (SOC<50 + Trip urgent). Downshift
        # (Richtung weniger laden) braucht Confirmation gegen Replan-Jitter.
        if s.car_connected:
            # v0.19: eine Regel statt fünf Zweigen. Vorher optimierten drei
            # Instanzen dasselbe Gerät (evcc mit Tarif, EMHASS-Wallbox-Plan,
            # UC6-Heuristik) und arbeiteten gegeneinander — daher auch die
            # Oszillation, gegen die Downshift-Zähler und Hysterese gebaut
            # wurden. Jetzt: UC2 setzt den Plan, evcc führt ihn in `pv` aus,
            # UC6 greift nur noch für Preis-Freigabe und den Notfall.
            #
            # v0.20: Freigabe über eine gerechnete Schwelle statt Tibber-Level.
            # Level hängen am gleitenden Mittel, nicht am eigenen Bedarf — und
            # eine feste Cent-Grenze altert (20 ct sind im Sommer günstig und
            # im Winter unerreichbar).
            festpreis = s.tarif == "festpreis"
            # Festpreis: festes Ziel statt evcc-Limit. evcc setzt das Limit
            # beim Abstecken auf 100 % zurück; das Ziel soll davon nicht abhängen.
            limit_soc = charge_target_soc(
                festpreis=festpreis,
                evcc_limit=self._ival(ENTITY_EVCC_LIMIT_SOC),
                default=SOC_TARGET,
                festpreis_ziel=FESTPREIS_ZIEL_SOC,
            )
            threshold_ct = self._charge_threshold(s, now, limit_soc)
            s.charge_threshold_ct = threshold_ct
            decision = decide_charge_mode(
                car_connected=True,
                plan_active=s.trip_plan_set,
                plan_at_risk=self._trip_needs_forced_charging(s, now),
                price_ct=(s.price * 100.0) if s.price else None,
                threshold_ct=threshold_ct,
                eeg_ct=EEG_VERGUETUNG_CT,
                pv_surplus_w=s.pv_surplus,
                car_soc=s.car_soc,
                limit_soc=limit_soc,
                pv_surplus_min_w=UC6_SUN_SURPLUS_MIN_W,
                current_mode=s.evcc_mode,
                threshold_band_ct=CHARGE_THRESHOLD_HYSTERESE_CT,
                reserve_soc=BASELINE_FLOOR_SOC if festpreis else 0,
            )
            raw_target = decision.mode
            raw_reason = decision.reason

            # Downshift-Confirmation: minpv→pv, now→minpv, now→pv brauchen
            # UC6_DOWNSHIFT_CONFIRMATION_CYCLES Cycles in Folge, damit kurze
            # EMHASS-Replan-Dips (0W mid-Slot) keinen Mode-Wechsel auslösen.
            mode_rank = {"now": 3, "minpv": 2, "pv": 1, "off": 0}
            current_rank = mode_rank.get(s.evcc_mode, 1)
            target_rank = mode_rank.get(raw_target, 1)
            if target_rank < current_rank:
                # Downshift → counter hochzählen, erst bei N Cycles freigeben
                self._uc6_downshift_count += 1
                if self._uc6_downshift_count < UC6_DOWNSHIFT_CONFIRMATION_CYCLES:
                    target_mode = s.evcc_mode
                    reason = (
                        f"{raw_reason} — Downshift bestätigen "
                        f"({self._uc6_downshift_count}/"
                        f"{UC6_DOWNSHIFT_CONFIRMATION_CYCLES})"
                    )
                else:
                    target_mode = raw_target
                    reason = (
                        f"{raw_reason} — Downshift nach "
                        f"{self._uc6_downshift_count} Cycles bestätigt"
                    )
                    self._uc6_downshift_count = 0
            else:
                # Upshift oder same → Counter resetten, sofort übernehmen
                self._uc6_downshift_count = 0
                target_mode = raw_target
                reason = raw_reason

            s.evcc_target = target_mode
            s.evcc_reason = reason
            if target_mode != s.evcc_mode:
                # Hysterese: nach Wattson-eigenem Mode-Set mindestens
                # UC6_MODE_HOLD_MINUTES halten, verhindert 5-min-Oszillation
                hold_block = self._uc6_hysteresis_block(target_mode, now)
                if hold_block is not None:
                    _LOGGER.info("evcc: %s → %s gehalten — %s",
                                 s.evcc_mode, target_mode, hold_block)
                    s.uc_status["uc6"] = "aktiv"
                    s.evcc_reason = f"{reason} (Hysterese: {hold_block})"
                else:
                    _LOGGER.info("evcc: %s → %s (%s)", s.evcc_mode, target_mode, reason)
                    acted, act_desc = await self._write_evcc_mode(target_mode)
                    if acted:
                        actions.append(act_desc)
                        s.uc_status["uc6"] = "aktiv"
                        self._uc6_last_mode_change_utc = dt_util.utcnow()
                        self._uc6_last_set_target = target_mode
                    else:
                        _LOGGER.info("UC6 übersprungen: %s", act_desc)
                        s.uc_status["uc6"] = act_desc
                        s.evcc_reason = f"{reason} (geblockt: {act_desc})"
            else:
                _LOGGER.info("evcc: %s OK (%s)", s.evcc_mode, reason)
                s.uc_status.setdefault("uc6", self._uc_idle_status("uc6"))
        else:
            s.evcc_reason = "Auto nicht angeschlossen"
            s.uc_status.setdefault("uc6", self._uc_idle_status("uc6"))
        s.uc_reason["uc6"] = s.evcc_reason

    async def _update_sauna_plan(self, s: WattsonData, now: datetime) -> None:
        """Sauna-Fenster für EMHASS (sauna.py): Kalender, sonst selbst erkannt."""
        profil = SaunaProfil(
            aufheiz_kw=SAUNA_AUFHEIZ_KW,
            halten_kw=SAUNA_HALTEN_KW,
            aufheiz_dauer_min=SAUNA_AUFHEIZ_DAUER_MIN,
            aufheiz_vorlauf_min=SAUNA_AUFHEIZ_VORLAUF_MIN,
            nutz_min=SAUNA_NUTZ_MIN,
            nachlauf_min=SAUNA_NACHLAUF_MIN,
            verfall_min=SAUNA_VERFALL_MIN,
            stichwort=SAUNA_STICHWORT,
        )
        st = self.hass.states.get(ENTITY_SAUNA_STATUS)
        status = st.state if st is not None else None
        beginn = betriebsbeginn(
            status, dt_util.as_local(st.last_changed) if st is not None else None, profil,
        )
        # v0.20.28: stündlich fragen, 15–20 Uhr alle 20 min. Ein
        # Statuswechsel der Sauna wirkt trotzdem sofort, der kommt über
        # `status`, nicht über den Kalender.
        intervall = abruf_intervall_min(
            now,
            normal_min=SAUNA_KALENDER_INTERVALL_MIN,
            abend_min=SAUNA_KALENDER_INTERVALL_ABEND_MIN,
            abend_h=SAUNA_KALENDER_ABEND_H,
        )
        if abruf_faellig(self._sauna_kalender_versuch, now, intervall):
            self._sauna_kalender_versuch = now
            events = await self._fetch_calendar_events(
                SAUNA_CALENDARS, SAUNA_LOOKAHEAD_H,
            )
            if events is not None:
                self._sauna_termine = sauna_termine(
                    events, SAUNA_STICHWORT, now.tzinfo,
                )
                self._sauna_kalender_ok = True
            else:
                self._sauna_kalender_ok = False
        plan = sauna_plan(
            termine=self._sauna_termine, now=now, status=status, beginn=beginn, p=profil,
        )
        grund = plan.grund if plan is not None else "kein Termin, Sauna aus"
        if not self._sauna_kalender_ok:
            grund += " (Kalender nicht abrufbar, letzte Termine)"
        if (plan is None) != (self._sauna_plan is None) or (
            plan is not None and self._sauna_plan is not None
            and (plan.start, plan.ende) != (self._sauna_plan.start, self._sauna_plan.ende)
        ):
            _LOGGER.info("Sauna-Plan: %s", grund if plan is None else
                         f"{plan.start:%H:%M}–{plan.ende:%H:%M} ({plan.quelle}, {grund})")
        self._sauna_plan = plan
        s.sauna_plan, s.sauna_grund = plan, grund

    async def _fetch_calendar_events(
        self, entity_ids: list[str], hours: int
    ) -> list[dict] | None:
        """Events der konfigurierten Kalender, s. `kalender.termine_holen`."""

        async def abruf(ids: list[str], h: int) -> dict | None:
            return await self.hass.services.async_call(
                "calendar", "get_events",
                {"entity_id": ids, "duration": {"hours": h}},
                blocking=True, return_response=True,
            )

        return await termine_holen(abruf, entity_ids, hours)

    async def _handle_uc4b_heizstab(
        self, s: WattsonData, now: datetime, actions: list[str]
    ) -> None:
        """UC4b: E-Heizstab (vorausschauend, EMHASS-Plan-basiert).

        v0.16.0: liest deferrables_schedule (Forward-Plan) statt p_def0.state.
        Confirmation-Cycles gegen EMHASS-Replan-Jitter. Heuristik bleibt Fallback.
        Tank-Safety gilt IMMER.
        v0.18.8: Dauerlauf-Failsafe (hart, am Override-System vorbei),
        Urlaub-Gate + Legionellen-Aufheizung im Urlaub.
        """
        # Failsafe: Heizstab darf NIE unbegrenzt durchlaufen — egal ob
        # Override-Cooldown, verpuffter Off-Write oder manuell vergessen.
        # (Vorgeschichte: 32h-Dauerlauf 3.–5.7. + 26h 5.–6.7.2026 via
        # Phantom-Override; Christian: „darf nicht einfach anbleiben".)
        if s.t300_heizstab_on:
            st = self.hass.states.get(ENTITY_T300_HEIZSTAB)
            on_hours = (
                (dt_util.utcnow() - st.last_changed).total_seconds() / 3600
                if st is not None else 0.0
            )
            # v0.18.9: Legionellen-Lauf braucht ~4.7h (1.7 K/h real) → eigener
            # 6h-Deckel; der harte 4h-Failsafe gilt für alles andere.
            max_h = (
                LEGIONELLA_MAX_RUNTIME_H if self._legionella_active
                else HEIZSTAB_MAX_CONTINUOUS_H
            )
            if on_hours >= max_h:
                await self._heizstab_failsafe_off(s, now, actions, on_hours, max_h)
                return

        tank_safe = s.t300_tank_temp < T300_TANK_MAX

        # Legionellen-Aufheizung (nur Urlaub, v0.18.8): T300 kann das nicht
        # selbst; im Normalbetrieb sorgen Zapfung + PV-Fenster für Durchsatz,
        # im Urlaub steht das Wasser. Fällig alle LEGIONELLA_INTERVAL_DAYS,
        # Start im günstigen Fenster (PV-Überschuss oder cheapest_4h), Ende
        # bei Zieltemperatur — spätestens kappt der Failsafe.
        # v0.20.11: markiert die abwägenden Zweige (Plan/Heuristik). Nur sie
        # unterliegen der Mindest-Verweildauer.
        uc4b_soft = False
        legionella_run = False
        if s.urlaub_mode:
            last_raw = self._override.get_misc("legionella_last_done")
            try:
                last_done = datetime.fromisoformat(last_raw) if last_raw else None
            except (TypeError, ValueError):
                last_done = None
            # v0.18.11: Lauf-Fortsetzung nach HA-Restart — ein gemerkter
            # prev-Boost-Temp-Wert heißt: Lauf war aktiv (Reg 2003 steht
            # noch auf LEGIONELLA_BOOST_TEMP_C und muss restauriert werden)
            if (
                not self._legionella_active
                and self._override.get_misc("legionella_prev_boost_temp") is not None
            ):
                self._legionella_active = True
            if self._legionella_active:
                if s.t300_tank_temp >= LEGIONELLA_TARGET_C:
                    self._legionella_active = False
                    await self._legionella_restore_boost_temp()
                    if not self._dry_run:
                        await self._override.async_set_misc(
                            "legionella_last_done", now.isoformat()
                        )
                    actions.append(
                        f"Legionellen-Aufheizung fertig ({s.t300_tank_temp:.1f}°C)"
                    )
                    await self._send_simple_notify(
                        "Legionellen-Aufheizung fertig",
                        f"Tank {s.t300_tank_temp:.1f}°C erreicht — Heizstab geht "
                        f"aus. ⚠️ Ohne Mischer kommt das so aus der Armatur: "
                        f"bei {s.t300_tank_temp:.0f}°C verbrüht man sich in "
                        f"Sekunden. Erst abkühlen lassen oder kalt vormischen. "
                        f"Nächster Lauf in {LEGIONELLA_INTERVAL_DAYS} Tagen "
                        f"(solange Urlaubsmodus an).",
                        tag="wattson_legionella",
                    )
                else:
                    legionella_run = True
            elif self._legionella_window_open(s, now, last_done):
                # v0.18.9: NUR Startversuch — _legionella_active wird erst nach
                # erfolgreichem Einschalten gesetzt (unten). Vorher: Fenster wird
                # jeden Tick neu bewertet. Bugfix 2026-07-07: der Lauf wurde beim
                # Entscheid gearmt, vom Override-Cooldown geblockt und feuerte um
                # 00:02 aufgestaut ins ~29ct-Fenster (statt PV/17.9ct mittags).
                # v0.18.10: Fälligkeit + 3-Stufen-Eskalation komplett in
                # _legionella_window_open (early-PV / level-gated / hard).
                legionella_run = True
                _LOGGER.info(
                    "UC4b: Legionellen-Startfenster offen (letzter Lauf: %s)",
                    last_done.isoformat() if last_done else "nie",
                )

        legionella_starting = legionella_run and not self._legionella_active
        if legionella_starting and s.t300_heizstab_on:
            # Stab läuft bereits (z.B. PV-Heizen) — Lauf übernimmt ihn direkt
            self._legionella_active = True
            legionella_starting = False
            await self._legionella_begin_boost()

        if legionella_run:
            should_on = s.t300_tank_temp < LEGIONELLA_TARGET_C
            should_off = not should_on
            uc4b_source = (
                f"Legionellen-Aufheizung → {LEGIONELLA_TARGET_C:.0f}°C "
                f"(Tank {s.t300_tank_temp:.1f}°C, Urlaub)"
            )
        elif s.urlaub_mode:
            # Urlaub: kein EMHASS-/PV-Heizen ins leere Haus
            should_on = False
            should_off = s.t300_heizstab_on
            uc4b_source = "Urlaubsmodus — Heizstab aus"
        elif s.emhass_available and s.heizstab_schedule:
            current_slot = deferrable_slot_at(s.heizstab_schedule, now)
            # v0.20.11: „kein Slot" ≠ „Plan sagt aus" — s. `heizstab_plan_signal`.
            # Bestimmt wird das Signal im Lesepfad, damit UC4a dieselbe Auskunft
            # bekommt.
            signal = s.heizstab_plan_signal
            plan_says_on = signal == "on"
            uc4b_soft = True
            if signal == "unbekannt":
                # Zustand halten, kein Off-Signal zählen
                self._uc4b_off_signal_count = 0
                should_on = s.t300_heizstab_on
                uc4b_source = "EMHASS-Plan deckt jetzt nicht ab — Zustand gehalten"
            elif plan_says_on and tank_safe and not s.t300_demand:
                # Freigabe wäre zahnlos: der T300 heizt nicht über seinen
                # Sollwert hinaus, egal was die Freigabe sagt.
                self._uc4b_off_signal_count = 0
                should_on = False
                ziel_txt = (
                    f"{s.t300_e_heiz_ziel:.1f}°C"
                    if s.t300_e_heiz_ziel is not None else "?"
                )
                uc4b_source = (
                    f"Plan will heizen, aber der Stab spränge nicht an "
                    f"(Tank {s.t300_tank_temp:.1f}°C, E-Heiz-Ziel {ziel_txt} "
                    f"− {UC4B_ELEMENT_HYSTERESE_C:.0f}K)"
                )
            elif plan_says_on and tank_safe:
                # Im On-Block — Counter reset, Block-Ende für Logging
                self._uc4b_off_signal_count = 0
                should_on = True
                block = next_deferrable_on_block(
                    s.heizstab_schedule, now, EMHASS_DEFERRABLE_ON_MIN_W,
                )
                block_end_str = block[1].strftime("%H:%M") if block else "?"
                uc4b_source = heizstab_block_text(
                    block_end=block_end_str,
                    slot_power_w=current_slot.power if current_slot else None,
                    published_now_w=s.emhass_p_deferrable0_plan,
                )
            elif not tank_safe:
                self._uc4b_off_signal_count = 0
                uc4b_soft = False
                should_on = False
                uc4b_source = (
                    f"Tank-Limit ({s.t300_tank_temp:.1f}°C ≥ {T300_TANK_MAX}°C)"
                )
            else:
                # Plan sagt off — Confirmation-Cycles bevor wirklich ausschalten
                self._uc4b_off_signal_count += 1
                if (self._uc4b_off_signal_count < UC4B_CONFIRMATION_CYCLES
                        and s.t300_heizstab_on):
                    should_on = True
                    uc4b_source = (
                        f"EMHASS off-Signal "
                        f"{self._uc4b_off_signal_count}/{UC4B_CONFIRMATION_CYCLES} "
                        f"— halte ON gegen Jitter"
                    )
                else:
                    should_on = False
                    next_block = next_deferrable_on_block(
                        s.heizstab_schedule, now, EMHASS_DEFERRABLE_ON_MIN_W,
                    )
                    next_str = (
                        f", nächster Block ab {next_block[0].strftime('%H:%M')}"
                        if next_block else ""
                    )
                    uc4b_source = f"EMHASS Plan: jetzt kein Block{next_str}"
            should_off = not should_on
        else:
            # Heuristik-Fallback (EMHASS nicht verfügbar / kein Schedule)
            self._uc4b_off_signal_count = 0
            uc4b_soft = True
            should_on = (
                s.pv_surplus >= PV_SURPLUS_ON
                and s.battery_soc >= BATTERY_FULL
                and tank_safe
                and s.t300_demand
            )
            should_off = (
                s.pv_surplus < PV_SURPLUS_OFF
                or s.battery_soc < BATTERY_NOT_FULL
                or not tank_safe
                or not s.t300_demand
            )
            bedarf_txt = "" if s.t300_demand else ", kein Bedarf"
            uc4b_source = (f"Heuristik (PV-Über {s.pv_surplus}W, "
                           f"Bat {s.battery_soc}%, Tank {s.t300_tank_temp:.1f}°C"
                           f"{bedarf_txt})")

        # Mindest-Verweildauer (v0.20.11): nur für die abwägenden Zweige. Der
        # Failsafe, das Tank-Limit, Urlaub und der Legionellen-Lauf gehen sofort
        # durch — sie schützen, sie optimieren nicht. Gemessen wird der eigene
        # letzte Write, nicht `last_changed`: das setzt jeder Modbus-Aussetzer
        # zurück (siehe UC12 v0.20.9).
        dwell = self._uc4b_dwell_minutes(now)
        if (
            uc4b_soft
            and should_on != s.t300_heizstab_on
            and dwell is not None
            and dwell < UC4B_MIN_DWELL_MIN
        ):
            uc4b_source = (
                f"{uc4b_source} — gehalten: erst {dwell:.0f} von "
                f"{UC4B_MIN_DWELL_MIN} min im Zustand"
            )
            should_on = s.t300_heizstab_on
            should_off = not should_on

        heizstab_reason = ""
        if should_on and not s.t300_heizstab_on:
            heizstab_reason = f"Heizstab EIN — {uc4b_source}"
            _LOGGER.info("E-%s", heizstab_reason)
            acted, act_desc = await self._try_act(
                "uc4b", ENTITY_T300_HEIZSTAB, "on",
                "switch", "turn_on",
                {"entity_id": ENTITY_T300_HEIZSTAB},
            )
            if acted:
                actions.append(act_desc)
                self._uc4b_last_switch_at = now
                s.uc_status["uc4b"] = "aktiv"
                if legionella_starting:
                    # Einschalten ging durch → Lauf gilt jetzt als aktiv
                    self._legionella_active = True
                    await self._legionella_begin_boost()
            else:
                _LOGGER.info("UC4b übersprungen: %s", act_desc)
                s.uc_status["uc4b"] = act_desc
                heizstab_reason = f"{heizstab_reason} (geblockt: {act_desc})"
        elif should_off and s.t300_heizstab_on:
            heizstab_reason = f"Heizstab AUS — {uc4b_source}"
            _LOGGER.info("E-%s", heizstab_reason)
            acted, act_desc = await self._try_act(
                "uc4b", ENTITY_T300_HEIZSTAB, "off",
                "switch", "turn_off",
                {"entity_id": ENTITY_T300_HEIZSTAB},
            )
            if acted:
                actions.append(act_desc)
                self._uc4b_last_switch_at = now
                s.uc_status["uc4b"] = "aktiv"
            else:
                _LOGGER.info("UC4b übersprungen: %s", act_desc)
                s.uc_status["uc4b"] = act_desc
                heizstab_reason = f"{heizstab_reason} (geblockt: {act_desc})"
        else:
            heizstab_reason = (f"Stabil ({'an' if s.t300_heizstab_on else 'aus'}) — "
                               f"{uc4b_source}")
            s.uc_status.setdefault("uc4b", self._uc_idle_status("uc4b"))
        s.uc_reason["uc4b"] = heizstab_reason

        # UC4b Safety-Reminder: Heizstab an UND Strompreis ≥ expensive → Push
        await self._uc4b_send_safety_notify(s, now, actions)

    def _legionella_window_open(
        self, s: WattsonData, now: datetime, last_done: datetime | None
    ) -> bool:
        """Startfenster + Fälligkeit für die Legionellen-Aufheizung (v0.18.10).

        3-Stufen-Eskalation über das Lauf-Alter (Dunkelflauten-Hedge; PV ist
        der inverse Flauten-Melder, Mehrtages-Preisforecast existiert nicht):

        ≥ EARLY_PV_DAYS (5):        PV-Überschuss → vorziehen. Der letzte
                                    Sonnentag VOR einer Flaute wird mitgenommen;
                                    öfter desinfizieren schadet nicht (Gerät
                                    selbst würde alle 2–3 Tage zyklen).
        ≥ INTERVAL+GRACE (7+2=9):   cheapest_4h, aber nur wenn price_level
                                    nicht expensive — in der Dunkelflaute ist
                                    selbst das Tages-Minimum „expensive"
                                    (Tibber-Level relativ zum gleitenden
                                    Schnitt → saisonfest) → er wartet.
        ≥ HARD_DAYS (12):           cheapest_4h bedingungslos — irgendwann
                                    schlägt Hygiene den Strompreis.

        Ohne last_done (nie gelaufen): kein Überfälligkeits-Anker → nur PV.
        """
        age = now - last_done if last_done else None
        # PV-Start nur bis LEGIONELLA_PV_START_BEFORE_H Uhr — der Lauf dauert
        # 6–8h und soll in Sonne/Billigfenster liegen, nicht im Abendpeak enden
        if (
            s.pv_surplus >= PV_SURPLUS_ON
            and now.hour < LEGIONELLA_PV_START_BEFORE_H
            and (age is None or age >= timedelta(days=LEGIONELLA_EARLY_PV_DAYS))
        ):
            return True
        if age is None:
            return False
        in_cheapest = bool(
            s.cheapest_4h_start
            and is_in_window(now, s.cheapest_4h_start, s.cheapest_4h_end)
        )
        if age >= timedelta(days=LEGIONELLA_HARD_DAYS):
            return in_cheapest
        if age >= timedelta(days=LEGIONELLA_INTERVAL_DAYS + LEGIONELLA_PV_GRACE_DAYS):
            return in_cheapest and s.price_level not in UC12_EXPENSIVE_LEVELS
        return False

    async def _legionella_begin_boost(self) -> None:
        """Boost-Ziel (Reg 2003) für den Lauf auf LEGIONELLA_BOOST_TEMP_C heben.

        Vorherigen Wert in `misc.legionella_prev_boost_temp` merken — der Key
        dient zugleich als Restart-Marker für die Lauf-Fortsetzung.
        """
        if self._dry_run:
            _LOGGER.info("[DRY-RUN] Boost-Ziel → %.1f°C", LEGIONELLA_BOOST_TEMP_C)
            return
        prev = self._fval_or_none(ENTITY_T300_BOOST_TEMP)
        await self._override.async_set_misc(
            "legionella_prev_boost_temp", prev if prev is not None else 59.0
        )
        await self.hass.services.async_call(
            "number", "set_value",
            {"entity_id": ENTITY_T300_BOOST_TEMP, "value": LEGIONELLA_BOOST_TEMP_C},
            blocking=False,
        )
        _LOGGER.info(
            "UC4b: Boost-Ziel %.1f → %.1f°C (Legionellen-Lauf)",
            prev if prev is not None else -1, LEGIONELLA_BOOST_TEMP_C,
        )

    async def _legionella_restore_boost_temp(self) -> None:
        """Boost-Ziel (Reg 2003) nach Lauf-Ende restaurieren + Marker löschen."""
        prev = self._override.get_misc("legionella_prev_boost_temp")
        if prev is None or self._dry_run:
            return
        try:
            value = float(prev)
        except (TypeError, ValueError):
            value = 59.0
        await self.hass.services.async_call(
            "number", "set_value",
            {"entity_id": ENTITY_T300_BOOST_TEMP, "value": value},
            blocking=False,
        )
        await self._override.async_set_misc("legionella_prev_boost_temp", None)
        _LOGGER.info("UC4b: Boost-Ziel restauriert → %.1f°C", value)

    async def _heizstab_failsafe_off(
        self, s: WattsonData, now: datetime, actions: list[str], on_hours: float,
        max_hours: float = HEIZSTAB_MAX_CONTINUOUS_H,
    ) -> None:
        """Zwangsabschaltung nach Dauerlauf — bewusst am Override-System vorbei.

        Einzige Stelle, die _try_act umgeht: Dauerlauf-Schutz schlägt hier den
        User-Override-Respekt (Christian, 2026-07-06: „selbst im Urlaub darf
        der nicht einfach anbleiben"). Schreibt einen Action-Record, damit der
        Folge-Tick das Off nicht als User-Eingriff deutet — seit v0.20.22 erst,
        wenn das Off zurückgelesen wurde, wie überall sonst auch. Scheitert das
        Abschalten, bleibt der Stab an und der nächste Tick versucht es erneut.
        """
        _LOGGER.error(
            "Heizstab-Failsafe: %.1fh kontinuierlich an (max %.0fh) — Zwangsabschaltung",
            on_hours, max_hours,
        )
        if not self._dry_run:
            fehler = await schreiben_bestaetigt(
                lambda: self._call_blocking(
                    "switch", "turn_off", {"entity_id": ENTITY_T300_HEIZSTAB},
                ),
                lambda: self._state(ENTITY_T300_HEIZSTAB),
                lambda ist: ist == "off",
            )
            if fehler is not None:
                _LOGGER.error(
                    "Heizstab-Failsafe: Abschalten nicht angekommen (%s) — "
                    "nächster Tick versucht es erneut", fehler,
                )
                # HA-MELDUNG: hier ist eine Meldung am dringendsten — der Stab
                # läuft weiter über die Dauerlauf-Grenze hinaus.
                s.uc_status["uc4b"] = "failsafe-fehler"
                s.uc_reason["uc4b"] = (
                    f"FAILSAFE: Heizstab {on_hours:.1f}h an, Abschalten "
                    f"nicht angekommen ({fehler})"
                )
                actions.append("Heizstab-Failsafe: Abschalten fehlgeschlagen")
                return
            await self._override.async_record_action(
                "uc4b", ENTITY_T300_HEIZSTAB, "off", prev_value="on",
            )
        s.t300_heizstab_on = False
        s.uc_status["uc4b"] = "failsafe"
        s.uc_reason["uc4b"] = (
            f"FAILSAFE: Heizstab {on_hours:.1f}h kontinuierlich an → Zwangsabschaltung"
        )
        actions.append(f"Heizstab-Failsafe nach {on_hours:.1f}h")
        # Laufende Legionellen-Aufheizung als erledigt werten — sonst startet
        # sie im nächsten günstigen Fenster sofort wieder. Boost-Ziel zurück!
        if self._legionella_active:
            self._legionella_active = False
            await self._legionella_restore_boost_temp()
            if not self._dry_run:
                await self._override.async_set_misc(
                    "legionella_last_done", now.isoformat()
                )
        # Push bewusst OHNE Quiet-Hours (kostenrelevant + selten); max 1/h
        # falls der Off-Write verpufft und der Failsafe erneut feuert
        if (
            self._heizstab_failsafe_notify_utc is None
            or (now - self._heizstab_failsafe_notify_utc).total_seconds() / 60
            >= HEIZSTAB_FAILSAFE_NOTIFY_COOLDOWN_MIN
        ):
            self._heizstab_failsafe_notify_utc = now
            await self._send_simple_notify(
                "Heizstab-Failsafe ausgelöst",
                f"E-Heizstab lief {on_hours:.1f}h am Stück — Wattson hat "
                f"zwangsabgeschaltet (Tank {s.t300_tank_temp:.1f}°C).",
                tag="wattson_uc4b_failsafe",
            )

    async def _send_simple_notify(self, title: str, message: str, tag: str) -> None:
        """Push ohne Buttons; Dry-Run loggt nur."""
        if self._dry_run:
            _LOGGER.info("[DRY-RUN] Notify: %s — %s", title, message)
            return
        try:
            await self.hass.services.async_call(
                "notify", NOTIFY_SERVICE.split(".", 1)[1],
                {"title": title, "message": message, "data": {"tag": tag}},
                blocking=False,
            )
        except Exception as ex:  # noqa: BLE001
            _LOGGER.warning("Notify '%s' fehlgeschlagen: %s", title, ex)

    async def _uc4b_send_safety_notify(
        self, s: WattsonData, now: datetime, actions: list[str]
    ) -> None:
        """UC4b Safety-Net: warnt wenn Heizstab läuft und Strompreis teuer ist.

        Teuer = Tibber-Stufe ≥ expensive **und** nicht im günstigsten Drittel
        des Tages (v0.20.27, s. `heizstab_reminder_faellig`). Im
        Festpreis-Zeitraum keine Warnung, Ausschalten spart dort nichts.

        Greift wenn EMHASS-Plan suboptimal entscheidet, ein User-Override den Stab
        vergessen lässt oder Proxon-intern den Stab anwirft. Wattson schaltet nicht
        selbst aus — der Button entscheidet. Respektiert Schlafmodus, Quiet-Hours
        (22-7) und 60min-Cooldown.
        """
        if not s.t300_heizstab_on:
            return
        if not heizstab_reminder_faellig(
            price_level=s.price_level, price_ranking=s.price_ranking,
            expensive_levels=UC12_EXPENSIVE_LEVELS,
            min_ranking=UC4B_REMINDER_MIN_RANKING,
            festpreis=s.tarif == "festpreis",
        ):
            return
        if s.sleep_mode or now.hour >= UC11_QUIET_START_H or now.hour < UC11_QUIET_END_H:
            actions.append(
                "UC4b Safety-Reminder unterdrückt (Schlafmodus/Quiet-Hours)"
            )
            return
        if self._uc4b_last_reminder_utc is not None:
            elapsed_min = (now - self._uc4b_last_reminder_utc).total_seconds() / 60
            if elapsed_min < UC4B_REMINDER_COOLDOWN_MIN:
                return

        price_ct = s.price * 100 if s.price else 0
        notify_data = {
            "title": "Heizstab läuft bei teurem Strom",
            "message": (
                f"Tank {s.t300_tank_temp:.1f}°C, Strompreis {s.price_level} "
                f"({price_ct:.1f} ct/kWh). Ausschalten?"
            ),
            "data": {
                "tag": "wattson_uc4b_heizstab",  # gruppiert + ersetzt vorherige
                "actions": [
                    {"action": "WATTSON_HEIZSTAB_AUS", "title": "Aus",
                     "icon": "sfsymbols:power"},
                    {"action": "WATTSON_HEIZSTAB_IGNORE", "title": "Ignorieren",
                     "icon": "sfsymbols:xmark"},
                ],
            },
        }

        if self._dry_run:
            _LOGGER.info("[DRY-RUN] UC4b safety notify: %s", notify_data["message"])
            actions.append(f"DRY-RUN: UC4b Safety-Reminder ({s.price_level})")
            return
        try:
            await self.hass.services.async_call(
                "notify", NOTIFY_SERVICE.split(".", 1)[1], notify_data, blocking=False,
            )
            self._uc4b_last_reminder_utc = now
            actions.append(f"UC4b Safety-Reminder gesendet ({s.price_level})")
            _LOGGER.info(
                "UC4b safety reminder sent: heizstab on @ %s (%.1f ct/kWh)",
                s.price_level, price_ct,
            )
        except Exception as ex:  # noqa: BLE001
            _LOGGER.warning("UC4b safety reminder failed: %s", ex)

    async def _handle_uc11_klima(
        self, s: WattsonData, now: datetime, actions: list[str],
        sleep_only_off: bool = False,
    ) -> None:
        """UC11: Klimaanlagen OG (Office + Schlafzimmer).
        Sleep-Mode = nur Ausschalten, was Wattson eingeschaltet hat (v0.20.30).
        Urlaub-Mode = alles aus.
        Sonst: Komfort-Sollwert = Proxon-Heiz-Soll + 2°C, modifiziert durch
        PV-Pre-Cool / Tibber-Peak-Bump."""
        s.uc_status["uc11"] = self._uc_idle_status("uc11")
        s.uc_reason["uc11"] = ""

        if not self._override.is_enabled("uc11"):
            s.uc_status["uc11"] = "disabled"
            s.uc_reason["uc11"] = "disabled (per Switch)"
            return
        if self._override.in_cooldown("uc11"):
            remaining = self._override.cooldown_remaining_minutes("uc11")
            s.uc_status["uc11"] = f"user-override ({remaining}min Rest)"
            s.uc_reason["uc11"] = f"user-override aktiv ({remaining}min Rest)"
            return

        # STRICT Sleep-Mode: NICHTS — auch Office nicht (Nachbarzimmer)
        # Schlafmodus: nichts einschalten, nichts verstellen, keine Notifies
        # (Frau leichter Schläfer, Office = Nachbarzimmer). Ausschalten, was
        # Wattson selbst eingeschaltet hat, ist erlaubt (v0.20.30).
        if s.sleep_mode or sleep_only_off:
            await self._uc11_handle_room(s, actions, "office", nur_aus=True)
            s.uc_status["uc11"] = "schlafmodus"
            if not s.uc_reason["uc11"]:
                s.uc_reason["uc11"] = "Schlafmodus → nur Ausschalten"
            return

        # Urlaub: beide aus
        if s.urlaub_mode:
            await self._uc11_handle_room(s, actions, "office", forced_off=True,
                                         reason_prefix="Urlaub")
            await self._uc11_handle_room(s, actions, "schlaf", forced_off=True,
                                         reason_prefix="Urlaub")
            s.uc_reason["uc11"] = "Urlaub-Modus aktiv → beide Klimas aus"
            return

        # Long-Away (>24h): wie Urlaub
        away_hours = 0.0
        if s.all_away_since:
            away_hours = (now - s.all_away_since).total_seconds() / 3600
            if away_hours > AWAY_LONG_HOURS:
                await self._uc11_handle_room(s, actions, "office", forced_off=True,
                                             reason_prefix=f"Long-Away {away_hours:.1f}h")
                await self._uc11_handle_room(s, actions, "schlaf", forced_off=True,
                                             reason_prefix=f"Long-Away {away_hours:.1f}h")
                s.uc_reason["uc11"] = (
                    f"Niemand zuhause seit {away_hours:.1f}h → beide Klimas aus"
                )
                return

        # Eco-Mode (kurze Abwesenheit) wird per Modifier in _uc11_handle_room behandelt
        await self._uc11_handle_room(s, actions, "office")
        await self._uc11_handle_room(s, actions, "schlaf")
        if not s.uc_reason["uc11"]:
            s.uc_reason["uc11"] = (
                f"OK (office {s.raum_office_temp or s.klima_office_current:.1f}°C/"
                f"{s.klima_office_hvac}, "
                f"schlaf {s.raum_schlaf_temp or s.klima_schlaf_current:.1f}°C/"
                f"{s.klima_schlaf_hvac})"
            )

    async def _uc11_handle_room(
        self, s: WattsonData, actions: list[str], room: str,
        forced_off: bool = False, reason_prefix: str = "",
        nur_aus: bool = False,
    ) -> None:
        """Hilfsfunktion: Steuere ein Klima-Raum nach UC11-Regeln.

        `nur_aus` (Schlafmodus): nur das Auto-Aus läuft, kein Einschalten.
        """
        if room == "office":
            entity = ENTITY_KLIMA_OFFICE
            proxon_soll = s.proxon_soll_office
            current_hvac = s.klima_office_hvac
            current_target = s.klima_office_target
            inside_temp = s.raum_office_temp if s.raum_office_temp is not None else s.klima_office_current
            inside_rh   = s.ht_office_rh   if s.ht_office_rh   is not None else self._fval(ENTITY_HUMIDITY_PROXY, 50.0)
            auto_action = UC11_AUTO_ACTION_OFFICE
        else:
            entity = ENTITY_KLIMA_SCHLAFZIMMER
            proxon_soll = s.proxon_soll_schlaf
            current_hvac = s.klima_schlaf_hvac
            current_target = s.klima_schlaf_target
            inside_temp = s.raum_schlaf_temp if s.raum_schlaf_temp is not None else s.klima_schlaf_current
            inside_rh   = s.ht_schlaf_rh   if s.ht_schlaf_rh   is not None else self._fval(ENTITY_HUMIDITY_PROXY, 50.0)
            auto_action = UC11_AUTO_ACTION_SCHLAF

        # Forced-off (Urlaub)
        if forced_off:
            if current_hvac != "off":
                acted, _desc = await self._try_act(
                    "uc11", entity, "off",
                    "climate", "set_hvac_mode",
                    {"entity_id": entity, "hvac_mode": "off"},
                )
                if acted:
                    actions.append(f"{room} off ({reason_prefix})")
            return

        # Window guard (office only): Fenster offen → kein Auto-Klima (Tala-Fenster)
        if room == "office" and self._state(ENTITY_WINDOW_OFFICE_LINKS) == "on":
            if auto_action and current_hvac == "cool":
                # Wattson hatte Klima an; Fenster jetzt offen → abschalten
                await self._try_act(
                    "uc11", entity, "off",
                    "climate", "set_hvac_mode",
                    {"entity_id": entity, "hvac_mode": "off"},
                )
                actions.append("UC11 office: Fenster offen → Klima aus")
            s.uc_reason["uc11"] = "Office-Fenster offen → kein Auto-Klima"
            return

        # Cool-Sollwert berechnen
        cool_target = proxon_soll + CLIMATE_COOL_OFFSET_C
        modifier_parts = []

        # Modifier: niemand zuhause (kurze Abwesenheit) → Eco-Bump
        if s.all_away:
            cool_target += CLIMATE_ECO_OFFSET_C
            modifier_parts.append("Eco (niemand da)")

        # Modifier: Hitze-Forecast + jetzt PV → Pre-Cool (überschreibt Eco wenn aktiv)
        if (s.forecast_max_temp_c is not None
                and s.forecast_max_temp_c > HOT_FORECAST_THRESHOLD_C
                and s.pv_surplus > PV_KLIMA_MIN_W):
            cool_target += CLIMATE_PRECOOL_OFFSET_C
            modifier_parts.append("Pre-Cool")

        # Modifier: in Tibber-Peak → Sollwert hoch (sparen)
        in_expensive = bool(
            s.expensive_4h_start and s.expensive_4h_end
            and is_in_window(dt_util.now(), s.expensive_4h_start, s.expensive_4h_end)
        )
        if in_expensive:
            cool_target += CLIMATE_PEAK_OFFSET_C
            modifier_parts.append("Tibber-Peak")
        modifier_str = (" + " + " + ".join(modifier_parts)) if modifier_parts else ""

        # Komfort-Check via Humidex (gefühlte Temperatur, pro-Raum RH ab v0.18)
        inside_hx = humidex(inside_temp, inside_rh)
        outside_hx = humidex(s.frischluft_temp, inside_rh)
        delta_hx = inside_hx - outside_hx

        # v0.20.30: was Wattson eingeschaltet hat, schaltet Wattson auch aus
        if auto_action and current_hvac == "cool":
            last = self._override.get_last_action(entity)
            wattson_hat_an = (
                last is not None and last.uc_id == "uc11"
                and last.value == "cool"
                and not self._von_hand_seit(entity, last.set_at)
            )
            laufzeit_min = (
                (dt_util.now() - last.set_at).total_seconds() / 60
                if last is not None else 0.0
            )
            grund = auto_aus_grund(
                wattson_hat_an=wattson_hat_an,
                laufzeit_min=laufzeit_min,
                min_laufzeit_min=UC11_AUS_MIN_LAUFZEIT_MIN,
                innen_hx=inside_hx,
                an_schwelle_hx=HUMIDEX_WARM_THRESHOLD,
                hysterese_k=UC11_AUS_HYSTERESE_K,
                aussen_c=s.frischluft_temp,
                tages_max_c=s.forecast_max_temp_c,
                aussen_min_c=OUTDOOR_WARM_MIN_C,
                saison_max_c=COOL_SAISON_MAX_C,
            )
            if grund:
                acted, _ = await self._try_act(
                    "uc11", entity, "off",
                    "climate", "set_hvac_mode",
                    {"entity_id": entity, "hvac_mode": "off"},
                )
                if acted:
                    actions.append(f"UC11 {room}: Klima aus ({grund})")
                return
        if nur_aus:
            return

        # Trigger-Bedingung:
        # - Innen ≥ 28 humidex → unbequem (egal Außen)
        # - ODER Innen ≥ 26 humidex UND Innen ≥ Außen + 2°C (Klima besser als Lüften)
        too_hot = inside_hx >= HUMIDEX_UNCOMFORTABLE
        warm_and_outside_higher = (
            inside_hx >= HUMIDEX_WARM_THRESHOLD
            and delta_hx >= HUMIDEX_INSIDE_OUTSIDE_MIN_DELTA
        )
        if not (too_hot or warm_and_outside_higher):
            return

        ht_label = "HT" if (
            (room == "office" and s.ht_office_rh is not None)
            or (room != "office" and s.ht_schlaf_rh is not None)
        ) else "proxy"
        reason = (
            f"{room}: T {inside_temp:.1f}°C/{inside_rh:.0f}%RH ({ht_label}), "
            f"humidex {inside_hx:.1f}°C vs außen {outside_hx:.1f}°C "
            f"({'unbequem' if too_hot else 'warm + Außen kühler'})"
        )

        sperre = (
            kuehlsperre(
                aussen_c=s.frischluft_temp,
                tages_max_c=s.forecast_max_temp_c,
                aussen_min_c=OUTDOOR_WARM_MIN_C,
                saison_max_c=COOL_SAISON_MAX_C,
            )
            if auto_action else None
        )
        if sperre:
            # v0.20.29: an kühlen Tagen / bei kühler Außenluft kühlt Wattson
            # nicht selbst — der Advisor schlägt dann höchstens Lüften vor.
            actions.append(f"UC11 {room}: nicht selbst kühlen ({sperre})")
        if auto_action and not sperre:
            target_mode = "cool"
            target_temp = cool_target
            # v0.20.30: Sollwert von Hand verstellt, während Wattson kühlt?
            # Die Override-Erkennung vergleicht nur den Zustand (`cool`), eine
            # reine Sollwert-Änderung sah sie nicht — Wattson schrieb den Wert
            # im nächsten Tick zurück. Jetzt zählt jeder Hand-Eingriff seit
            # Wattsons letztem Write als Override (Cooldown bis Mitternacht).
            last = self._override.get_last_action(entity)
            if (last is not None and last.uc_id == "uc11"
                    and current_hvac == target_mode
                    and self._von_hand_seit(entity, last.set_at)):
                await self._override.async_record_override(
                    "uc11", entity, current_target,
                )
                remaining = self._override.cooldown_remaining_minutes("uc11")
                s.uc_status["uc11"] = f"user-override ({remaining}min Rest)"
                s.uc_reason["uc11"] = (
                    f"{room}: Sollwert von Hand auf {current_target:.1f}°C → "
                    f"Wattson hält sich raus ({remaining}min)"
                )
                return
            if (current_hvac != target_mode
                    or abs(current_target - target_temp) >= 0.5):
                # Modus und Sollwert in einem Call: `climate.set_temperature`
                # nimmt `hvac_mode` mit. Bestätigt wird über den Zustand
                # (`cool`). Bis v0.20.28 lief der Sollwert als eigener Write,
                # dessen Rücklesen den Zustand mit der Temperatur verglich —
                # scheiterte immer, und jeder Tick schrieb erneut.
                acted, _ = await self._try_act(
                    "uc11", entity, target_mode,
                    "climate", "set_temperature",
                    {"entity_id": entity, "hvac_mode": target_mode,
                     "temperature": target_temp},
                )
                if acted:
                    actions.append(
                        f"{room} → {target_mode} {current_target:.1f}→"
                        f"{target_temp:.1f}°C{modifier_str}"
                    )
        else:
            # Advisor-Mode (v0.14.1 Default): Notify mit Empfehlung
            # ...außer Proxon-Kühlung läuft eh schon und entfeuchtet die Innenluft.
            # Dann würde Fenster-Auf das torpedieren und Klima wäre Doppelmoppel.
            if s.cool_enable_on:
                actions.append(
                    f"UC11 {room}: Notify unterdrückt (Proxon-Kühlung läuft, entfeuchtet)"
                )
            else:
                await self._uc11_send_advisor_notify(
                    room, entity, inside_temp, inside_hx, outside_hx, cool_target,
                    actions, reason,
                )

    async def _uc11_send_advisor_notify(
        self, room: str, entity: str, inside_temp: float, inside_hx: float,
        outside_hx: float, cool_target: float, actions: list[str], reason: str,
    ) -> None:
        """UC11 Advisor: Sendet Push-Notify wenn Klima sinnvoll wäre. Respektiert
        Quiet-Hours (22-7) und Cooldown (60 min pro Raum). v0.15+ wird das durch
        Smart-Auto-Mode ersetzt."""
        now = dt_util.now()
        # Quiet-Hours: zwischen 22 und 7 Uhr nicht stören
        hour = now.hour
        if hour >= UC11_QUIET_START_H or hour < UC11_QUIET_END_H:
            actions.append(f"UC11 {room}: Notify unterdrückt (Quiet-Hours)")
            return
        # Cooldown
        last = self._uc11_last_notify_utc.get(room)
        if last is not None:
            elapsed_min = (now - last).total_seconds() / 60
            if elapsed_min < UC11_NOTIFY_COOLDOWN_MIN:
                remaining = UC11_NOTIFY_COOLDOWN_MIN - elapsed_min
                actions.append(
                    f"UC11 {room}: Notify unterdrückt ({remaining:.0f}min Cooldown)"
                )
                return

        room_de = {"office": "Office", "schlaf": "Schlafzimmer"}.get(room, room)
        delta_hx = inside_hx - outside_hx
        # Fenster reicht, wenn Innen nicht extrem (≥ 35 = great discomfort) UND
        # Außenluft spürbar kühler — dann Lüftungs-Vorschlag statt Klima.
        fenster_reicht = (
            inside_hx < HUMIDEX_UNCOMFORTABLE
            and delta_hx >= HUMIDEX_INSIDE_OUTSIDE_MIN_DELTA
        )

        if fenster_reicht:
            title = f"Fenster {room_de} auf?"
            message = (
                f"Innen {inside_temp:.1f}°C / gefühlt {inside_hx:.1f}°C — "
                f"außen Hx {outside_hx:.1f}°C (Δ {delta_hx:.1f}). "
                f"Lüften reicht, Klima spart Strom."
            )
            button_actions = [
                {"action": f"WATTSON_KLIMA_{room.upper()}_FENSTER",
                 "title": "Fenster auf", "icon": "sfsymbols:wind"},
                {"action": f"WATTSON_KLIMA_{room.upper()}_ON",
                 "title": "Klima trotzdem", "icon": "sfsymbols:snowflake"},
                {"action": f"WATTSON_KLIMA_{room.upper()}_OFF",
                 "title": "Ignorieren", "icon": "sfsymbols:xmark"},
            ]
        else:
            title = f"Klima {room_de} sinnvoll?"
            message = (
                f"{inside_temp:.1f}°C, gefühlt {inside_hx:.1f}°C "
                f"(außen Hx {outside_hx:.1f}°C). "
                f"Soll-Cool {cool_target:.0f}°C."
            )
            button_actions = [
                {"action": f"WATTSON_KLIMA_{room.upper()}_ON",
                 "title": f"{room_de} AN", "icon": "sfsymbols:snowflake"},
                {"action": f"WATTSON_KLIMA_{room.upper()}_OFF",
                 "title": "Ignorieren", "icon": "sfsymbols:xmark"},
            ]

        notify_data = {
            "title": title,
            "message": message,
            "data": {
                "tag": f"wattson_uc11_{room}",  # gruppiert + ersetzt vorherige
                "actions": button_actions,
            },
        }

        if self._dry_run:
            _LOGGER.info("[DRY-RUN] UC11 advisor notify %s: %s", room, message)
            actions.append(f"DRY-RUN: notify({room}) {message}")
        else:
            try:
                await self.hass.services.async_call(
                    "notify",
                    NOTIFY_SERVICE.split(".", 1)[1],
                    notify_data,
                    blocking=False,
                )
                self._uc11_last_notify_utc[room] = now
                actions.append(f"UC11 {room}: Notify gesendet ({message})")
                _LOGGER.info("UC11 advisor notify gesendet (%s): %s", room, message)
            except Exception as ex:  # noqa: BLE001
                _LOGGER.warning("UC11 notify fehlgeschlagen: %s", ex)

    async def _seed_abluft_trend_from_history(self) -> None:
        """v0.17.3: Trend-Buffer nach Restart aus der Recorder-Historie befüllen,
        damit UC12 C nicht erst TREND_MIN_SPAN_MINUTES blind ist."""
        self._trend_seeded = True
        try:
            from homeassistant.components.recorder import get_instance, history

            start = dt_util.utcnow() - timedelta(minutes=TREND_WINDOW_MINUTES)
            states = await get_instance(self.hass).async_add_executor_job(
                history.state_changes_during_period,
                self.hass, start, None, ENTITY_PROXON_ABLUFT,
            )
        except Exception as ex:  # noqa: BLE001 — Recorder fehlt/Query-Fehler, Buffer füllt live
            _LOGGER.debug("UC12 Trend-Seed aus Historie nicht möglich: %s", ex)
            return
        samples: list[tuple[datetime, float]] = []
        last_ts: datetime | None = None
        for st in states.get(ENTITY_PROXON_ABLUFT, []):
            try:
                val = float(st.state)
            except (TypeError, ValueError):
                continue  # unavailable/unknown
            ts = st.last_updated
            # Downsampling aufs Tick-Raster: Modbus aktualisiert deutlich öfter
            # als 5 min — ungesampelt würde der maxlen-Deque die ältesten
            # Einträge verdrängen und das Trend-Fenster stauchen
            if last_ts is not None and (
                (ts - last_ts).total_seconds() < SCAN_INTERVAL_SECONDS
            ):
                continue
            samples.append((ts, val))
            last_ts = ts
        # Platz für das Live-Sample des aktuellen Ticks lassen
        keep = (self._abluft_samples.maxlen or 24) - 1
        self._abluft_samples.extend(samples[-keep:])
        if samples:
            _LOGGER.info(
                "UC12 Trend-Buffer aus Historie geseedet: %d Samples "
                "(%.1f→%.1f°C über %d min)",
                len(samples), samples[0][1], samples[-1][1],
                int((samples[-1][0] - samples[0][0]).total_seconds() // 60),
            )

    def _track_abluft_trend(self, abluft_c: float) -> float | None:
        """v0.17.2 Trend-Tracker: Abluft-Steigung in °C/h über das letzte Fenster.

        Buffer wird nach Restart aus der Recorder-Historie geseedet (v0.17.3);
        ohne Recorder gilt weiterhin: Trend erst ab TREND_MIN_SPAN_MINUTES.
        """
        now = dt_util.utcnow()
        self._abluft_samples.append((now, abluft_c))
        cutoff = now - timedelta(minutes=TREND_WINDOW_MINUTES)
        while self._abluft_samples and self._abluft_samples[0][0] < cutoff:
            self._abluft_samples.popleft()
        first_ts, first_val = self._abluft_samples[0]
        span_h = (now - first_ts).total_seconds() / 3600
        if span_h * 60 < TREND_MIN_SPAN_MINUTES:
            return None
        return (abluft_c - first_val) / span_h

    @staticmethod
    def _forecast_txt(s: WattsonData) -> str:
        if s.forecast_max_temp_c is None:
            return "unbekannt"
        return f"{s.forecast_max_temp_c:.1f}°C"

    def _compute_cool_thresholds(
        self, s: WattsonData
    ) -> tuple[float, float, list[str]]:
        """Trigger- und Heat-Schwelle dynamisch berechnen.

        A (v0.17): Skalierung mit Außen-Forecast — heißer Tag draußen → Körper
        akzeptiert mehr drinnen, Schwellen rutschen hoch (Komfort-Adaption nach
        EN 16798-1, vereinfacht).
        B (v0.17.2): Schwüle — RH-Proxy ≥ COOL_HUMIDEX_RH_PCT → Trigger sinkt,
        weil sich dieselbe Abluft wärmer anfühlt.
        C (v0.17.2): Trend — Abluft steigt ≥ COOL_TREND_RISE_C_PER_H → Heat
        sinkt, Force-Kühlung greift früher bevor es wirklich heiß ist.

        Returns (trigger, heat, korrektur-notizen für reason-Strings).
        """
        outside = (
            COOL_OUTSIDE_REF_C if s.forecast_max_temp_c is None
            else s.forecast_max_temp_c
        )
        delta = COOL_OUTSIDE_SLOPE * (outside - COOL_OUTSIDE_REF_C)
        trigger = max(
            COOL_TRIGGER_MIN_C,
            min(COOL_TRIGGER_MAX_C, COOL_ABLUFT_TRIGGER_C + delta),
        )
        heat = max(
            COOL_HEAT_MIN_C,
            min(COOL_HEAT_MAX_C, COOL_ABLUFT_HEAT_C + delta),
        )
        notes: list[str] = []
        if s.humidity_proxy_pct >= COOL_HUMIDEX_RH_PCT:
            trigger += COOL_HUMIDEX_TRIGGER_DELTA
            notes.append(
                f"schwül {s.humidity_proxy_pct:.0f}%RH → "
                f"Trigger {COOL_HUMIDEX_TRIGGER_DELTA:+.1f}"
            )
        trend = s.abluft_trend_c_per_h
        if trend is not None and trend >= COOL_TREND_RISE_C_PER_H:
            heat += COOL_TREND_HEAT_DELTA
            notes.append(
                f"Trend +{trend:.1f}°C/h → Heat {COOL_TREND_HEAT_DELTA:+.1f}"
            )
        # Heat darf nie auf/unter Trigger fallen — sonst force-kühlt UC12 dauernd.
        # Das Totband des Hitze-Zweigs wird nicht hier eingerechnet, sondern in
        # `cool_decision` beschnitten: `heat + 0.5 + Hysterese` hätte jede
        # Trend-Korrektur (C) aufgefressen, solange der Trigger bei 24.0 steht
        # (max(25.0, 25.5) = 25.5).
        heat = max(heat, trigger + 0.5)
        return trigger, heat, notes

    async def _handle_uc12_cooling(
        self, s: WattsonData, now: datetime, actions: list[str],
        *, sleep_only_off: bool = False,
    ) -> None:
        """UC12: Proxon-Kühlung-Freigabe netzdienlich steuern. Setzt s.cooling_active
        damit UC10 die Discharge-Sperre entsprechend lockern kann.

        `sleep_only_off` ist der Aufruf aus dem Schlafmodus-Gate (v0.20.9): dort
        darf UC12 ausschalten, aber nichts anwerfen. Ohne diesen Aufruf lief der
        Handler nachts überhaupt nicht — eine schon offene Freigabe fror ein,
        und der eigene „Schlafmodus → aus"-Zweig war für genau diesen Fall
        toter Code. Am 18.09.2026 ging die Freigabe 13:42 auf, der Schlafmodus
        begann 22:49, und sie stand bis 09:16 des Folgetags durch.
        """
        s.uc_status["uc12"] = (
            "schlafmodus" if sleep_only_off else self._uc_idle_status("uc12")
        )
        s.uc_reason["uc12"] = ""
        s.cool_heat_forced = False
        s.cool_pv_forced = False

        # Die Hitze-Uhr läuft nur, solange UC12 entscheidet. Kehrt der Handler
        # vorher zurück, darf sie keine alte Startzeit über die Pause tragen.
        if not self._override.is_enabled("uc12") or self._override.in_cooldown("uc12"):
            self._uc12_hitze_seit = None

        if not self._override.is_enabled("uc12"):
            s.uc_status["uc12"] = "disabled"
            s.uc_reason["uc12"] = "disabled (per Switch)"
            s.cooling_active = s.cool_enable_on  # respect aktuellen Zustand
            return

        if self._override.in_cooldown("uc12"):
            remaining = self._override.cooldown_remaining_minutes("uc12")
            s.uc_status["uc12"] = f"user-override ({remaining}min Rest)"
            s.uc_reason["uc12"] = f"user-override aktiv ({remaining}min Rest)"
            s.cooling_active = s.cool_enable_on
            if not sleep_only_off:
                # Reminder: User hat Kühlung von Hand an → erinnern wenn kühl
                # genug / teuer. Nachts nicht: der Push wird ohnehin
                # unterdrückt, hängt aber je Tick eine Zeile in `last_actions`.
                await self._uc12_send_reminder(s, now, actions)
            return

        # Adaptive Schwellen: A Outdoor-Forecast (v0.17), B Schwüle + C Trend (v0.17.2)
        trigger_c, heat_c, korrekturen = self._compute_cool_thresholds(s)
        scale_info = (
            f"Trigger {trigger_c:.1f}°C / Heat {heat_c:.1f}°C "
            f"(Außen-Forecast max {self._forecast_txt(s)}"
            + (", " + ", ".join(korrekturen) if korrekturen else "")
            + ")"
        )
        spread = (s.expensive_4h_avg - s.cheapest_4h_avg
                  if s.expensive_4h_avg and s.cheapest_4h_avg else 0)

        entscheidung = cool_decision(
            abluft_c=s.abluft_temp,
            trigger_c=trigger_c,
            heat_c=heat_c,
            off_c=trigger_c - COOL_ABLUFT_HYSTERESE_C,
            hysteresis_c=COOL_ABLUFT_HYSTERESE_C,
            pv_surplus_w=s.pv_surplus,
            pv_min_w=PV_COOLING_MIN_W,
            pv_band_w=COOL_PV_HYSTERESE_W,
            pv_entry_delta_c=COOL_PV_ENTRY_DELTA_C,
            spread_eur=spread,
            spread_threshold_eur=SMART_SPREAD_THRESHOLD_EUR,
            in_cheapest_4h=bool(
                s.cheapest_4h_start
                and is_in_window(now, s.cheapest_4h_start, s.cheapest_4h_end)
            ),
            expensive=s.price_level in UC12_EXPENSIVE_LEVELS,
            price_level=s.price_level,
            urlaub=s.urlaub_mode,
            sleep=s.sleep_mode,
            cooling_on=s.cool_enable_on,
            # Ein Merker gilt nur, wenn die Freigabe auch wirklich offen *ist*.
            # Ein Hand-Aus zwischen zwei Ticks bemerkt Wattson erst hier. Bis
            # v0.20.15 kam ein nie angekommener Write dazu (`_try_act` schickte
            # mit `blocking=False` ab); seit v0.20.16 wird nur noch gemerkt,
            # was bestätigt ist. Ohne dieses `and` spannte die Abweichung das
            # Totband auf und UC12 meldete „Hitze 24.8°C ≥ 24.5°C" bei
            # geschlossener Freigabe — genau die Falschaussage, die weg soll.
            heat_forced=self._prev.cool_heat_forced and s.cool_enable_on,
            pv_forced=self._prev.cool_pv_forced and s.cool_enable_on,
            dwell_min=self._uc12_dwell_minutes(now),
            min_dwell_min=COOL_MIN_DWELL_MIN,
            schwellen_info=scale_info,
            zuluft_c=s.zuluft_temp,
            frischluft_c=self._fval_or_none(ENTITY_FRISCHLUFT),
            heizbetrieb_delta_k=COOL_HEIZBETRIEB_DELTA_K,
            hitze_dauer_min=self._uc12_hitze_dauer_minutes(s.abluft_temp, heat_c, now),
            hitze_min_dauer_min=COOL_HEAT_MIN_DAUER_MIN,
            aussen_max_c=s.forecast_max_temp_c,
            saison_max_c=COOL_SAISON_MAX_C,
        )
        should_cool = entscheidung.cool
        reason = entscheidung.reason
        s.cooling_active = should_cool
        s.uc_reason["uc12"] = reason

        # Force-Hitze bei teurem Strom melden — nur beim Einschalten, nicht
        # während des Laufs: sonst kommt im Totband stündlich ein Push für einen
        # Zustand, den der Nutzer längst kennt.
        if (
            entscheidung.kind == "hitze"
            and s.price_level in UC12_EXPENSIVE_LEVELS
            and not s.cool_enable_on
        ):
            await self._uc12_send_heat_notify(
                s, now, actions, entscheidung.heat_limit_c, heat_c,
                f"expensive ({s.price_level})",
            )

        # Switch anpassen wenn nötig
        if should_cool == s.cool_enable_on:
            self._uc12_set_latches(s, entscheidung, laeuft=s.cool_enable_on)
            if not sleep_only_off:
                s.uc_status["uc12"] = self._uc_idle_status("uc12")
            return

        if sleep_only_off and should_cool:
            # Kann nach der Entscheidungsordnung nicht auftreten (Schlafmodus
            # schaltet immer aus) — steht als Riegel, damit ein künftiger Zweig
            # nachts nicht doch die Lüfterstufe hochtreibt.
            s.uc_reason["uc12"] = f"{reason} — im Schlafmodus nicht eingeschaltet"
            s.cooling_active = s.cool_enable_on
            self._uc12_set_latches(s, entscheidung, laeuft=s.cool_enable_on)
            return

        target_value = "on" if should_cool else "off"
        service = "turn_on" if should_cool else "turn_off"
        _LOGGER.info("UC12: switch %s (%s)", target_value, reason)

        acted, act_desc = await self._try_act(
            "uc12", ENTITY_PROXON_COOL_ENABLE, target_value,
            "switch", service,
            {"entity_id": ENTITY_PROXON_COOL_ENABLE},
        )
        if acted:
            actions.append(act_desc)
            # Verweildauer ab dem eigenen Write zählen — auch im Dry-Run, sonst
            # probt der Probelauf die Sperre nie.
            self._uc12_last_switch_at = now
            s.uc_status["uc12"] = (
                "schlafmodus → aus" if sleep_only_off else "aktiv"
            )
        else:
            s.uc_status["uc12"] = act_desc
            s.uc_reason["uc12"] = f"{reason} (geblockt: {act_desc})"
        # Merker erst setzen, wenn die Freigabe danach offen sein *soll*; ob sie
        # es wirklich ist, entscheidet der nächste Tick am gelesenen Switch
        # (`heat_forced=… and s.cool_enable_on` oben).
        self._uc12_set_latches(
            s, entscheidung, laeuft=should_cool if acted else s.cool_enable_on,
        )

    @staticmethod
    def _uc12_set_latches(
        s: WattsonData, entscheidung: CoolDecision, *, laeuft: bool
    ) -> None:
        """Totband-Merker für den nächsten Tick festschreiben.

        `laeuft` ist der gewollte Zustand der Freigabe nach diesem Tick. Ein
        geblockter oder nicht angekommener Write (seit v0.20.16 liefert
        `_try_act` dann `acted=False`) setzt gar keinen Merker. Gegen ein
        Hand-Aus zwischen zwei Ticks hilft das allein nicht, deshalb wird der
        Merker beim Lesen zusätzlich mit dem tatsächlichen Switch-Zustand
        verrechnet.

        Im Dry-Run folgt er dem simulierten Zustand. Vollständig geprobt wird
        die neue Logik dort trotzdem nicht: `cool_enable_on` kommt weiter vom
        echten Switch, der im Dry-Run nie umschaltet.
        """
        s.cool_heat_forced = entscheidung.heat_forced and laeuft
        s.cool_pv_forced = entscheidung.pv_forced and laeuft

    async def _uc12_send_reminder(
        self, s: WattsonData, now: datetime, actions: list[str]
    ) -> None:
        """UC12 Reminder: User hat Kühlung von Hand an (Override aktiv) und vergisst
        evtl. das Ausschalten. Push wenn kühl genug (Abluft ≤ Trigger) ODER Preis-Level
        ≥ expensive. Wattson schaltet NIE selbst — die Buttons entscheiden. Respektiert
        Schlafmodus/Quiet-Hours, Snooze (Helper) und Cooldown (1/h)."""
        if not s.cool_enable_on:
            return  # Kühlung ist aus → nichts zu erinnern

        cool_enough = s.abluft_temp <= COOL_ABLUFT_TRIGGER_C
        expensive = s.price_level in UC12_EXPENSIVE_LEVELS
        if not (cool_enough or expensive):
            return

        # Schlafmodus / Quiet-Hours: nicht stören (Frau leichter Schläfer)
        if s.sleep_mode or now.hour >= UC11_QUIET_START_H or now.hour < UC11_QUIET_END_H:
            actions.append("UC12 Reminder unterdrückt (Schlafmodus/Quiet-Hours)")
            return

        # Snooze aktiv?
        if s.cool_snooze_until and now < s.cool_snooze_until:
            return

        # Cooldown — max 1 Reminder/h
        if self._uc12_last_reminder_utc is not None:
            elapsed_min = (now - self._uc12_last_reminder_utc).total_seconds() / 60
            if elapsed_min < UC12_REMINDER_COOLDOWN_MIN:
                return

        if cool_enough and expensive:
            grund = f"kühl genug (Abluft {s.abluft_temp:.1f}°C) + Strom teuer ({s.price_level})"
        elif cool_enough:
            grund = f"kühl genug — Abluft {s.abluft_temp:.1f}°C ≤ {COOL_ABLUFT_TRIGGER_C:.0f}°C"
        else:
            grund = f"Strom teuer ({s.price_level})"

        notify_data = {
            "title": "Proxon-Kühlung noch an",
            "message": f"Du hast die Kühlung von Hand an. {grund}. Ausschalten?",
            "data": {
                "tag": "wattson_uc12_kuehlung",  # gruppiert + ersetzt vorherige
                "actions": [
                    {"action": "WATTSON_KUEHL_AUS", "title": "Aus",
                     "icon": "sfsymbols:power"},
                    {"action": "WATTSON_KUEHL_SNOOZE_30", "title": "30 min",
                     "icon": "sfsymbols:clock"},
                    {"action": "WATTSON_KUEHL_SNOOZE_60", "title": "1 h",
                     "icon": "sfsymbols:clock"},
                ],
            },
        }

        if self._dry_run:
            _LOGGER.info("[DRY-RUN] UC12 reminder: %s", grund)
            actions.append(f"DRY-RUN: UC12 reminder ({grund})")
            return
        try:
            await self.hass.services.async_call(
                "notify", NOTIFY_SERVICE.split(".", 1)[1], notify_data, blocking=False,
            )
            self._uc12_last_reminder_utc = now
            actions.append(f"UC12 Reminder gesendet ({grund})")
            _LOGGER.info("UC12 reminder gesendet: %s", grund)
        except Exception as ex:  # noqa: BLE001
            _LOGGER.warning("UC12 reminder fehlgeschlagen: %s", ex)

    async def _uc12_send_heat_notify(
        self, s: WattsonData, now: datetime, actions: list[str],
        heat_limit_c: float, heat_c: float, grund_bruch: str,
    ) -> None:
        """v0.17: Push wenn Force-Hitze die Expensive-Sperre bricht.

        (Seit v0.18.7 bricht Force-Hitze den Schlafmodus nicht mehr — der
        Sleep-Pfad hierher ist entfallen.)
        Wattson kühlt weiter (richtig!), informiert aber, warum: damit der User
        nicht rätselt, wieso die Box im teuren Fenster noch dreht.
        Quiet-Hours (22-7) und Schlafmodus unterdrücken, 60min-Cooldown.

        v0.20.9: `heat_limit_c` ist die *verglichene* Schwelle, `heat_c` die
        konfigurierte. Beides steht in der Meldung, wenn sie auseinanderfallen —
        eine Push-Nachricht, die 24,5 °C als „Heat-Schwelle" ausgibt, während
        25,5 °C eingestellt sind, ist dieselbe Falschaussage wie die alte
        Begründung „Hitze 24.8°C ≥ 25.5°C", nur in die andere Richtung.
        """
        schwelle_txt = f"{heat_limit_c:.1f}°C"
        if heat_limit_c < heat_c:
            schwelle_txt += f" (Totband unter Schwelle {heat_c:.1f}°C)"

        # Quiet-Hours / Schlafmodus: Sonja ist leichter Schläfer — kein Push
        if (
            s.sleep_mode
            or now.hour >= UC11_QUIET_START_H
            or now.hour < UC11_QUIET_END_H
        ):
            actions.append(
                f"UC12 Heat-Notify unterdrückt (Quiet-Hours, "
                f"Abluft {s.abluft_temp:.1f}°C ≥ {schwelle_txt})"
            )
            return

        # Cooldown
        if self._uc12_last_heat_notify_utc is not None:
            elapsed_min = (
                now - self._uc12_last_heat_notify_utc
            ).total_seconds() / 60
            if elapsed_min < UC12_HEAT_NOTIFY_COOLDOWN_MIN:
                return

        notify_data = {
            "title": f"Hitze {s.abluft_temp:.1f}°C — Kühlung läuft",
            "message": (
                f"Trotz {grund_bruch}: Außen-Forecast max "
                f"{self._forecast_txt(s)} → Heat-Schwelle "
                f"{schwelle_txt} überschritten."
            ),
            "data": {
                "tag": "wattson_uc12_heat",
            },
        }

        if self._dry_run:
            _LOGGER.info("[DRY-RUN] UC12 heat notify: %s", grund_bruch)
            actions.append(f"DRY-RUN: UC12 heat-notify ({grund_bruch})")
            return

        try:
            await self.hass.services.async_call(
                "notify", NOTIFY_SERVICE.split(".", 1)[1], notify_data,
                blocking=False,
            )
            self._uc12_last_heat_notify_utc = now
            actions.append(
                f"UC12 Heat-Notify gesendet ({grund_bruch}, "
                f"Abluft {s.abluft_temp:.1f}°C)"
            )
            _LOGGER.info(
                "UC12 heat notify gesendet: %s (Abluft %.1f°C)",
                grund_bruch, s.abluft_temp,
            )
        except Exception as ex:  # noqa: BLE001
            _LOGGER.warning("UC12 heat notify fehlgeschlagen: %s", ex)

    async def _handle_uc14_grid_charge(
        self, s: WattsonData, now: datetime, actions: list[str]
    ) -> None:
        """UC14: Batterie aus Netz laden bei Spread ≥ 11 ct + Fenster passend zum freien SOC-Platz.

        Aktiv-Bedingungen (alle erfüllt):
        - EMHASS verfügbar UND `p_batt < 0` (Plan sagt: laden)
        - Aktueller Preis ≤ max_price_next_24h − 11 ct (großer Spread)
        - SOC < 90%
        - Genug zusammenhängende günstige Minuten ab now: max(30min, freier_SOC×4.6kWh/1.5kW×1.1)
        - Override-aware (Sleep/Urlaub/manueller Eingriff)
        """
        s.uc_status["uc14"] = self._uc_idle_status("uc14")
        s.uc_reason["uc14"] = ""

        def _set_inactive(reason: str) -> None:
            s.uc_reason["uc14"] = reason
            s.uc14_active = False

        if self._e3dc is None:
            _set_inactive("deaktiviert (kein E3DC konfiguriert)")
            return
        if s.tarif == "festpreis":
            # Festpreis: jede kWh kostet gleich, Netzladen bringt nur Ladeverluste
            await self._end_uc14_grid_charge_if_active(s, actions, "Festpreis")
            s.uc_status["uc14"] = "festpreis"
            _set_inactive("Festpreis — Netzladen spart nichts")
            return
        if not self._override.is_enabled("uc14"):
            s.uc_status["uc14"] = "disabled"
            _set_inactive("disabled (per Switch)")
            return
        if self._override.in_cooldown("uc14"):
            remaining = self._override.cooldown_remaining_minutes("uc14")
            s.uc_status["uc14"] = f"user-override ({remaining}min Rest)"
            _set_inactive(f"user-override aktiv ({remaining}min Rest)")
            return
        if s.sleep_mode:
            await self._end_uc14_grid_charge_if_active(s, actions, "Schlafmodus")
            _set_inactive("Schlafmodus aktiv")
            return
        if not s.emhass_available:
            await self._end_uc14_grid_charge_if_active(s, actions, "EMHASS weg")
            _set_inactive("EMHASS nicht verfügbar")
            return
        if s.emhass_p_batt_plan >= 0:
            self._uc14_nonneg_ticks += 1
        else:
            self._uc14_nonneg_ticks = 0
        if not grid_charge_holds(
            p_batt_w=s.emhass_p_batt_plan,
            band_w=UC14_P_BATT_DEADBAND_W,
            active=self._uc14_active,
            nonneg_ticks=self._uc14_nonneg_ticks,
            max_nonneg_ticks=UC14_P_BATT_HOLD_CYCLES,
        ):
            grund = (
                f"EMHASS p_batt≥0 seit {self._uc14_nonneg_ticks} Cycles"
                if self._uc14_nonneg_ticks >= UC14_P_BATT_HOLD_CYCLES
                else "EMHASS p_batt≥0"
            )
            await self._end_uc14_grid_charge_if_active(s, actions, grund)
            _set_inactive(f"EMHASS will nicht laden (p_batt={s.emhass_p_batt_plan:.0f}W)")
            return
        if s.battery_soc >= UC14_SOC_MAX_PCT:
            await self._end_uc14_grid_charge_if_active(s, actions, f"SOC≥{UC14_SOC_MAX_PCT}%")
            _set_inactive(f"SOC {s.battery_soc}% ≥ {UC14_SOC_MAX_PCT}%")
            return
        if not s.forecast_slots:
            await self._end_uc14_grid_charge_if_active(s, actions, "Forecast leer")
            _set_inactive("kein Tibber-Forecast verfügbar")
            return

        # Spread-Check: Max-Preis nächste 24h finden
        upcoming = upcoming_slots(s.forecast_slots, now, 24)
        if not upcoming:
            await self._end_uc14_grid_charge_if_active(s, actions, "keine Slots")
            _set_inactive("keine Forecast-Slots in nächsten 24h")
            return
        max_price = max(sl.price for sl in upcoming)
        spread_threshold_eur = UC14_MIN_SPREAD_CT_KWH / 100.0
        trigger_price = max_price - spread_threshold_eur
        current_price = s.price
        spread_ct = (max_price - current_price) * 100
        s.uc14_spread_ct = spread_ct

        if current_price > trigger_price:
            await self._end_uc14_grid_charge_if_active(s, actions, f"Spread {spread_ct:.1f}ct zu klein")
            _set_inactive(
                f"Preis {current_price*100:.1f}ct, Spread nur {spread_ct:.1f}ct "
                f"< {UC14_MIN_SPREAD_CT_KWH:.0f}ct (Max heute {max_price*100:.1f}ct)"
            )
            return

        # Fenster-Länge nach freiem SOC-Platz
        free_pct = UC14_SOC_MAX_PCT - s.battery_soc
        needed_kwh = free_pct / 100.0 * UC14_BAT_CAPACITY_KWH * UC14_TOPUP_OVERHEAD_FACTOR
        needed_minutes = max(
            UC14_MIN_WINDOW_MINUTES,
            int(needed_kwh / UC14_CHARGE_POWER_KW * 60),
        )
        cheap_minutes = consecutive_cheap_minutes_from_now(
            s.forecast_slots, now, trigger_price,
        )
        s.uc14_window_minutes = cheap_minutes
        s.uc14_needed_minutes = needed_minutes

        if cheap_minutes < needed_minutes:
            await self._end_uc14_grid_charge_if_active(
                s, actions, f"Fenster {cheap_minutes}min < {needed_minutes}min benötigt",
            )
            _set_inactive(
                f"Fenster zu kurz: {cheap_minutes} min < {needed_minutes} min "
                f"(SOC {s.battery_soc}%→{UC14_SOC_MAX_PCT}% braucht {needed_kwh:.2f} kWh)"
            )
            return

        # → Bedingungen erfüllt, UC14 aktivieren
        reason = (
            f"Spread {spread_ct:.1f}ct (jetzt {current_price*100:.1f}ct vs Max "
            f"{max_price*100:.1f}ct), Fenster {cheap_minutes} min "
            f"(brauche {needed_minutes} min für SOC {s.battery_soc}%→{UC14_SOC_MAX_PCT}%)"
        )

        # Aktuelle Settings holen für Override-Detect
        current_settings = await self._e3dc.get_power_settings()
        if current_settings is None:
            _set_inactive("E3DC nicht erreichbar")
            return
        current_max_charge = int(current_settings.get("maxChargePower", UC14_FORCE_CHARGE_W))

        # Override-Detection: hat User maxChargePower extern geändert?
        if (self._last_max_charge is not None and self._uc14_active
                and abs(current_max_charge - self._last_max_charge) > 50):
                prev = self._last_max_charge
                await self._override.async_record_override(
                    "uc14", "e3dc_max_charge_power", current_max_charge,
                )
                self._last_max_charge = None
                self._uc14_active = False
                remaining = self._override.cooldown_remaining_minutes("uc14")
                s.uc_status["uc14"] = f"user-override neu erkannt ({remaining}min)"
                s.uc_reason["uc14"] = (
                    f"User hat maxChargePower extern auf {current_max_charge}W "
                    f"gesetzt (war {prev}W)"
                )
                return

        # Idempotenz: wenn schon aktiv und gesetzt, nichts tun
        if (self._uc14_active
                and abs(UC14_FORCE_CHARGE_W - current_max_charge) <= 50
                and int(current_settings.get("maxDischargePower", 1500)) == 0):
            s.uc14_active = True
            s.uc_status["uc14"] = "aktiv"
            s.uc_reason["uc14"] = f"aktiv — {reason}"
            return

        # Setzen: max_charge=1500 UND max_discharge=0 in einem Call
        desc = (f"e3dc.set_power_limits(charge={UC14_FORCE_CHARGE_W}W, discharge=0W) "
                f"← UC14 Netzladen")
        _LOGGER.info("UC14: %s — %s", desc, reason)

        if self._dry_run:
            _LOGGER.info("[DRY-RUN] %s", desc)
            actions.append(f"DRY-RUN: {desc}")
            self._uc14_active = True
            s.uc14_active = True
            s.uc_status["uc14"] = "aktiv"
            s.uc_reason["uc14"] = reason
            return

        success = await self._e3dc.set_power_limits(
            max_charge_w=UC14_FORCE_CHARGE_W, max_discharge_w=0,
        )
        if success:
            self._last_max_charge = UC14_FORCE_CHARGE_W
            self._last_max_discharge = 0  # UC10 verlässt sich darauf
            self._uc14_active = True
            s.uc14_active = True
            actions.append(desc)
            s.uc_status["uc14"] = "aktiv"
            s.uc_reason["uc14"] = reason
        else:
            s.uc_status["uc14"] = "fehler"
            s.uc_reason["uc14"] = "E3DC POST set_power_limits fehlgeschlagen"

    async def _end_uc14_grid_charge_if_active(
        self, s: WattsonData, actions: list[str], suffix: str,
    ) -> None:
        """Beendet UC14 sauber: max_charge zurück auf Default (1500W), max_discharge
        bleibt erstmal 0 — UC10 setzt im selben Cycle neu nach EMHASS-Plan."""
        if not self._uc14_active:
            return
        desc = (f"e3dc.set_max_charge_power({UC14_FORCE_CHARGE_W}W default) "
                f"← UC14 Ende ({suffix})")
        _LOGGER.info("UC14: %s", desc)
        if self._dry_run:
            actions.append(f"DRY-RUN: {desc}")
        else:
            await self._e3dc.set_max_charge_power(UC14_FORCE_CHARGE_W)
            actions.append(desc)
        self._uc14_active = False
        self._last_max_charge = None
        # _last_max_discharge bleibt — UC10 übernimmt jetzt

    def _evcc_batterie_einfluss(self, now: datetime) -> str | None:
        """Liest evccs Batteriemodus aus HA, siehe forecast.evcc_batterie_einfluss."""
        state = self.hass.states.get(ENTITY_EVCC_BATTERY_MODE)
        if state is None:
            return None
        seit_min = (now - state.last_changed).total_seconds() / 60
        return evcc_batterie_einfluss(
            state.state, seit_min, EVCC_BATTERY_GRACE_MIN, EVCC_BATTERY_MODES_HALTEN,
        )

    async def _handle_uc10_discharge_lock(
        self, s: WattsonData, now: datetime, actions: list[str]
    ) -> None:
        """UC10: E3DC-Batterie-Discharge granular steuern via maxDischargePower.
        EMHASS-driven: setzt maxDischargePower = EMHASS p_batt_plan (clamped 0-1500).
        Fallback Heuristik: lock=on → 0W, lock=off → 1500W.

        Wenn UC14 (Netzladen) aktiv ist, hat UC14 bereits max_discharge=0 gesetzt
        — UC10 macht dann nichts (kein eigener POST → kein doppelter Write).

        Lädt das Auto, sperrt UC10 die Entladung selbst (0 W) — evcc soll die
        Batterie nicht mehr anfassen (batteryDischargeControl=false). Hält evcc
        sie trotzdem, gibt UC10 nicht dagegen frei. Setzt evcc nach einem
        Moduswechsel auf das Maximum zurück, ist das kein Hand-Eingriff
        (v0.20.25)."""
        s.uc_status["uc10"] = self._uc_idle_status("uc10")
        s.uc_reason["uc10"] = ""

        if self._e3dc is None:
            s.uc_reason["uc10"] = "deaktiviert (kein E3DC konfiguriert)"
            return
        if s.uc14_active:
            s.uc_reason["uc10"] = "UC14 Netzladen aktiv — UC10 pausiert"
            return
        if not self._override.is_enabled("uc10"):
            s.uc_status["uc10"] = "disabled"
            s.uc_reason["uc10"] = "disabled (per Switch)"
            return
        if self._override.in_cooldown("uc10"):
            remaining = self._override.cooldown_remaining_minutes("uc10")
            s.uc_status["uc10"] = f"user-override ({remaining}min Rest)"
            s.uc_reason["uc10"] = f"user-override aktiv ({remaining}min Rest)"
            return

        # Entscheidung: EMHASS-Plan vs Heuristik → target maxDischargePower
        if s.emhass_available:
            # EMHASS plant Discharge granular (z.B. 600W). Wir folgen direkt.
            # Wenn Plan < threshold → 0W (Sperre), sonst clamp 0..1500
            if s.emhass_p_batt_plan < EMHASS_BATT_DISCHARGE_MIN_W:
                target_w = 0
            else:
                target_w = min(int(s.emhass_p_batt_plan), E3DC_MAX_DISCHARGE_W)
            decision_source = f"EMHASS p_batt={s.emhass_p_batt_plan:.0f}W"
            should_lock = target_w == 0
        else:
            # Fallback Heuristik (binary lock on/off)
            if not (s.cheapest_4h_avg is not None and s.expensive_4h_avg is not None
                    and s.cheapest_4h_start and s.cheapest_4h_end):
                # Kein Forecast → kein Eingriff (Default Power-Limit setzen)
                target_w = E3DC_MAX_DISCHARGE_W
                decision_source = "kein EMHASS UND kein Tibber-Forecast → Default"
                should_lock = False
            else:
                spread = s.expensive_4h_avg - s.cheapest_4h_avg
                s.uc10_spread_eur = spread
                in_cheapest = is_in_window(now, s.cheapest_4h_start, s.cheapest_4h_end)
                pv_bypass_threshold = BATTERIE_KAPAZITAT_KWH * PV_BYPASS_FACTOR
                pv_bypass_active = s.pv_fc_tomorrow > pv_bypass_threshold
                cooling_bypass = bool(
                    s.cooling_active and spread < SMART_SPREAD_THRESHOLD_EUR
                )
                should_lock = bool(
                    spread >= MIN_SPREAD_EUR
                    and in_cheapest
                    and s.battery_soc >= SOC_BATTERY_RESERVE
                    and not pv_bypass_active
                    and not cooling_bypass
                )
                target_w = 0 if should_lock else E3DC_MAX_DISCHARGE_W
                bypass_parts = []
                if pv_bypass_active:
                    bypass_parts.append("PV-bypass")
                if cooling_bypass:
                    bypass_parts.append("UC12-bypass")
                bypass_str = f" [{', '.join(bypass_parts)}]" if bypass_parts else ""
                decision_source = (
                    f"Heuristik (spread {spread*100:.1f}ct, SOC {s.battery_soc}%)"
                    f"{bypass_str}"
                )

        s.uc10_idle_active = should_lock

        # Aktuelle E3DC power_settings holen für Override-Detection
        current_settings = await self._e3dc.get_power_settings()
        if current_settings is None:
            s.uc_reason["uc10"] = "E3DC nicht erreichbar"
            return
        current_max_discharge = int(current_settings.get("maxDischargePower", E3DC_MAX_DISCHARGE_W))

        # Lädt das Auto, sperrt UC10 selbst. Hält evcc die Batterie noch
        # (batteryDischargeControl an), nicht dagegen freigeben.
        evcc = self._evcc_batterie_einfluss(now)
        auto_laedt = self._raw_state(ENTITY_EVCC_CHARGING) == "on"
        ziel, grund = uc10_evcc_abgleich(target_w, auto_laedt, evcc)
        if ziel is None:
            # Gedächtnis vergessen: evccs eigene Writes sind kein Hand-Eingriff
            self._last_max_discharge = None
            s.uc_reason["uc10"] = f"{grund}, {current_max_discharge}W max-discharge"
            return
        if grund is not None:
            decision_source = f"{grund} (sonst {target_w}W, {decision_source})"
            target_w = ziel
            should_lock = True
            s.uc10_idle_active = True

        # Override-Detection: hat jemand maxDischargePower extern geändert?
        # Toleranz 50W gegen Float-Rundung
        fremd = uc10_fremdaenderung(
            current_max_discharge, self._last_max_discharge, evcc, E3DC_MAX_DISCHARGE_W,
        )
        if fremd == "evcc":
            _LOGGER.info(
                "UC10: maxDischargePower %sW (gebucht %sW) kommt von evcc "
                "(Batteriemodus kürzlich gewechselt) — kein Override",
                current_max_discharge, self._last_max_discharge,
            )
            # Normal weiter: der Block unten setzt das Ziel neu
            self._last_max_discharge = None
        elif fremd == "user":
            prev = self._last_max_discharge
            await self._override.async_record_override(
                "uc10", "e3dc_max_discharge_power", current_max_discharge,
            )
            # Memory zurücksetzen — sonst feuert der Detect direkt nach
            # Cooldown-Ende oder Resume erneut (Race beobachtet 2026-05-27)
            self._last_max_discharge = None
            remaining = self._override.cooldown_remaining_minutes("uc10")
            s.uc_status["uc10"] = f"user-override neu erkannt ({remaining}min)"
            s.uc_reason["uc10"] = (
                f"User hat maxDischargePower extern auf {current_max_discharge}W "
                f"gesetzt (war {prev}W)"
            )
            return

        # Nur setzen wenn deutlich anders (>50W) — vermeidet unnötige Writes
        if abs(target_w - current_max_discharge) <= 50:
            s.uc_reason["uc10"] = (
                f"OK ({target_w}W max-discharge) — {decision_source}"
            )
            self._last_max_discharge = current_max_discharge
            return

        desc = f"e3dc.set_max_discharge_power({target_w}W) ← war {current_max_discharge}W"
        reason = f"{desc} — {decision_source}"
        _LOGGER.info("UC10: %s", reason)

        if self._dry_run:
            _LOGGER.info("[DRY-RUN] %s", desc)
            actions.append(f"DRY-RUN: {desc}")
            s.uc_status["uc10"] = "aktiv"
            s.uc_reason["uc10"] = reason
        else:
            success = await self._e3dc.set_max_discharge_power(target_w)
            if success:
                self._last_max_discharge = target_w
                actions.append(desc)
                s.uc_status["uc10"] = "aktiv"
                s.uc_reason["uc10"] = reason
            else:
                s.uc_status["uc10"] = "fehler"
                s.uc_reason["uc10"] = "E3DC POST set_max_discharge_power fehlgeschlagen"

    async def _run_trip_planning(
        self, s: WattsonData, now: datetime, actions: list[str]
    ) -> None:
        """UC2 isoliert ausführen.

        Kalenderdaten kommen von außen (fremde Formate, Ganztags-Events); ein
        Fehler hier darf nicht den ganzen Tick und damit alle anderen UCs reißen.
        """
        try:
            await self._handle_trip_planning(s, now, actions)
            # Die UC-Kachel im Dashboard liest `uc_reason`, nicht `trip_reason`.
            # Die frühen Ausstiege setzen beides; der normale Weg setzte nur
            # `trip_reason`, die Kachel zeigte dann bloß „aktiv".
            s.uc_reason["uc2"] = s.trip_reason
        except Exception as ex:
            _LOGGER.exception("UC2 Trip-Planning fehlgeschlagen")
            s.trip_reason = f"Fehler: {ex}"
            s.uc_status["uc2"] = "fehler"
            s.uc_reason["uc2"] = s.trip_reason

    async def _handle_trip_planning(
        self, s: WattsonData, now: datetime, actions: list[str]
    ) -> None:
        # Default: aktiv mit reason — wird ggf. überschrieben
        s.uc_status["uc2"] = self._uc_idle_status("uc2")
        cfg = self._trip_cfg
        if not self._override.is_enabled("uc2"):
            s.trip_reason = "disabled (per Switch)"
            s.uc_status["uc2"] = "disabled"
            s.uc_reason["uc2"] = s.trip_reason
            return
        # UC2 erbt UC6's mode-Override — wenn User mode überschrieben hat,
        # macht ein Plan ohnehin keinen Sinn (pv-Mode wird nicht greifen)
        if self._override.in_cooldown("uc6"):
            remaining = self._override.cooldown_remaining_minutes("uc6")
            s.trip_reason = f"pausiert — evcc Mode-Override aktiv ({remaining}min Rest)"
            s.uc_status["uc2"] = f"user-override via uc6 ({remaining}min Rest)"
            s.uc_reason["uc2"] = s.trip_reason
            return
        if cfg is None or cfg.gmaps is None:
            s.trip_reason = "deaktiviert (kein Google Maps Key)"
            s.uc_status["uc2"] = "aktiv"
            s.uc_reason["uc2"] = s.trip_reason
            return
        if not cfg.auto_calendars:
            s.trip_reason = "deaktiviert (keine Kalender konfiguriert)"
            s.uc_status["uc2"] = "aktiv"
            s.uc_reason["uc2"] = s.trip_reason
            return

        events = await self._fetch_calendar_events(cfg.auto_calendars, cfg.lookahead_hours)
        if events is None:
            # Kalender nicht erreichbar — bestehenden Plan unangetastet lassen
            s.trip_reason = "Kalender nicht abrufbar — Plan bleibt unverändert"
            s.uc_status["uc2"] = "fehler"
            s.uc_reason["uc2"] = s.trip_reason
            return
        # Sauna-Termine stehen auch in Bärchen — keine Fahrt, auch wenn das
        # iPhone ihnen die Hausadresse als Ort mitgibt.
        events = [ev for ev in events if not ist_sauna_termin(ev, SAUNA_STICHWORT)]

        candidates = await self._evaluate_trip_candidates(cfg, events, now)
        await self._cleanup_stale_trip_plan(
            events, now, actions, cfg.evcc_vehicle_name,
        )
        s.trips = [
            {
                "titel": c.title,
                "start": c.start.isoformat(),
                "ort": c.location,
                "kalender": c.calendar,
                "distanz_km": round(c.distance_km, 1),
                "fahrzeit_min": c.travel_minutes,
                "abfahrt": c.departure(EVCC_PLAN_BUFFER_MINUTES).isoformat(),
                "benoetigter_soc": c.required_soc,
                "gedeckt": c.satisfied_by(s.car_soc),
            }
            for c in candidates
        ]
        if not candidates:
            s.trip_reason = "kein relevanter Termin in Sicht"
            await self._run_baseline_plan(s, cfg, now, actions, candidates)
            return

        binding = select_binding_trip(candidates, s.car_soc)

        # Anzeige: bindende Fahrt, sonst die nächste (dann als gedeckt gemeldet)
        shown = binding.deadline_trip if binding else candidates[0]
        s.trip_title = shown.title
        s.trip_location = shown.location
        s.trip_start = shown.start
        s.trip_calendar = shown.calendar
        s.trip_distance_km = shown.distance_km
        s.trip_required_soc = binding.required_soc if binding else shown.required_soc

        if binding is None:
            s.trip_reason = (f"SOC {s.car_soc:.0f}% ≥ benötigt {shown.required_soc}% "
                             f"({shown.title}, {shown.distance_km:.0f} km)")
            await self._run_baseline_plan(s, cfg, now, actions, candidates)
            return

        required_soc = binding.required_soc
        trip = binding.deadline_trip
        # Ziel kann von einer späteren, größeren Fahrt kommen — im Text zeigen
        driver_note = (
            "" if binding.soc_driver is trip
            else f", Ziel von '{binding.soc_driver.title}' "
                 f"({binding.soc_driver.start.strftime('%d.%m %H:%M')})"
        )

        # Plan nur einmal pro (Termin, Ziel) setzen. Ziel gehört in den Key:
        # taucht eine größere Fahrt auf, muss der Plan neu gesetzt werden.
        plan_key = f"{trip.uid}:{required_soc}"

        # Ladeziel ist die ABFAHRT, nicht der Termin-Beginn: bei 71 min Anfahrt
        # wäre ein auf den Beginn gerechneter Plan erst fertig, wenn man längst
        # unterwegs ist.
        departure = trip.departure(EVCC_PLAN_BUFFER_MINUTES)
        s.trip_departure = departure
        s.trip_travel_minutes = trip.travel_minutes

        # Lade-Zeitfenster berechnen — UC6 braucht `latest_feasible` für die
        # Frage, ob der Plan zeitlich noch durchkommt. Die Anstecken-Erinnerung
        # läuft seit v0.19 als eigener Schritt im Tick, nicht mehr hier: sie
        # gilt auch ohne Termin.
        self._compute_charge_window(s, cfg, now, required_soc, departure)

        # Idempotenz gegen den ECHTEN evcc-Zustand, nicht gegen eigenes
        # Gedächtnis: nur wenn dort schon unser Ziel steht, ist nichts zu tun.
        # (Ein nur erinnerter Plan kann längst gelöscht worden sein.)
        plan_soc_now = self._ival(ENTITY_EVCC_PLAN_SOC)
        if plan_soc_now == required_soc and self._stored_plan_key() == plan_key:
            s.trip_plan_set = True
            s.trip_reason = (f"Plan aktiv: {required_soc}% bis "
                             f"{departure.strftime('%d.%m %H:%M')} "
                             f"(Abfahrt zu {trip.title} "
                             f"{trip.start.strftime('%H:%M')}{driver_note})")
            return

        if departure <= now:
            s.trip_reason = f"Termin {trip.title} zu kurzfristig — Plan nicht mehr sinnvoll"
            return

        _LOGGER.info(
            "UC2: setze Plan für '%s' (%s) — Ziel %d%% bis %s (%.0f km, %s Termin)%s",
            trip.title, trip.location, required_soc,
            departure.strftime("%d.%m %H:%M"), trip.distance_km,
            trip.start.strftime("%d.%m %H:%M"), driver_note,
        )
        # Override-Vorprüfung getrennt vom Schreiben: geschrieben wird über die
        # evcc-API (der evcc_intg-Service ist wirkungslos, s. evcc_client.py)
        blocked = await self._trip_plan_blocked()
        if blocked:
            s.trip_reason = f"Plan nicht gesetzt — {blocked}"
            s.uc_status["uc2"] = blocked
            s.uc_reason["uc2"] = s.trip_reason
            return

        prev_plan_soc = self._state(ENTITY_EVCC_PLAN_SOC)
        if self._dry_run:
            act_desc = (f"DRY-RUN: evcc set_vehicle_plan("
                        f"{cfg.evcc_vehicle_name}, {required_soc}%, "
                        f"{departure.isoformat()})")
            _LOGGER.info("[DRY-RUN] %s", act_desc)
        else:
            fehler = await self._set_plan_bestaetigt(cfg, required_soc, departure)
            if fehler is not None:
                s.trip_reason = f"Plan nicht angekommen ({fehler})"
                s.uc_status["uc2"] = "fehler"
                s.uc_reason["uc2"] = s.trip_reason
                return
            await self._override.async_record_action(
                "uc2", ENTITY_EVCC_PLAN_SOC, required_soc, prev_value=prev_plan_soc,
                confirmed=True,
            )
            act_desc = (f"evcc-Fahrplan {required_soc}% bis "
                        f"{departure.strftime('%d.%m %H:%M')}")
        actions.append(act_desc)
        s.trip_plan_set = True
        s.trip_reason = (f"Plan gesetzt: {required_soc}% bis "
                         f"{departure.strftime('%d.%m %H:%M')} "
                         f"({trip.title}, {trip.distance_km:.0f} km{driver_note})")
        s.uc_reason["uc2"] = s.trip_reason
        await self._store_plan(plan_key, trip, required_soc, departure)

    def _evcc_plan(self) -> tuple[int, datetime | None]:
        """Der in evcc hinterlegte Fahrplan: (Ziel-SOC, Zielzeit lokal)."""
        plan_time = self._dtval(ENTITY_EVCC_VEHICLE_PLAN_TIME)
        return (
            self._ival(ENTITY_EVCC_VEHICLE_PLAN_SOC),
            dt_util.as_local(plan_time) if plan_time else None,
        )

    def _foreign_plan(self) -> str | None:
        """Beschreibung eines Plans in evcc, den Wattson nicht gesetzt hat."""
        plan_soc, plan_time = self._evcc_plan()
        return foreign_plan_note(
            plan_soc=plan_soc, plan_time=plan_time, stored=self._stored_plan(),
            now=dt_util.now(),
        )

    async def _trip_plan_blocked(self) -> str | None:
        """Grund, warum UC2 den Fahrplan gerade NICHT schreiben darf.

        Entspricht der Vorprüfung aus `_try_act`; UC2 braucht sie getrennt,
        weil geschrieben wird über die evcc-API statt über einen HA-Service.
        Erkennt insbesondere einen von Hand gelöschten Plan als User-Override.

        Seit v0.20.10 steht davor die Frage, wem der Plan in evcc überhaupt
        gehört. Der Override-Cooldown ist eine Frist, der fremde Plan ein
        Zustand — und nur der Zustand endet, wenn der Plan endet.
        """
        if (fremd := self._foreign_plan()) is not None:
            return f"fremder Plan in evcc ({fremd})"

        if self._override.in_cooldown("uc2"):
            remaining = self._override.cooldown_remaining_minutes("uc2")
            return f"user-override ({remaining}min Rest)"

        current = self._state(ENTITY_EVCC_PLAN_SOC)
        verdict = await self._override.async_check_action(
            ENTITY_EVCC_PLAN_SOC, current,
            user_touch_at=self._user_touch_at(ENTITY_EVCC_PLAN_SOC), uc_id="uc2",
        )
        if verdict == "override":
            # Zielzeit des fremden Plans hält den Cooldown, falls sie über
            # Mitternacht hinausreicht.
            _, plan_time = self._evcc_plan()
            await self._override.async_record_override(
                "uc2", ENTITY_EVCC_PLAN_SOC, current, hold_until=plan_time,
            )
            remaining = self._override.cooldown_remaining_minutes("uc2")
            return f"user-override neu erkannt ({remaining}min Rest)"
        return None

    def _fixed_departures(self) -> list[datetime]:
        """Feste Abfahrten aus FIXED_DEPARTURE_ENTITIES (Timestamp-Sensoren).

        Fehlende oder unlesbare Sensoren liefern nichts — dann gilt die
        Standard-Zielzeit wie vor v0.20.32.
        """
        result: list[datetime] = []
        for entity_id in FIXED_DEPARTURE_ENTITIES:
            raw = self._state(entity_id)
            if raw in (None, "", "unknown", "unavailable"):
                continue
            parsed = dt_util.parse_datetime(str(raw))
            if parsed is None:
                _LOGGER.debug("UC2: %s nicht lesbar (%r)", entity_id, raw)
                continue
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
            result.append(dt_util.as_local(parsed))
        return result

    async def _run_baseline_plan(
        self, s: WattsonData, cfg: WattsonTripConfig, now: datetime,
        actions: list[str], candidates: list[TripCandidate],
    ) -> None:
        """Grundplan ohne Termin: bis BASELINE_READY_HOUR mindestens BASELINE_SOC.

        Ohne Kalendertermin gab es bisher gar keinen Fahrplan. Dann hing alles
        an der Preisschwelle, und nichts garantierte einen Ladezustand — das
        Auto konnte bei 26 % stehen bleiben, wenn das Billigfenster mal schmal
        war. Mit einem Grundplan hat evcc immer etwas zu optimieren und wählt
        Leistung und Slots selbst; die Schwelle ist dann nur noch Zugabe.

        Seit v0.20.5 nur noch, wenn die anstehenden Fahrten NICHT gedeckt sind
        (oder der SOC unter die Reserve BASELINE_FLOOR_SOC fällt) — sonst zahlt
        der Boden Höchstpreise für Reichweite, die niemand braucht.

        Ein Termin-Fahrplan hat Vorrang: diese Methode läuft nur, wenn keiner
        gesetzt wurde.

        Im Festpreis-Zeitraum (v0.20.40) gibt es keinen Grundplan. evcc kennt
        dort nur den festen Preis und legte die Slots so spät wie möglich, nicht
        in die günstigen Börsenstunden. Ziel und Zeitpunkt bestimmt UC6
        (FESTPREIS_ZIEL_SOC, Reserve BASELINE_FLOOR_SOC).
        """
        if s.tarif == "festpreis":
            s.trip_reason = (f"{s.trip_reason} — Festpreis: kein Grundplan, "
                             f"Ziel {FESTPREIS_ZIEL_SOC}% über das Börsensignal")
            await self._clear_baseline_plan(cfg, actions, grund="Festpreis")
            return

        if s.car_soc >= BASELINE_SOC:
            s.trip_reason = (f"{s.trip_reason} — Grundplan nicht nötig "
                             f"(SOC {s.car_soc:.0f}% ≥ {BASELINE_SOC}%)")
            return

        if not baseline_plan_needed(
            car_soc=s.car_soc, candidates=candidates,
            baseline_soc=BASELINE_SOC, floor_soc=BASELINE_FLOOR_SOC,
        ):
            s.trip_reason = (
                f"{s.trip_reason} — Grundplan nicht nötig (alle "
                f"{len(candidates)} Fahrten gedeckt, SOC {s.car_soc:.0f}% "
                f"≥ Reserve {BASELINE_FLOOR_SOC}%)"
            )
            await self._clear_baseline_plan(cfg, actions, grund="Fahrten gedeckt")
            return

        ready, abfahrt = baseline_ready_time(
            now=now, ready_hour=BASELINE_READY_HOUR,
            fixed_departures=self._fixed_departures(),
            buffer_minutes=EVCC_PLAN_BUFFER_MINUTES,
        )
        grund = (f" (feste Abfahrt {abfahrt.strftime('%d.%m %H:%M')})"
                 if abfahrt else "")

        # Uhrzeit gehört in den Key: verschiebt sich die Abfahrt, muss der Plan
        # neu gesetzt werden (bis v0.20.31 nur das Datum, Zielzeit fix 12:00).
        plan_key = f"baseline:{BASELINE_SOC}:{ready.isoformat(timespec='minutes')}"
        if (self._ival(ENTITY_EVCC_PLAN_SOC) == BASELINE_SOC
                and self._stored_plan_key() == plan_key):
            s.trip_plan_set = True
            s.trip_reason = (f"Grundplan aktiv: {BASELINE_SOC}% bis "
                             f"{ready.strftime('%d.%m %H:%M')}{grund}")
            return

        blocked = await self._trip_plan_blocked()
        if blocked:
            s.trip_reason = f"Grundplan nicht gesetzt — {blocked}"
            s.uc_status["uc2"] = blocked
            s.uc_reason["uc2"] = s.trip_reason
            return

        _LOGGER.info("UC2: Grundplan %d%% bis %s (SOC %.0f%%)",
                     BASELINE_SOC, ready.strftime("%d.%m %H:%M"), s.car_soc)
        prev_plan_soc = self._state(ENTITY_EVCC_PLAN_SOC)
        if self._dry_run:
            act_desc = (f"DRY-RUN: Grundplan {BASELINE_SOC}% bis "
                        f"{ready.isoformat()}")
            _LOGGER.info("[DRY-RUN] %s", act_desc)
        else:
            fehler = await self._set_plan_bestaetigt(cfg, BASELINE_SOC, ready)
            if fehler is not None:
                s.trip_reason = f"Grundplan nicht angekommen ({fehler})"
                s.uc_status["uc2"] = "fehler"
                s.uc_reason["uc2"] = s.trip_reason
                return
            await self._override.async_record_action(
                "uc2", ENTITY_EVCC_PLAN_SOC, BASELINE_SOC,
                prev_value=prev_plan_soc, confirmed=True,
            )
            await self._override.async_set_misc(MISC_UC2_PLAN, {
                "key": plan_key,
                "uid": BASELINE_PLAN_UID,
                "titel": "Grundplan",
                "soc": BASELINE_SOC,
                "abfahrt": ready.isoformat(),
            })
            act_desc = (f"Grundplan {BASELINE_SOC}% bis "
                        f"{ready.strftime('%d.%m %H:%M')}{grund}")
        actions.append(act_desc)
        s.trip_plan_set = True
        s.trip_reason = act_desc

    async def _clear_baseline_plan(
        self, cfg: WattsonTripConfig, actions: list[str], grund: str,
    ) -> None:
        """Stehenden Grundplan aus evcc nehmen, sobald er nicht mehr nötig ist.

        Ohne das bliebe der Boden von gestern in evcc stehen und würde weiter
        auf BASELINE_SOC laden — die Deckungsprüfung wäre wirkungslos, sie
        verhindert ja nur das NEU-Setzen. Termin-Pläne bleiben unangetastet:
        gelöscht wird nur, was die Grundplan-uid trägt.
        """
        stored = self._stored_plan()
        if not stored or stored.get("uid") != BASELINE_PLAN_UID:
            return

        blocked = await self._trip_plan_blocked()
        if blocked:
            _LOGGER.debug("UC2: Grundplan bleibt stehen — %s", blocked)
            return

        # Nur löschen, wenn evcc überhaupt noch unseren Plan hält
        plan_soc = self._ival(ENTITY_EVCC_PLAN_SOC)
        if plan_soc and plan_soc == stored.get("soc"):
            _LOGGER.info(
                "UC2: %s — lösche Grundplan (%s%%)", grund, plan_soc,
            )
            if self._dry_run:
                # Gedächtnis NICHT leeren: in evcc steht der Plan ja weiterhin.
                actions.append(
                    f"DRY-RUN: evcc del_vehicle_plan({cfg.evcc_vehicle_name})"
                )
                return
            if not await self._evcc.delete_vehicle_plan(cfg.evcc_vehicle_name):
                _LOGGER.warning("UC2: Grundplan-Löschen fehlgeschlagen — Eintrag bleibt")
                return
            actions.append(f"evcc-Grundplan gelöscht ({grund})")
            await self._override.async_drop_action(ENTITY_EVCC_PLAN_SOC)
        else:
            _LOGGER.debug(
                "UC2: Grundplan nicht mehr nötig, evcc hält keinen passenden "
                "Plan (%s) — nur aufräumen", plan_soc,
            )
        await self._override.async_set_misc(MISC_UC2_PLAN, None)

    def _stored_plan(self) -> dict | None:
        """Von UC2 gesetzter Fahrplan, persistiert (übersteht HA-Restart)."""
        stored = self._override.get_misc(MISC_UC2_PLAN)
        return stored if isinstance(stored, dict) else None

    def _stored_plan_key(self) -> str | None:
        stored = self._stored_plan()
        return stored.get("key") if stored else None

    async def _store_plan(
        self, plan_key: str, trip: TripCandidate, required_soc: int, departure: datetime,
    ) -> None:
        await self._override.async_set_misc(MISC_UC2_PLAN, {
            "key": plan_key,
            "uid": trip.uid,
            "titel": trip.title,
            "soc": required_soc,
            "abfahrt": departure.isoformat(),
        })

    async def _cleanup_stale_trip_plan(
        self, events: list[dict], now: datetime, actions: list[str],
        vehicle_name: str,
    ) -> None:
        """Fahrplan löschen, dessen Termin verschwunden ist.

        Deckt abgesagte wie erledigte Termine ab. Ohne das bliebe ein Plan
        stehen, bis zufällig ein neuer ihn überschreibt — evcc würde für eine
        Fahrt laden, die niemand mehr macht.

        Grundlage sind die ROHEN Kalendertermine, nicht die geocodierten
        Kandidaten: sonst würde ein gmaps-Ausfall als „Termin weg" gelesen.
        Der Aufrufer stellt sicher, dass der Kalenderabruf geklappt hat.
        """
        stored = self._stored_plan()
        if not stored:
            return
        if not plan_is_stale(
            stored_uid=stored.get("uid"),
            event_uids=[event_key(ev, now.tzinfo) for ev in events],
            baseline_uid=BASELINE_PLAN_UID,
        ):
            return

        # Nur löschen, wenn evcc überhaupt noch unseren Plan hält
        plan_soc = self._ival(ENTITY_EVCC_PLAN_SOC)
        if plan_soc and plan_soc == stored.get("soc"):
            _LOGGER.info(
                "UC2: Termin '%s' verschwunden — lösche evcc-Fahrplan (%s%%)",
                stored.get("titel", "?"), plan_soc,
            )
            if self._dry_run:
                actions.append(f"DRY-RUN: evcc del_vehicle_plan({vehicle_name})")
            elif await self._evcc.delete_vehicle_plan(vehicle_name):
                actions.append(f"evcc-Fahrplan gelöscht ({stored.get('titel', '?')})")
                await self._override.async_drop_action(ENTITY_EVCC_PLAN_SOC)
            else:
                _LOGGER.warning("UC2: Fahrplan-Löschen fehlgeschlagen — Eintrag bleibt")
                return
        else:
            _LOGGER.debug(
                "UC2: Termin '%s' weg, evcc hält keinen passenden Plan (%s) — nur aufräumen",
                stored.get("titel", "?"), plan_soc,
            )
        await self._override.async_set_misc(MISC_UC2_PLAN, None)

    def _charge_power_kw(self) -> float:
        """Ladeleistung aus evcc-Phasen/Strom, sonst Fallback."""
        phases = self._ival(ENTITY_EVCC_PHASES)
        current = self._fval(ENTITY_EVCC_MAX_CURRENT)
        if phases >= 1 and current >= 6:
            return phases * current * 230.0 / 1000.0
        return TRIP_CHARGE_POWER_FALLBACK_KW

    def _trip_needs_forced_charging(self, s: WattsonData, now: datetime) -> bool:
        """Muss UC6 den Plan überstimmen und sofort laden (`now`)?

        Früher rein zeitlich („Abfahrt < 12 h"). Das war falsch: `now` ignoriert
        den evcc-Fahrplan und lädt preisblind. Am 25.07.2026 hätte die Regel ab
        Mitternacht gegriffen (Abfahrt 12:00, SOC 86 < Ziel 90) und die fehlenden
        2,5 kWh zu 35,6 ct gezogen, statt sie dem Plan im Billigfenster
        10:00–11:30 (18–20 ct) zu überlassen.

        Maßgeblich ist stattdessen, ob der Plan zeitlich überhaupt noch
        durchkommt: erst ab `latest_feasible` (aus `plan_charge_window`) reicht
        die verbleibende Zeit nicht mehr, und nur dann ist Vorrang für `now`
        gerechtfertigt. Fehlt die Grenze (keine Preis-/Bedarfsdaten), greift die
        alte Zeitregel als Rückfallebene.
        """
        return needs_forced_charging(
            s.trip_plan_set, s.trip_start, s.trip_plugin_latest_feasible,
            now, UC6_NOW_TRIP_URGENT_HOURS,
        )

    def _compute_charge_window(
        self,
        s: WattsonData,
        cfg: WattsonTripConfig,
        now: datetime,
        required_soc: int,
        departure: datetime,
    ) -> None:
        """Lade-Zeitfenster berechnen und auf `s` ablegen.

        Bewusst unabhängig vom Ansteckzustand: der Plug-in-Reminder braucht die
        Werte bei abgestecktem Auto, UC6 dagegen bei angestecktem (für die
        Frage, ob der evcc-Plan zeitlich noch durchkommt).
        """
        s.trip_plugin_deadline = None
        s.trip_plugin_latest_feasible = None
        s.trip_extra_cost_eur = None

        energy_kwh = (
            max(0.0, required_soc - s.car_soc) / 100.0
            * cfg.vehicle_capacity
            * TRIP_CHARGE_LOSS_FACTOR
        )
        if energy_kwh <= 0 or departure <= now:
            return
        power_kw = self._charge_power_kw()

        window = plan_charge_window(
            s.forecast_slots, now, departure, energy_kwh, power_kw,
            TRIP_REMINDER_TOLERANCE_EUR_PER_KWH,
        )
        if window is None:
            # Ohne Preisdaten bleibt die reine Machbarkeitsgrenze
            s.trip_plugin_latest_feasible = departure - timedelta(
                hours=energy_kwh / power_kw
            )
            return

        s.trip_plugin_deadline = window.price_deadline
        s.trip_plugin_latest_feasible = window.latest_feasible
        if window.latest_feasible is not None:
            worst = cost_from(
                s.forecast_slots, window.latest_feasible, departure,
                window.slots_needed, power_kw,
            )
            if worst is not None:
                s.trip_extra_cost_eur = window.extra_cost_eur(worst)

    async def _handle_plugin_reminder(
        self, s: WattsonData, now: datetime, actions: list[str]
    ) -> None:
        """Erinnern, das Auto anzustecken.

        Läuft bewusst AUSSERHALB von UC2: der Alltagsfall ist "Akku niedrig,
        Auto steht unangesteckt da" und hat mit Terminen nichts zu tun. Die
        Fahrt ist nur der Sonderfall obendrauf.

        Gesendet wird beim Heimkommen — da steht man neben dem Auto und das
        Kabel ist zwei Meter weg. Dieselbe Meldung abends auf dem Sofa wird
        weggewischt. Ausnahme ist eine Fahrt, die zeitlich zu kippen droht;
        die meldet unabhängig von der Ankunft.
        """
        cfg = self._trip_cfg
        location = self._state(ENTITY_CAR_LOCATION)
        car_home = location == "home"

        # Ankunft verfolgen: nur ein gesehener Übergang draußen -> zuhause
        # zählt. Erster Blick nach Start oder Lage unbekannt (`_state` gibt
        # dann None) ist keine Ankunft — sonst meldet jeder HA-Neustart ein
        # Heimkommen, obwohl das Auto seit Tagen dasteht.
        if location is None:
            pass
        elif car_home:
            if self._car_was_away:
                self._car_home_since = now
                self._car_was_away = False
                _LOGGER.debug("Auto zuhause seit %s", now.strftime("%H:%M"))
        else:
            self._car_was_away = True
            self._car_home_since = None
            self._plugin_reminder_sent_at = None

        if s.car_connected:
            # Steckt — löst sich damit von selbst auf, deshalb braucht die
            # Meldung auch keinen Quittungs-Button.
            self._plugin_reminder_sent_at = None
            return

        minutes_since_arrival = (
            (now - self._car_home_since).total_seconds() / 60
            if self._car_home_since else None
        )
        reminder = plugin_reminder_due(
            car_home=car_home,
            car_plugged=s.car_connected,
            car_soc=s.car_soc,
            comfort_soc=PLUGIN_COMFORT_SOC,
            trip_required_soc=s.trip_required_soc if s.trip_plan_set else None,
            trip_title=s.trip_title or "Fahrt",
            trip_at_risk=self._trip_needs_forced_charging(s, now),
            minutes_since_arrival=minutes_since_arrival,
            arrival_window_min=PLUGIN_ARRIVAL_WINDOW_MIN,
        )
        s.plugin_reminder_kind = reminder.kind if reminder else ""
        if reminder is None:
            return

        if self._plugin_reminder_sent_at is not None:
            seit = (now - self._plugin_reminder_sent_at).total_seconds() / 60
            if seit < PLUGIN_REMINDER_COOLDOWN_MIN:
                return

        if await self._send_plugin_reminder(cfg, reminder):
            self._plugin_reminder_sent_at = now
            actions.append(f"Anstecken-Erinnerung gesendet ({reminder.kind})")

    async def _send_plugin_reminder(
        self, cfg: WattsonTripConfig | None, reminder: PluginReminder
    ) -> bool:
        """An alle konfigurierten notify-Dienste schicken."""
        targets = (cfg.notify_services if cfg else None) or [NOTIFY_SERVICE]
        payload = {
            "title": f"\U0001F50C {reminder.title}",
            "message": reminder.message,
            "data": {
                # ersetzt eine ältere Meldung statt zu stapeln
                "tag": "wattson_plugin",
                "url": "/lovelace/energie",
            },
        }
        if reminder.urgent:
            payload["data"]["push"] = {"interruption-level": "time-sensitive"}
        if self._dry_run:
            _LOGGER.info("[DRY-RUN] Erinnerung an %s: %s", targets, reminder.message)
            return True
        ok = False
        for target in targets:
            service, an_entity = notify_ziel(
                target, lambda n: self.hass.services.has_service("notify", n),
            )
            if service is None:
                _LOGGER.warning("Erinnerung: kein Notify-Weg für %s gefunden", target)
                continue
            data = (
                {"entity_id": target, "title": payload["title"],
                 "message": payload["message"]}
                if an_entity else payload
            )
            try:
                await self.hass.services.async_call(
                    "notify", service, data, blocking=False,
                )
                ok = True
            except Exception as ex:  # noqa: BLE001
                _LOGGER.warning("Erinnerung an %s fehlgeschlagen: %s", target, ex)
        if ok:
            _LOGGER.info("Anstecken-Erinnerung gesendet: %s", reminder.message)
        return ok

    async def _evaluate_trip_candidates(
        self, cfg: WattsonTripConfig, events: list[dict], now: datetime
    ) -> list[TripCandidate]:
        """Alle relevanten Termine zu routbaren Trip-Kandidaten auflösen.

        Nicht routbare Orte werden übersprungen (Warnung im Log) — ein Tippfehler
        in einem Termin darf die Planung der übrigen nicht verhindern. Die Zahl
        der Geocoding-Abfragen ist gedeckelt; der gmaps-Client cacht 7 Tage, die
        Grenze schützt nur den ersten Tick nach einem Kalender-Schwall.
        """
        relevant = relevant_events(events, now, SKIP_LOCATION_KEYWORDS)
        if len(relevant) > TRIP_MAX_EVENTS_EVALUATED:
            _LOGGER.warning(
                "UC2: %d relevante Termine, werte nur die nächsten %d aus",
                len(relevant), TRIP_MAX_EVENTS_EVALUATED,
            )
            relevant = relevant[:TRIP_MAX_EVENTS_EVALUATED]

        candidates: list[TripCandidate] = []
        for ev in relevant:
            location = (ev.get("location") or "").strip()
            route = await cfg.gmaps.distance(cfg.home_address, location)
            if route is None:
                _LOGGER.warning(
                    "UC2: Distanz für '%s' (%s) nicht ermittelbar — Termin übersprungen",
                    location, ev.get("summary", "?"),
                )
                continue
            start_dt = ev["_start_dt"]
            title = ev.get("summary", "?")
            candidates.append(TripCandidate(
                title=title,
                location=location,
                calendar=ev.get("_calendar", ""),
                start=start_dt,
                distance_km=route.distance_km,
                required_soc=calculate_required_soc(
                    route.distance_km, cfg.vehicle_consumption,
                    cfg.vehicle_capacity, cfg.safety_margin,
                ),
                uid=event_key(ev, now.tzinfo),
                travel_minutes=route.duration_min,
            ))
        return candidates
