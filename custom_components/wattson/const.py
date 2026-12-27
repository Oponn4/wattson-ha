from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

DOMAIN = "wattson"
SCAN_INTERVAL_SECONDS = 300
# Obergrenze für einen einzelnen blockierenden Service-Call aus `_try_act`.
WRITE_CALL_TIMEOUT_S = 30

# T300 Solltemperaturen
T300_TEMP_CHEAP   = 55.0
T300_TEMP_NORMAL  = 52.0
T300_TEMP_TEUER   = 45.0
T300_TEMP_MIN     = 45.0  # Unter dieser Temperatur immer heizen

# PV-Überschuss Schwellwerte für E-Heizstab
PV_SURPLUS_ON  = 1700  # W
PV_SURPLUS_OFF = 1600  # W

# E-Heizstab Vorbedingungen (Welle 4)
BATTERY_FULL     = 95   # % SOC ab dem Heizstab überhaupt erlaubt ist
BATTERY_NOT_FULL = 90   # % SOC unter dem Heizstab abschaltet
T300_TANK_MAX    = 60.0 # °C über dem Heizstab nicht weiter heizt

# Heizstab-Failsafe (v0.18.8): länger als so viele Stunden kontinuierlich an
# → Zwangsabschaltung am Override-System vorbei + Push. Normalbetrieb sind
# Zyklen von 10–40 min (PV) bzw. EMHASS-Blöcke von 1–2 h; ein Legionellen-Lauf
# (52 → 60 °C) braucht ~1–1.5 h. Alles legitim liegt klar unter 4 h.
HEIZSTAB_MAX_CONTINUOUS_H = 4.0
HEIZSTAB_FAILSAFE_NOTIFY_COOLDOWN_MIN = 60  # Push max 1/h falls Off-Write verpufft

# Legionellen-Aufheizung im Urlaub (v0.18.8): T300 hat KEIN eigenes
# Legionellen-Programm; im Normalbetrieb sorgt Warmwasserzapfung + PV-Fenster
# für Durchsatz, im Urlaub steht das Wasser. Alle N Tage im günstigen Fenster
# (cheapest_4h oder PV-Überschuss) per Heizstab auf Zieltemperatur.
# 7 Tage / 60 °C = übliche Praxis für EFH-Kleinanlagen (DVGW W551-Umfeld).
LEGIONELLA_INTERVAL_DAYS = 7
# v0.18.11: Echte Desinfektion wie die alte Geräte-Legionellenfunktion —
# Christian: 65°C reicht (Abtötung in ~2 min; alte Funktion fuhr 70).
# Ablauf: Boost-Ziel (Reg 2003) für den Lauf auf LEGIONELLA_BOOST_TEMP_C
# heben, Boost (Reg 2001) an, Abschluss bei T21 ≥ TARGET (knapp unter dem
# Boost-Ziel, sonst wird der Lauf nie fertig), danach Reg 2003 restaurieren.
# Boost hat ~3–5 K Einschalt-Hysterese unterm Ziel (Feldtest 7.7.: Ziel 59 /
# Tank 56.9 → keine Reaktion; Ziel 65 → Stab an) — beim echten Lauf startet
# der Tank bei ~52 (WP-Soll), Hysterese also nie ein Problem.
# NIE Betriebsart LF1/LF2 (Reg 2002) verwenden: Legacy-Modi, neue App kennt
# sie nicht (zeigt „Warmwasser aus") und der Modus legt Warmwasser still.
LEGIONELLA_BOOST_TEMP_C  = 65.0
LEGIONELLA_TARGET_C      = 64.5
# Stab schafft real ~1.7 K/h auf T21-Mitte; 52→65 mit WP-Anteil ≈ 6–8h.
LEGIONELLA_MAX_RUNTIME_H = 12.0
# PV-Start nur vormittags/früher Nachmittag — der lange Lauf soll in Sonne
# und Billigfenster liegen, nicht in den Abendpeak laufen.
LEGIONELLA_PV_START_BEFORE_H = 13
# v0.18.10: 3-Stufen-Start-Eskalation (Dunkelflauten-Hedge, PV = inverser
# Flauten-Melder — Mehrtages-Preisforecast gibt es nicht):
#   ≥ EARLY_PV_DAYS:        PV-Überschuss → vorziehen (Sonnentag mitnehmen)
#   ≥ INTERVAL+GRACE_DAYS:  cheapest_4h, aber nur wenn price_level nicht
#                           expensive (Tibber-Level ist relativ → saisonfest)
#   ≥ HARD_DAYS:            cheapest_4h bedingungslos (Hygiene > Preis)
LEGIONELLA_EARLY_PV_DAYS = 5
LEGIONELLA_PV_GRACE_DAYS = 2
LEGIONELLA_HARD_DAYS     = 12

# Auto
SOC_WARNUNG  = 20  # % → Push-Notification
SOC_VORLADEN = 80  # % → Ziel bei langem Kalendertermin
SOC_TARGET   = 80  # % → unter diesem SOC wird in günstigste 4h forciert

# Tibber Preis-Level (Fallback wenn kein Forecast verfügbar)
CHEAP_LEVELS = ("very_cheap", "cheap")

# HA Entity IDs
ENTITY_PROXON_ABLUFT      = "sensor.proxon_fwt_temperatur_t07_abluft"
ENTITY_PROXON_ZULUFT      = "sensor.proxon_fwt_temperatur_t01_zuluft"
ENTITY_PROXON_COOL_ENABLE = "switch.proxon_fwt_kuhlung"
ENTITY_COOL_SNOOZE        = "input_datetime.wattson_kuhlung_snooze_bis" # UC12 Reminder-Snooze (von Action-Automation gesetzt)

