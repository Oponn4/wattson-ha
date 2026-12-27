"""UC6: Abstecken setzt den evcc-Modus zurück, das ist kein Hand-Eingriff.

Der Fall vom 27.12.2026:

    24.12. 01:45  Wattson stellt evcc auf `now` (Record: now)
    24.12. 10:46  Auto abgesteckt, evcc setzt den Modus auf `smart` zurück
    26.12. 18:58  Auto mit 16 % angesteckt, Modus steht auf `smart`
    27.12. 02:30  Wattson will `minpv` schreiben, sieht `smart` statt `now`
                  → "user-override", UC6 bis Mitternacht gesperrt

Seit v0.20.39 verwirft der Coordinator beim abgesteckten Auto alle
Modus-Records, die vor dem Abstecken geschrieben wurden
(`async_drop_actions_before`).
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from conftest import override as override_mod

OverrideManager = override_mod.OverrideManager
UCDefinition = override_mod.UCDefinition

BERLIN = timezone(timedelta(hours=1))
MODE = "select.evcc_auto_mode"
ALWAYS = "select.evcc_auto_always_charge"
UCS = [UCDefinition("uc6", "E-Auto Modus")]


def run(coro):
    return asyncio.run(coro)


class FakeHass:
    def __init__(self, tmp_path):
        self.config = SimpleNamespace(path=lambda name: str(tmp_path / name))

    async def async_add_executor_job(self, func, *args):
        return func(*args)


@pytest.fixture
def clock(monkeypatch):
    class Clock:
        def __init__(self) -> None:
            self.now = datetime(2026, 12, 24, 1, 45, 36, tzinfo=BERLIN)

        def set(self, **kwargs) -> datetime:
            self.now = self.now.replace(**kwargs)
            return self.now

    c = Clock()
    monkeypatch.setattr(override_mod.dt_util, "now", lambda: c.now)
    return c


@pytest.fixture
def mgr(tmp_path, clock):
    return OverrideManager(FakeHass(tmp_path), UCS)


def nachtladung(mgr):
    """24.12. 01:45: Wattson schreibt `now` und `alwaysCharge=off`."""
    run(mgr.async_record_action("uc6", MODE, "now", prev_value="smart"))
    run(mgr.async_record_action("uc6", ALWAYS, "off", prev_value="off"))


def test_ohne_vergessen_phantom_override(mgr, clock):
    """Negativprobe: der alte Record führt zum Phantom-Override."""
    nachtladung(mgr)
    clock.set(day=27, hour=2, minute=30)
    assert run(mgr.async_check_action(MODE, "smart", uc_id="uc6")) == "override"


def test_abstecken_verwirft_records(mgr, clock):
    nachtladung(mgr)
    abgesteckt = clock.set(hour=10, minute=46, second=4)

    dropped = run(mgr.async_drop_actions_before([MODE, ALWAYS], abgesteckt))

    assert set(dropped) == {MODE, ALWAYS}
    clock.set(day=27, hour=2, minute=30)
    assert run(mgr.async_check_action(MODE, "smart", uc_id="uc6")) == "ok"


def test_write_nach_abstecken_bleibt(mgr, clock):
    """Was Wattson nach dem Abstecken schrieb, gilt weiter."""
    abgesteckt = clock.set(hour=10, minute=46, second=4)
    clock.set(hour=11)
    run(mgr.async_record_action("uc6", MODE, "smart", prev_value="now"))

    assert run(mgr.async_drop_actions_before([MODE], abgesteckt)) == []
    assert mgr.get_last_action(MODE).value == "smart"


def test_hand_eingriff_bleibt_erkennbar(mgr, clock):
    """Nach dem Vergessen zählt ein echter Klick (user_id) weiter."""
    nachtladung(mgr)
    abgesteckt = clock.set(hour=10, minute=46, second=4)
    run(mgr.async_drop_actions_before([MODE, ALWAYS], abgesteckt))

    klick = clock.set(day=26, hour=19)
    clock.set(day=27, hour=2, minute=30)
    verdict = run(mgr.async_check_action(
        MODE, "now", user_touch_at=klick, uc_id="uc6",
    ))
    assert verdict == "override"


def test_vergessen_ueberlebt_neustart(mgr, clock, tmp_path):
    nachtladung(mgr)
    abgesteckt = clock.set(hour=10, minute=46, second=4)
    run(mgr.async_drop_actions_before([MODE, ALWAYS], abgesteckt))

    neu = OverrideManager(FakeHass(tmp_path), UCS)
    run(neu.async_load())
    assert neu.get_last_action(MODE) is None
    assert neu.get_last_action(ALWAYS) is None
