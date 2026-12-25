"""Checks that the simulated day matches data/SCENARIOS.md."""

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from agent.models import Frame, Telemetry

DATA = Path(__file__).resolve().parent.parent / "data" / "sim_day.json"
ZONES = {"main_gate", "garage", "driveway", "backyard", "perimeter_fence", "parking", "warehouse_door"}


@pytest.fixture(scope="module")
def day():
    raw = json.loads(DATA.read_text(encoding="utf-8"))
    frames = [Frame(**{**f, "ts": datetime.fromisoformat(f["ts"])}) for f in raw["frames"]]
    telemetry = [Telemetry(**{**t, "ts": datetime.fromisoformat(t["ts"])}) for t in raw["telemetry"]]
    return frames, telemetry


def clock(ts: datetime) -> str:
    return ts.strftime("%H:%M")


def test_shape(day):
    frames, telemetry = day
    assert 85 <= len(frames) <= 100
    assert len({f.frame_id for f in frames}) == len(frames)
    assert [f.ts for f in frames] == sorted(f.ts for f in frames)
    assert [t.ts for t in telemetry] == sorted(t.ts for t in telemetry)
    assert {f.camera_zone for f in frames} == ZONES
    assert {t.zone for t in telemetry} <= ZONES
    assert frames[0].ts >= telemetry[0].ts
    assert frames[-1].ts - frames[0].ts < timedelta(days=1)


def test_every_frame_has_close_telemetry_in_its_zone(day):
    frames, telemetry = day
    for frame in frames:
        nearest = min(telemetry, key=lambda t: abs(t.ts - frame.ts))
        assert abs(nearest.ts - frame.ts) <= timedelta(seconds=28)
        assert nearest.zone == frame.camera_zone, frame.frame_id


def test_wind_only_in_scripted_window(day):
    _, telemetry = day
    windy = [t for t in telemetry if t.wind_kmh >= 35]
    assert "15:00" <= clock(windy[0].ts) <= "15:01"
    assert "15:19" <= clock(windy[-1].ts) <= "15:20"
    assert all("15:00" <= clock(t.ts) <= "15:20" and t.altitude_m == 0 for t in windy)


def test_docked_drone_stays_in_dock(day):
    _, telemetry = day
    docked = [t for t in telemetry if t.altitude_m == 0]
    assert len({(t.lat, t.lon, t.heading_deg) for t in docked}) == 1
    assert all(t.altitude_m == 0 for t in telemetry if "15:00" <= clock(t.ts) < "15:20")


def test_battery_dips_once_around_19h(day):
    _, telemetry = day
    low = [i for i, t in enumerate(telemetry) if t.battery_pct <= 20]
    assert low == list(range(low[0], low[-1] + 1)), "more than one low-battery episode"
    assert "18:55" <= clock(telemetry[low[0]].ts) and clock(telemetry[low[-1]].ts) <= "19:10"
    assert min(t.battery_pct for t in telemetry) == 18


def test_scripted_vehicles(day):
    frames, _ = day
    f150 = [clock(f.ts) for f in frames if "F-150" in f.description]
    morning = [c for c in f150 if "08:00" <= c < "09:00"]
    evening = [c for c in f150 if "17:00" <= c < "19:00"]
    assert (morning[0], morning[-1]) == ("08:15", "08:50")
    assert (evening[0], evening[-1]) == ("17:40", "18:05")
    assert [c for c in f150 if c < "06:00"] == ["03:10", "03:12"]
    sedan = [clock(f.ts) for f in frames if "sedan" in f.description]
    assert (sedan[0], sedan[-1]) == ("13:10", "13:55")


def test_scripted_people(day):
    frames, _ = day
    hoodie = [f for f in frames if "hoodie" in f.description]
    assert [clock(f.ts) for f in hoodie] == ["23:58", "00:01", "00:03", "00:06"]
    assert hoodie[0].ts.date() < hoodie[-1].ts.date()
    jacket = [(clock(f.ts), f.camera_zone) for f in frames if "black jacket" in f.description]
    assert jacket == [("02:30", "perimeter_fence"), ("02:33", "warehouse_door")]