# UC11 — Klimaanlagen OG (Office + Schlafzimmer)
ENTITY_KLIMA_OFFICE         = "climate.klimaanlage_office_air_conditioner"
ENTITY_KLIMA_SCHLAFZIMMER   = "climate.klimaanlage_schlafzimmer_air_conditioner"
ENTITY_PROXON_CLIMATE_OFFICE        = "climate.proxon_fwt_office"
ENTITY_PROXON_CLIMATE_SCHLAFZIMMER  = "climate.proxon_fwt_schlafen"
ENTITY_URLAUB_MODE          = "input_boolean.urlaubsmodus"
ENTITY_FRISCHLUFT           = "sensor.proxon_fwt_temperatur_t03_frischluft"
# Tages-Höchsttemperatur für UC11 Pre-Cool und UC12. Bis v0.20.22 stand hier
# `weather.forecast_home` — die Entity gibt es nicht, und das `forecast`-Attribut
# hat HA 2024.3 ohnehin abgeschafft. Wattson rechnete monatelang stumm mit dem
# Default 20,0 °C. Gelesen wird jetzt per `weather.get_forecasts` (daily).
ENTITY_WEATHER_FORECAST     = "weather.gerdihome"
FORECAST_REFRESH_MIN        = 60     # min — so oft wird die Tagesvorhersage neu geholt
ENTITY_PERSON_CHRISTIAN     = "person.christian"
ENTITY_PERSON_SONJA         = "person.sonja"
ENTITY_PRICE          = "sensor.electricity_price_haus"   # state in EUR/kWh
ENTITY_PRICE_RANKING  = "sensor.electricity_price_haus"   # attr: intraday_price_ranking (float 0.0-1.0)
ENTITY_PRICE_LEVEL    = "sensor.haus_current_hour_price_level"

# Festpreis-Zeitraum (Winter 2026/27, Naturwerke flex). In [AB, BIS) kostet
# jede kWh gleich viel; Tibber liefert keine Preise mehr. Wattson richtet
# Lasten dann am Börsenpreis (Nord Pool, Gebiet GER = DE-LU) aus und lädt den
# Akku nicht aus dem Netz (UC14 aus). Details: preisquelle.py.
# Vorher/nachher: Tibber wie bisher; liefert Tibber nichts, springt Nord Pool ein.
TARIF_FEST_AB:  datetime | None = datetime(2026, 12, 18, tzinfo=ZoneInfo("Europe/Berlin"))
TARIF_FEST_BIS: datetime | None = datetime(2027, 4, 1, tzinfo=ZoneInfo("Europe/Berlin"))
TARIF_FEST_EUR_KWH = 0.3591        # Arbeitspreis brutto laut Bestellung 03.12.2026
NORDPOOL_AREA      = "GER"
ENTITY_PV_SURPLUS     = "sensor.pv_uberschuss_der_letzen_15_minuten"
ENTITY_T300_TANK      = "sensor.proxon_t300_temperatur_t21_behalter_mitte"
# ⚠️ Entity-IDs mit `hwr_`-Präfix (Bereichsname). Bis v0.20.10 standen hier die
# Namen ohne Präfix — beide existierten nicht, `_fval` lieferte still den
# Default und `_try_act` schrieb ins Leere. Der T300-Sollwert stand deshalb
# 14 Tage konstant auf 52,0, während UC4a „günstigste 2h → 55" meldete.
ENTITY_T300_SOLL      = "number.hwr_proxon_t300_target_temperature"
# Der Sollwert, mit dem der T300 gerade *arbeitet* (Rücklesewert, v0.20.11).
# Entscheidet, ob die Heizstab-Freigabe überhaupt etwas bewirken kann.
ENTITY_T300_SETPOINT  = "sensor.proxon_t300_aktueller_sollwert"
ENTITY_T300_HEIZSTAB  = "switch.proxon_t300_e_heizstab"
# Boost-Zieltemperatur (Reg 2003) — wird für Legionellen-Läufe temporär auf
# LEGIONELLA_BOOST_TEMP_C gehoben und danach restauriert
ENTITY_T300_BOOST_TEMP = "number.hwr_proxon_t300_electric_heater_temperature"
ENTITY_EVCC_MODE      = "select.evcc_auto_mode"
ENTITY_EVCC_CONNECTED = "binary_sensor.evcc_auto_connected"
ENTITY_EVCC_PHASES      = "sensor.evcc_auto_phases_active"
ENTITY_EVCC_MAX_CURRENT = "select.evcc_auto_max_current"
# Ist-Zustand des evcc-Fahrplans — Wahrheitsquelle statt eigenem Gedächtnis
ENTITY_EVCC_PLAN_SOC    = "sensor.evcc_auto_effective_plan_soc"
# Der in evcc *hinterlegte* Fahrplan (v0.20.10). Nicht dasselbe wie der
# effektive: der steht auf 0, sobald evcc gerade nicht nach Plan lädt — ein
# hinterlegter Plan existiert trotzdem weiter. Für die Frage „hält evcc einen
# fremden Plan?" zählt der hinterlegte.
ENTITY_EVCC_VEHICLE_PLAN_SOC  = "sensor.evcc_auto_vehicle_plans_soc"
ENTITY_EVCC_VEHICLE_PLAN_TIME = "sensor.evcc_auto_vehicle_plans_time"
ENTITY_EVCC_LIMIT_SOC   = "sensor.evcc_auto_effective_limit_soc"
ENTITY_EVCC_PLAN_TIME   = "sensor.evcc_auto_effective_plan_time"
ENTITY_EVCC_SOC       = "sensor.evcc_auto_vehicle_soc"
# SOC direkt vom Auto (ora2mqtt). evcc fragt das Fahrzeug nur am Ladepunkt ab
# und meldet nach dem Abstecken erst den alten Wert, dann 0 — unangesteckt
# ist also nur diese Quelle brauchbar.
ENTITY_CAR_SOC        = "sensor.gwm_ora_03_soc"
ENTITY_EVCC_RANGE     = "sensor.evcc_auto_vehicle_range"
# Wer gerade die Hausbatterie steuert. Mit batteryDischargeControl sperrt evcc
# beim Laden die Entladung ("lock discharge") und setzt danach ("normal") die
# Grenze auf das Hardware-Maximum zurück. UC10 muss das von einem Hand-Eingriff
# unterscheiden (v0.20.25).
ENTITY_EVCC_BATTERY_MODE = "sensor.evcc_battery_mode_value"
# Lädt das Auto gerade? Ab v0.20.25 sperrt UC10 dann selbst die Entladung, evcc
# fasst die Batterie nicht mehr an (batteryDischargeControl=false). Ein Wechsel
# löst sofort einen Tick aus, nicht erst nach SCAN_INTERVAL_SECONDS.
ENTITY_EVCC_CHARGING = "binary_sensor.evcc_auto_charging"
ENTITY_BATTERY_SOC    = "sensor.s10e_state_of_charge"   # % via e3dc_rscp
ENTITY_PV_POWER       = "sensor.s10e_solar_production"   # kW via e3dc_rscp
ENTITY_SLEEP          = "input_boolean.sleepmode_helper"

# EMHASS Sensors (publishes alle 5min via cron)
ENTITY_EMHASS_OPTIM_STATUS    = "sensor.optim_status"
ENTITY_EMHASS_P_BATT_FORECAST = "sensor.p_batt_forecast"     # W, positiv=Entladung
ENTITY_EMHASS_P_DEFERRABLE0   = "sensor.p_deferrable0"       # W, T300-Heizstab Plan
ENTITY_EMHASS_P_DEFERRABLE1   = "sensor.p_deferrable1"       # W, Sauna (fest, aus sensor.wattson_sauna_plan)
ENTITY_EMHASS_SOC_FORECAST    = "sensor.soc_batt_forecast"   # % (auch 24h-Plan im Attribut)

EMHASS_OPTIM_OK            = "Optimal"
EMHASS_BATT_DISCHARGE_MIN_W = 100   # > 100W = "darf entladen", sonst sperren
EMHASS_DEFERRABLE_ON_MIN_W  = 500   # > 500W = "Heizstab/Wallbox sollte laufen"
EMHASS_MAX_PLAN_AGE_H      = 2      # Plan älter als 2h → unavailable + notify

# Sauna-Plan (v0.20.26, sauna.py): Wattson meldet das Fenster als
# sensor.wattson_sauna_plan, optimize.sh gibt es EMHASS als deferrable1 mit
# festem Zeitfenster. Messwerte 3.–18.10.2026 aus sensor.sauna_power.
ENTITY_SAUNA_STATUS        = "input_select.sauna_status"   # idle/vorheizen/warm, automation.sauna_steuerung
SAUNA_CALENDARS            = ["calendar.barchen"]
SAUNA_STICHWORT            = "sauna"   # im Termintitel
SAUNA_LOOKAHEAD_H          = 24        # = EMHASS-Horizont
# Kalenderabruf (v0.20.28): iCloud-CalDAV drosselt, s. kalender.py. Spontane
# Sauna-Termine entstehen typischerweise am Nachmittag, sonst reicht stündlich.
SAUNA_KALENDER_INTERVALL_MIN       = 60
SAUNA_KALENDER_INTERVALL_ABEND_MIN = 20
SAUNA_KALENDER_ABEND_H             = (15, 20)   # [von, bis) Ortszeit
SAUNA_AUFHEIZ_KW           = 9.0       # gemessen 9,07 kW Volllast
SAUNA_HALTEN_KW            = 3.6       # Mittel nach dem Aufheizen, Leute drin
SAUNA_AUFHEIZ_DAUER_MIN    = 35        # gemessen 27–36 min Volllast
SAUNA_AUFHEIZ_VORLAUF_MIN  = 40        # so früh vor Termin-Beginn einschalten
SAUNA_NUTZ_MIN             = 120       # Standard ohne Termin (gemessen 1:45–2:00)
SAUNA_NACHLAUF_MIN         = 30        # läuft sie noch, plant der Plan mindestens so weit
SAUNA_VERFALL_MIN          = 20        # Termin ohne Einschalten verfällt nach Beginn + X

# UC6 Hysterese: nach Mode-Switch mindestens N Minuten halten — verhindert 5-min-Oszillation
UC6_MODE_HOLD_MINUTES = 10  # v0.17.1: gesenkt von 15 — Confirmation übernimmt Anti-Jitter

# UC6 3-Level-Mode (v0.17.1) — 3-phasig fest + 5.2 kWp PV:
# pv-Mode lädt selten autonom (Min 4.14 kW Überschuss nötig), Default ist deshalb
# minpv für "günstig laden auch ohne Vollüberschuss", now nur bei echtem Notfall.
UC6_NOW_SOC_THRESHOLD_PCT     = 50     # SOC < X% + Trip-Termin → now
UC6_NOW_TRIP_URGENT_HOURS     = 12     # Trip in < X h → now
# Ab so viel PV-Überschuss gilt "die Sonne scheint".
#
# War in v0.19.0 auf 4200 (= 3-phasiges Wallbox-Minimum 3×230×6 A). Das war ein
# Denkfehler: diese Schwelle gehört zum `pv`-Modus, wo NUR Überschuss fließen
# soll. In `minpv` ist der Netzanteil Absicht — "Minimum plus PV". Bei 5,2 kWp
# wurde 4200 W in 30 Tagen genau einmal erreicht (Spitze 4233 W, drei Stunden
# über 4000), der cheap-Zweig war damit toter Code.
UC6_SUN_SURPLUS_MIN_W         = 1700  # = PV_SURPLUS_ON, Haus-Definition von "Sonne"

# ── v0.20: Schwelle rechnen statt setzen ─────────────────────────────────────
# Einspeisevergütung. Darunter ist Netzstrom billiger als die eigene Sonne, dann
# wird mit voller Leistung geladen. Vertragswert, altert nicht. Greift selten:
# 2026 nur April und Mai (Negativpreise), Jan–Jul-Minima sonst 11,7–18,0 ct.
EEG_VERGUETUNG_CT             = 11.1
# Ladeleistung der Wallbox für die Bedarfsrechnung (3-phasig, 16 A).
WALLBOX_POWER_KW              = 11.0
# Horizont für die Bedarfsschwelle, wenn kein Termin die Grenze setzt.
CHARGE_THRESHOLD_HORIZON_H    = 24
# Totband um die Bedarfsschwelle (v0.20.2). Die Schwelle wird jeden Tick neu
# gerechnet und wandert dabei: der 24-h-Fensterrand schiebt sich weiter und
# `needed_slots` springt in ganzen Schritten durch das sortierte Preisarray.
# Liegt der Preis dicht daneben, kippt jede Mini-Verschiebung die Entscheidung.
# Am 28.07.2026 gemessen: 17,9 ct gegen eine Schwelle von 18,0 ct, minpv→pv→minpv
# innerhalb von 35 Minuten. Hold-Zeit und Downshift-Confirmation begrenzen nur
# die Rate, sie verhindern das Kippen nicht — das tut erst ein Totband.
CHARGE_THRESHOLD_HYSTERESE_CT = 0.5

# ── v0.20: Grundplan ─────────────────────────────────────────────────────────
# Ohne Kalendertermin gab es bisher gar keinen Fahrplan — dann hing alles an
# Schwellen und nichts garantierte einen Ziel-SOC. Der Grundplan sorgt dafür,
# dass evcc immer etwas zu optimieren hat: bis BASELINE_READY_HOUR mindestens
# BASELINE_SOC. Ein Termin-Fahrplan hat Vorrang und überschreibt ihn.
BASELINE_SOC                  = 50
# War 7. Am 06.09.2026 hat der Grundplan deshalb 00:45–01:01 bei 31–33 ct
# geladen (45→50 %) — das einzige Fenster vor der Deadline, während der
# tatsächliche PV-getriebene Preisrutsch (18–27 ct) erst 08:45–09:45 kam,
# also nach 07:00 lag. evcc sucht sich den günstigsten Slot innerhalb der
# Deadline selbst; mit 12 bleibt der Vormittags-Dip erreichbar.
BASELINE_READY_HOUR           = 12
# uid des Grundplans. Er stammt aus keinem Kalendertermin — die Stale-Erkennung
# in UC2 muss ihn deshalb überspringen, sonst löscht sie ihn im Tick nach dem
# Setzen wieder weg (gemessen 27.07.2026 ab 21:36: setzen/löschen im Wechsel).
BASELINE_PLAN_UID             = "baseline"
# Harte Reserve (v0.20.5). Der Grundplan war preisblind: er zog jeden Morgen auf
# BASELINE_SOC, auch wenn alle anstehenden Fahrten längst gedeckt waren. Am
# 15.08.2026 um 06:02 lud er deshalb bei 37,5 ct von 48 auf 51 % — die einzige
# Fahrt des Tages (Spieleabend, 13 km) brauchte 40 %, und das Billigfenster lag
# mittags bei 18 ct. Deckt der SOC alle Fahrten, entfällt der Grundplan; unter
# dieser Grenze bleibt er trotzdem, damit für Ungeplantes Reichweite dasteht
# (30 % ≈ 110 km beim ORA). 0 schaltet die Reserve ab.
BASELINE_FLOOR_SOC            = 30
# Festpreis-Zeitraum (v0.20.40): jede kWh kostet gleich, also lädt das Auto
# immer auf dieses Ziel. Wann, entscheidet nur das Börsensignal (netzdienlich)
# und die Sonne. Der Grundplan entfällt, unter BASELINE_FLOOR_SOC wird sofort
# geladen. Christians Vorgabe 27.12.2026: „Immer 90 %, nur die Zeiten (wenn
# sinnvoll) netzdienlich."
FESTPREIS_ZIEL_SOC            = 90
# Feste Abfahrten (v0.20.32). Timestamp-Sensoren, die die nächste regelmäßige
# Abfahrt melden — heute Sonjas Schulweg aus dem Schulkalender. Am 13.11.2026
# stand der Grundplan auf „50 % bis 12:00", evcc legte die Slots deshalb fast
# alle auf den Vormittag; um 07:12 fuhr Sonja mit 28 % los. Liegt eine feste
# Abfahrt vor BASELINE_READY_HOUR, zielt der Grundplan auf sie (minus
# EVCC_PLAN_BUFFER_MINUTES) statt auf 12:00.
FIXED_DEPARTURE_ENTITIES      = ["sensor.sonja_schulkalender_nachste_abfahrt"]

# Downshift (Richtung "weniger laden") braucht Confirmation gegen Replan-Jitter
UC6_DOWNSHIFT_CONFIRMATION_CYCLES = 2  # 2 Cycles in Folge "kein Bedarf mehr"

# UC4b Plan-aware Execution (v0.16.0) — Wattson liest EMHASS-Plan vorausschauend
# statt Live-Werte reaktiv zu folgen. Anti-Replan-Jitter durch Confirmation-Cycles.
UC4B_CONFIRMATION_CYCLES   = 2     # so viele Cycles in Folge "Plan=off" bis ausschalten
UC4B_REMINDER_COOLDOWN_MIN = 60    # Safety-Reminder: max 1/h
# Safety-Reminder nur außerhalb des günstigsten Tagesdrittels (v0.20.27).
# Tibbers Preisstufe misst gegen den Schnitt der Vortage: am 28.10.2026 stand
# sie ab 06:00 durchgehend auf expensive/very_expensive, der Heizstab-Slot um
# 12:00 (41,3 ct, Tag 38,1–59,2 ct) lag aber im günstigsten Achtel des Tages.
UC4B_REMINDER_MIN_RANKING  = 0.33

# UC4b v0.20.11 — gemessen am 19.09.2026, zwei unabhängige Befunde.
#
# 1. Der veröffentlichte EMHASS-Plan enthält den **laufenden** Slot nicht: um
#    14:58 war der erste Eintrag 15:00. `deferrable_slot_at()` liefert dann
#    None, und das galt als „Plan sagt aus" — Off-Zähler hoch, nach zwei Ticks
#    aus, an der nächsten Halbstunden-Grenze wieder an. Ergebnis: acht
#    Schaltvorgänge zwischen 13:32 und 17:22, Periode 30 min (aus bei :22/:52,
#    an bei :02/:32), während `sensor.p_deferrable0` durchgehend 1500 W meldete.
#    Fehlende Auskunft ist keine negative Auskunft.
# 2. Die Freigabe wirkt nur, solange der Tank **unter dem T300-Sollwert** liegt.
#    Am 19.09. ab 13:32 stand der Tank auf 54,8 °C bei Sollwert 52,0 —
#    `binary_sensor.proxon_t300_e_heiz_aktiv` blieb die ganze Zeit aus, und der
#    Zähler stieg in 2 h 08 nur um 0,166 kWh (Wärmepumpe, 19 min Kompressor).
#    1500 W hätten in der Einschaltzeit ~2 kWh gebraucht. Um 11:31 lief der Stab
#    dagegen sofort mit — da war der Tank unter dem Sollwert.
# Obergrenze aus der MODBUS-Liste (Dok 2300, Reg 4x2000 "Normal
# Wassertemperatur"): IST-Min 20 °C, **IST-Max 55 °C**. Höhere Werte nimmt das
# Gerät nicht an — v0.20.11 hatte hier 57 stehen und wäre beim Schreiben
# abgewiesen worden. Wer mehr Vorrat will, braucht Reg 4x2003 (E-Heiz, bis
# 70 °C) plus Freigabe — das heizt dann aber mit dem Stab (COP 1) statt mit der
# Wärmepumpe, oder die PV-Funktion (Reg 4x2010, noch nicht ausgewertet).
T300_TARGET_MAX_C          = 55.0
# Vorrats-Ziel für ein geplantes Speicherfenster. Gleich der Registergrenze und
# damit gleich T300_TEMP_CHEAP: mehr geht über diesen Weg nicht.
T300_TEMP_SPEICHER         = 55.0
UC4B_MIN_DWELL_MIN         = 15    # min — Mindestzeit im Schaltzustand (nur Plan-/Heuristik-Zweig)
# Ab wie weit unter dem E-Heiz-Ziel (Reg 2003) der Stab tatsächlich anspringt.
# Drei Messpunkte, alle bei Ziel 59 °C:
#   07.07.  T21 56,9 (2,1 K darunter) → Stab blieb aus
#   19.09.  T21 54,8 (4,2 K darunter) → Stab blieb aus, acht Freigaben lang
#   20.09.  T21 53,8 (5,2 K darunter) → Stab lief binnen 3 s, +2,5 K in 20 min
# Also liegt die Einschalt-Hysterese zwischen 4,2 und 5,2 K. Maßgeblich ist das
# E-Heiz-Ziel, NICHT der Warmwasser-Sollwert: am 19.09. lag der Tank über dem
# Sollwert (52) und am 20.09. ebenfalls (53,8) — der Unterschied war allein der
# Abstand zum E-Heiz-Ziel.
UC4B_ELEMENT_HYSTERESE_C   = 5.0

# UC14 Netzladen aus Netz (siehe project_wattson_uc14_netzladen.md)
UC14_MIN_SPREAD_CT_KWH = 11.0      # Mindest-Spread günstigster vs teuerster Slot (User-Entscheidung)
UC14_SOC_MAX_PCT       = 90        # Lade nur bis 90% — drüber ist's zu teuer für Last-Hop-Verlust
UC14_BAT_CAPACITY_KWH  = 4.6       # E3DC S10E Akku-Kapazität (siehe reference_e3dc_spec.md)
UC14_CHARGE_POWER_KW   = 1.5       # E3DC max-Charge-Power Hardware
UC14_MIN_WINDOW_MINUTES = 30       # Floor — unter 30 min lohnt Setup nicht
UC14_TOPUP_OVERHEAD_FACTOR = 1.1   # +10% Puffer für Lade-Verluste am Top
UC14_FORCE_CHARGE_W = 1500         # max_charge_power während UC14 aktiv (Hardware-Max)
# Totband um den EMHASS-Ladewunsch (v0.20.3). p_batt zappelt um die Null und
# fällt dabei auf exakt 0.00 — am 29.07.2026 zwischen 09:30 und 11:40 real
# −1500, 0.00, −414, −189, −36, 0.00, −11.89. Jeder Nulldurchgang beendete UC14,
# der nächste Tick startete es neu: fünf E3DC-Schreibvorgänge in vier Stunden,
# während der Status durchgehend "aktiv" war.
UC14_P_BATT_DEADBAND_W = 200
# Kappe gegen den Hänger: bleibt p_batt dauerhaft ≥ 0 (EMHASS publiziert nicht
# neu), käme es nie über die Bandgrenze und UC14 liefe endlos mit 1500 W aus dem
# Netz. Nach so vielen Ticks in Folge ohne Ladewunsch endet es trotzdem.
UC14_P_BATT_HOLD_CYCLES = 3

# forecast.solar (PV Forecast)
ENTITY_PV_FC_NOW       = "sensor.power_production_now"               # W
ENTITY_PV_FC_HOUR      = "sensor.energy_current_hour"                # kWh
ENTITY_PV_FC_NEXT_HOUR = "sensor.energy_next_hour"                   # kWh
ENTITY_PV_FC_REMAINING = "sensor.energy_production_today_remaining"  # kWh
ENTITY_PV_FC_TOMORROW  = "sensor.energy_production_tomorrow"         # kWh
ENTITY_PV_PEAK_TODAY   = "sensor.power_highest_peak_time_today"      # datetime
ENTITY_PV_PEAK_TOMORROW = "sensor.power_highest_peak_time_tomorrow"  # datetime

NOTIFY_SERVICE = "notify.mobile_app_ios_hw23x69q47"

# Empfänger für UC2-Erinnerungen. Konfigurierbar, damit Sonja per UI
# zugeschaltet werden kann, ohne Code anzufassen — Default nur Christian.
CONF_NOTIFY_SERVICES    = "notify_services"
DEFAULT_NOTIFY_SERVICES = [NOTIFY_SERVICE]

# Welle 7 — UC2 Kalender-Vorladen (Defaults für Config Flow)
CONF_GMAPS_KEY            = "google_maps_api_key"
CONF_HOME_ADDRESS         = "home_address"
CONF_CALENDAR_ENTITY      = "calendar_entity"      # deprecated, siehe AUTO_CALENDARS
CONF_AUTO_CALENDARS       = "auto_calendars"       # Liste der für Auto-Fahrten relevanten Kalender
CONF_VEHICLE_CONSUMPTION  = "vehicle_consumption_kwh_100km"
CONF_VEHICLE_CAPACITY     = "vehicle_capacity_kwh"
CONF_SAFETY_MARGIN        = "safety_margin_percent"
CONF_EVCC_VEHICLE_NAME    = "evcc_vehicle_name"
CONF_EVENT_LOOKAHEAD      = "event_lookahead_hours"
# Fahrpläne gehen direkt an die evcc-API — der Service der evcc_intg-
# Integration meldet Erfolg, ohne etwas zu bewirken (siehe evcc_client.py)
CONF_EVCC_URL             = "evcc_url"

DEFAULT_HOME_ADDRESS         = "Limburg an der Lahn, Germany"
DEFAULT_CALENDAR_ENTITY      = "calendar.amazone"  # deprecated
DEFAULT_AUTO_CALENDARS       = ["calendar.arbeit", "calendar.barchen"]
DEFAULT_VEHICLE_CONSUMPTION  = 20.0   # kWh/100km
DEFAULT_VEHICLE_CAPACITY     = 63.0   # kWh
DEFAULT_SAFETY_MARGIN        = 25     # % RELATIV zum Fahrstrom (v0.20.5)
# Restreserve nach der Rückkehr — der einzige noch fixe Anteil. Bis v0.20.4 war
# der GESAMTE Puffer fix (25–30 Prozentpunkte): eine 4-km-Fahrt verlangte damit
# 35 % SOC, obwohl sie 2,6 % braucht. Seither skaliert der Puffer mit der
# Strecke (Umweg, Stau, Kälte tun das auch) und nur diese kleine Reserve bleibt
# absolut, damit man nicht mit 0 % heimkommt. 0 = ganz ohne Reserve.
TRIP_ARRIVAL_RESERVE_SOC     = 5      # %
DEFAULT_EVCC_VEHICLE_NAME    = "ora"
DEFAULT_EVENT_LOOKAHEAD      = 36     # h
DEFAULT_EVCC_URL             = "http://10.42.2.203:7070"  # CT 102

# Persistenz-Key für den von UC2 gesetzten Fahrplan (übersteht HA-Restart)
MISC_UC2_PLAN = "uc2_plan"
MISC_UC1_GEWARNT = "uc1_gewarnt"  # UC1: für den aktuellen Tiefstand schon gewarnt

# Skip Locations die offensichtlich keine echte Fahrt brauchen
SKIP_LOCATION_KEYWORDS = ("microsoft teams", "teams meeting", "zoom", "https://", "http://")

# Ganztags-Events nennen keine Abfahrtszeit → diese Stunde (lokal) annehmen.
# Bewusst früh: lieber zu zeitig geladen als zur Abfahrt zu leer.
ALL_DAY_DEPARTURE_HOUR = 8

# Deckel für Geocoding-Abfragen pro Tick (gmaps cacht 7 Tage, schützt den
# ersten Tick nach einem Kalender-Schwall). Sortiert nach Startzeit — die
# zeitlich nächsten Termine gewinnen.
TRIP_MAX_EVENTS_EVALUATED = 8

# UCs, die auch im Schlafmodus laufen dürfen: rein rechnend/planend, keine
# Aktorik im Haus und keine Notification. UC2 setzt nur einen evcc-Plan —
# ohne diese Ausnahme wären nachts liegende Billigfenster unerreichbar
# (im Winter der Normalfall).
SLEEP_EXEMPT_UCS = ("uc2", "uc6")

# ── UC2 Plug-in-Reminder ──────────────────────────────────────────────
# Auslöser ist NICHT der Abstand zur Abfahrt, sondern die Schließkante des
# letzten bezahlbaren Ladefensters (siehe forecast.plan_charge_window).
# Mehrpreis pro kWh, der noch als „günstig genug" gilt
TRIP_REMINDER_TOLERANCE_EUR_PER_KWH = 0.02
# v0.19: EINE Erinnerung statt gestaffelter Preis-Eskalation.
# Das Einzige, was ein Mensch beisteuern muss, ist das Kabel — also gibt es
# auch nur eine Bitte. Gemeldet wird beim Heimkommen (da steht man neben dem
# Auto) oder wenn eine Fahrt zeitlich zu kippen droht.
ENTITY_CAR_LOCATION = "device_tracker.gwm_ora_03_location"
# Unter diesem SOC beim Heimkommen erinnern. Bewusst niedrig: eine Meldung,
# die oft kommt, wird ignoriert — und mit ihr die eine wichtige. 40 % sind
# beim ORA noch gut 120 km, für einen normalen Tag reichlich.
PLUGIN_COMFORT_SOC = 40
# So lange nach der Ankunft gilt "gerade heimgekommen"
PLUGIN_ARRIVAL_WINDOW_MIN = 20
# Nicht öfter als alle N Minuten erinnern (pro Heimaufenthalt)
PLUGIN_REMINDER_COOLDOWN_MIN = 180
# Ladeleistung für die Bedarfsrechnung (3×16 A). Fällt zurück, wenn evcc
# keine Phasen/Ströme liefert.
TRIP_CHARGE_POWER_FALLBACK_KW = 11.04
# Ladeverluste (AC→Batterie) auf den reinen SOC-Bedarf aufschlagen
TRIP_CHARGE_LOSS_FACTOR = 1.10

# Plan-Charging — Wattson setzt Plan max 1× pro Event, identifiziert via uid
# Fertigmach-Puffer VOR der Abfahrt (nicht vor dem Termin): Abfahrt ist
# Termin-Beginn minus Fahrzeit, davon nochmal diese Minuten abgezogen.
EVCC_PLAN_BUFFER_MINUTES = 30

# ── Use Cases (für Override-Manager + UI-Switches/Sensoren/Buttons) ──
# Tuple: (uc_id, slug, display_name, default_enabled)
# uc_id = interner Code-Identifier (für Override-Manager, Status-Tracking)
# slug = User-facing Entity-ID-Suffix (kebab-case-frei, snake_case)
# display = friendly_name nach "Wattson "
UC_DEFINITIONS = [
    ("uc4a", "warmwasser_soll",     "Warmwasser Solltemperatur", True),
    ("uc4b", "warmwasser_heizstab", "Warmwasser Heizstab",       True),
    ("uc6",  "eauto_modus",         "E-Auto Modus",              True),
    ("uc2",  "eauto_fahrplan",      "E-Auto Fahrplan",           True),
    ("uc10", "batterie_schoner",    "Batterie Schoner",          True),
    ("uc12", "kuhlung",             "Kühlung",                   True),
    ("uc11", "klima",               "Klimaanlagen OG",           True),
    ("uc14", "netzladen",           "Netzladen Batterie",        True),
]

# Mapping für Migration v1 → v2: alte unique_id-Suffixe → neue
UNIQUE_ID_MIGRATION_V2 = {
    "uc4a_enabled":  "warmwasser_soll_enabled",
    "uc4a_status":   "warmwasser_soll_status",
    "uc4a_resume":   "warmwasser_soll_resume",
    "uc4b_enabled":  "warmwasser_heizstab_enabled",
    "uc4b_status":   "warmwasser_heizstab_status",
    "uc4b_resume":   "warmwasser_heizstab_resume",
    "uc6_enabled":   "eauto_modus_enabled",
    "uc6_status":    "eauto_modus_status",
    "uc6_resume":    "eauto_modus_resume",
    "uc2_enabled":   "eauto_fahrplan_enabled",
    "uc2_status":    "eauto_fahrplan_status",
    "uc2_resume":    "eauto_fahrplan_resume",
    "uc10_enabled":  "batterie_schoner_enabled",
    "uc10_status":   "batterie_schoner_status",
    "uc10_resume":   "batterie_schoner_resume",
    "uc12_enabled":  "kuhlung_enabled",
    "uc12_status":   "kuhlung_status",
    "uc12_resume":   "kuhlung_resume",
    # Sensoren mit unschönen Namen
    "t300_target":   "warmwasser_ziel",
    "evcc_target":   "eauto_ziel",
    "next_trip":     "naechste_fahrt",
}

# Wirtschaftlichkeit
EEG_VERGUETUNG_EUR_KWH = 0.111  # Einspeisevergütung am Haus BGW29
MIN_SPREAD_EUR         = 0.07   # cheapest_4h vs expensive_4h muss >= 7ct sein damit UC10 lohnt
SOC_BATTERY_RESERVE    = 20     # % — unter diesem SOC keine Discharge-Sperre (Batterie eh leer)

# UC10 Phase 2: PV-Forecast-Bypass
# Wenn morgen mehr PV erwartet wird als BATTERIE_KAPAZITÄT × N, soll Discharge
# NICHT gesperrt werden — Batterie soll nachts entladen damit morgens Platz für
# PV-Aufnahme bleibt (verhindert Einspeisung @ 11.1ct statt Eigennutzung @ 30ct)
BATTERIE_KAPAZITAT_KWH = 4.6
PV_BYPASS_FACTOR       = 4.0    # pv_fc_tomorrow > 4.6 * 4.0 = 18.4 kWh → Bypass
E3DC_MAX_DISCHARGE_W   = 1500   # Hardware-Max der S10E Batterie

# UC10 vs. evcc (v0.20.25). Beobachtet 24.10.2026: evcc wechselt 16:30:15 von
# "lock discharge" auf "normal", 16:30:17 steht maxDischargePower auf 1500 W,
# der Tick um 16:34 wertete das als Hand-Eingriff und sperrte UC10 bis
# Mitternacht. Dieselbe Folge 12:15 und 12:17. Ein Wechsel des evcc-Batteriemodus
# innerhalb dieser Frist erklärt eine Rückkehr auf das Maximum.
EVCC_BATTERY_GRACE_MIN = 10
# Modi, in denen evcc die Batterie hält. "lock discharge" ist der Text der
# HA-Integration, "hold"/"charge" die Werte der evcc-API.
EVCC_BATTERY_MODES_HALTEN = frozenset({"lock discharge", "hold", "charge"})

# UC12 — Proxon Kühlung
# Trigger/Heat sind ab v0.17 *Basis*-Werte; effektiv skaliert per Outdoor-Forecast
# in coordinator._compute_cool_thresholds(). Bei outside_max == COOL_OUTSIDE_REF_C
# kommen Trigger=BASE_C bzw. Heat=HEAT_BASE_C heraus. Slope > 0 hebt beide bei
# Hitzewelle an (Komfort-Adaption); Min/Max sind harte Grenzen.
COOL_ABLUFT_TRIGGER_C      = 24.0   # °C — Basis-Kühlbedarf bei outside_max ≈ Ref
COOL_ABLUFT_HYSTERESE_C    = 1.0    # °C — Hysterese gegen Schwingen
COOL_ABLUFT_HEAT_C         = 25.5   # °C — Basis-„echte Hitze" (bricht Sleep+expensive)
COOL_OUTSIDE_REF_C         = 20.0   # °C — Außen-Forecast-Referenz
COOL_OUTSIDE_SLOPE         = 0.15   # +0.15 °C Schwelle pro 1 °C Außen-Surplus über Ref
COOL_TRIGGER_MIN_C         = 23.5
COOL_TRIGGER_MAX_C         = 25.0
COOL_HEAT_MIN_C            = 25.5
COOL_HEAT_MAX_C            = 27.0
PV_COOLING_MIN_W           = 1500   # W — ab diesem PV-Überschuss darf gekühlt werden
SMART_SPREAD_THRESHOLD_EUR = 0.15   # spread >= 15ct → UC10 gewinnt vs UC12, sonst Komfort wichtiger

# UC12 v0.20.9 — Totband am PV-Zweig + Mindest-Verweildauer.
# Am 19.09.2026 pendelte der PV-Überschuss an einem Wolkentag um die 1500 W
# (5-min-Mittel 1775/1477/1428/1327/2025 … 1557/1607/1511) und die Freigabe
# kippte zwischen 10:46 und 14:02 zehnmal im Tick-Takt. Das Band verbreitert
# nur den Ausstieg; der Einstieg bleibt bei PV_COOLING_MIN_W. Die Verweildauer
# fängt ab, was das Band nicht fängt — ein Wolkenloch größer als 250 W.
COOL_PV_HYSTERESE_W        = 250    # W — Totband am PV-Zweig
# Ab welcher Abluft der PV-Zweig überhaupt *einschalten* darf, gemessen unter
# dem Kühl-Trigger. 0,0 = erst ab dem Trigger, kein Vorkühlen (Christians
# Entscheidung 22.09.2026).
#
# Vorher gab es diese Grenze nicht: der PV-Zweig feuerte überall zwischen
# Off-Schwelle und Hitze-Schwelle. Am 22.09. um 10:28 schaltete Wattson deshalb
# bei **23,1 °C** Abluft ein — die Off-Schwelle lag bei 23,0, der Trigger bei
# 24,0. Christian schaltete um 11:38 von Hand aus: „war sinnlos an".
#
# Der Denkfehler: die Off-Schwelle ist die Grenze, unter der eine *laufende*
# Kühlung endet, nicht die, ab der eine neue beginnen darf. Hysterese heißt
# tiefer aussteigen als einsteigen — nicht tiefer einsteigen.
COOL_PV_ENTRY_DELTA_C      = 0.0
COOL_MIN_DWELL_MIN         = 20     # min — Mindestzeit im Schaltzustand (nur weiche Zweige)

# UC12 v0.20.17 — Heizbetrieb und Messausreißer. Am 11.10. (21:01) und 12.10.
# (09:12) wollte UC12 bei 4 °C draußen kühlen: die FWT heizte mit 50 °C Zuluft,
# ein ~10-min-Zyklus der Wärmepumpe (Kompressor 4000 → 5400 U/min, Zuluft
# 50 → 34 °C) trieb den Abluftfühler von 24,0 auf 26,2 °C, die Räume blieben
# bei 21–23,6 °C. Der Hitze-Zweig bricht die Expensive-Sperre und schaltete ein.
COOL_HEIZBETRIEB_DELTA_K   = 5.0    # K — Zuluft so viel wärmer als Abluft = Anlage heizt
COOL_HEAT_MIN_DAUER_MIN    = 20     # min — so lange muss die Hitze anliegen, bevor sie zählt

# UC12 v0.20.23 — Saisonsperre. Am 15.10.2026 um 15:25 hörte die FWT auf zu
# heizen (Zuluft 42 → 28 °C in einer Minute), die Sonne hatte das Haus auf
# 24,8 °C Abluft gebracht, und bei 1822 W Überschuss schaltete der PV-Zweig die
# Kühlung ein — bei 17 °C draußen. An einem kühlen Tag ist Sonnenwärme im Haus
# erwünscht. Liegt die Tagesvorhersage darunter, kühlt UC12 gar nicht — seit
# v0.20.36 auch der Hitze-Zweig nicht mehr (Kamin, 05.12.2026).
COOL_SAISON_MAX_C          = 21.0   # °C — Tages-Höchstwert darunter: keine UC12-Kühlung

# UC12 v0.17.2 — B: Humidex-Korrektur (Schwüle), C: Trend-Korrektur.
# Beide korrigieren die v0.17-Schwellen nach unten: bei Schwüle fühlt sich
# dieselbe Abluft wärmer an (Trigger früher), bei steigendem Trend kommt die
# Hitze ohnehin (Heat/Force früher). RH-Quelle: TP357 Wohnzimmer als Proxy
# (ENTITY_HUMIDITY_PROXY) bis pro-Raum-RH-Sensoren da sind.
COOL_HUMIDEX_RH_PCT        = 60.0   # % RH ab der "schwül" gilt
COOL_HUMIDEX_TRIGGER_DELTA = -0.5   # °C auf Trigger bei Schwüle
COOL_TREND_RISE_C_PER_H    = 0.3    # °C/h Abluft-Anstieg ab dem Heat sinkt
COOL_TREND_HEAT_DELTA      = -0.5   # °C auf Heat bei steigendem Trend
TREND_WINDOW_MINUTES       = 60     # Fenster für Trend-Berechnung
TREND_MIN_SPAN_MINUTES     = 20     # Mindest-Datenspanne bevor Trend gilt

# UC12 Kühl-Reminder (während User-Override): erinnert ans Ausschalten wenn
# kühl genug ODER Preis-Level ≥ expensive. Wattson schaltet NIE selbst — nur Notify.
UC12_REMINDER_COOLDOWN_MIN    = 60   # max 1 Reminder/h
UC12_HEAT_NOTIFY_COOLDOWN_MIN = 60   # max 1 Heat-Notify/h (Auto-Pfad, Force-Hitze)
UC12_EXPENSIVE_LEVELS = ("expensive", "very_expensive")  # "viel teurer"-Trigger (User-Entscheidung)

# UC11 — Klimaanlagen OG
CLIMATE_COOL_OFFSET_C      = 2.0   # Klima-Cool-Sollwert = Proxon-Heiz-Soll + diese Offset
CLIMATE_PRECOOL_OFFSET_C   = -2.0  # bei Pre-Cool: zusätzlicher Offset zum Cool-Sollwert
CLIMATE_PEAK_OFFSET_C      = 1.0   # bei Tibber-Peak: zusätzlicher Offset (höher = sparen)

# UC11 Auto-Aktion (v0.18) — pro Raum; Office hat jetzt echte RH-Sensoren
# Schlafzimmer: Advisor-Mode (Sonja leichter Schläfer — keine autonome Nacht-Aktion)
UC11_AUTO_ACTION_OFFICE    = True
UC11_AUTO_ACTION_SCHLAF    = False
UC11_NOTIFY_COOLDOWN_MIN   = 60     # max 1 Notify/h pro Raum
UC11_AUS_MIN_LAUFZEIT_MIN  = 20     # v0.20.30: so lange läuft eine von Wattson gestartete Klima mindestens
UC11_AUS_HYSTERESE_K       = 2.0    # v0.20.30: aus erst 2 K unter Einschaltschwelle (Humidex) bzw. Außengrenze
UC11_QUIET_START_H         = 22     # ab 22 Uhr keine Notifies (Schlaf)
UC11_QUIET_END_H           = 7      # bis 7 Uhr keine Notifies
HUMIDEX_WARM_THRESHOLD     = 30.0   # ab humidex 30 = "some discomfort" → Notify wenn Spread passt
HUMIDEX_UNCOMFORTABLE      = 35.0   # ab 35 = "great discomfort", Notify auch ohne Außen-Spread
HUMIDEX_INSIDE_OUTSIDE_MIN_DELTA = 3.0  # Innen muss mindestens diese °C-Humidex über Außen liegen
ENTITY_HUMIDITY_PROXY      = "sensor.tp357_27f5_humidity"  # Wohnzimmer-RH (Fallback falls OG-HT unavailable)
ENTITY_HT_OFFICE_TEMP        = "sensor.shelly_blu_h_t_ee37_temperature"
ENTITY_HT_OFFICE_HUMIDITY    = "sensor.shelly_blu_h_t_ee37_humidity"
ENTITY_HT_SCHLAFZIMMER_TEMP  = "sensor.bthome_sensor_757e_temperature"
ENTITY_HT_SCHLAFZIMMER_HUMIDITY = "sensor.bthome_sensor_757e_humidity"
ENTITY_WINDOW_OFFICE_LINKS   = "binary_sensor.office_doof_window_office_links_window"
PV_KLIMA_MIN_W             = 2000  # PV-Überschuss-Schwelle für aktives Klima-Triggern
HOT_FORECAST_THRESHOLD_C   = 30.0  # Tagesforecast > X°C → Pre-Cooling sinnvoll
OUTDOOR_WARM_MIN_C         = 24.0  # Außen > X°C → Klima cooling sinnvoll (sonst Fenster auf)
CLIMATE_TARGET_HYSTERESE_C = 0.5   # Innen muss > target + diese Diff sein für cool-Start
CLIMATE_ECO_OFFSET_C       = 2.0   # Sollwert-Bump bei Abwesenheit (sparen)
AWAY_LONG_HOURS            = 24    # Beide weg > X Stunden → wie Urlaub
