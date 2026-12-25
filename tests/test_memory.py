"""Entity tracking, event lines and the zone baseline."""

from datetime import datetime, timedelta

from agent.memory import EntityTracker, ZoneBaseline, display_name
from agent.models import Detection
from scripts.run_memory import run

START = datetime.fromisoformat("2026-12-24T12:00:00+05:30")


def seen(after=timedelta(), object_type="vehicle", zone="garage", **attrs):
    return Detection("F", START + after, object_type, attrs, "present", zone, 1.0, "rules")


def test_scripted_day():
    tracker, _ = run()
    by_name = {display_name(e.object_type, tracker.attributes[i]): e for i, e in tracker.entities.items()}
    assert len(tracker.entities) == 11 and len(tracker.events) == 20
    assert by_name["Blue Ford F150"].visits == 3
    assert by_name["Brown dog"].visits == 2
    assert by_name["Grey sedan"].visits == 1 and 44 <= by_name["Grey sedan"].total_dwell_s / 60 <= 46
    assert by_name["Person in dark hoodie"].visits == 1
    assert by_name["Person in black jacket, grey backpack"].zones == ["perimeter_fence", "warehouse_door"]
    lines = [event.text for event in tracker.events]
    assert "Blue Ford F150 spotted at main gate, 08:15." in lines
    assert "Blue Ford F150 seen again at main gate, 17:40 (visit 2 today)." in lines


def test_visit_gap_and_day_boundary():
    tracker, minutes = EntityTracker(), timedelta(minutes=1)
    truck = dict(colour="blue")
    assert tracker.observe(seen(**truck)).visits == 1
    assert tracker.observe(seen(20 * minutes, **truck)).visits == 1
    assert tracker.observe(seen(40 * minutes + timedelta(seconds=1), **truck)).visits == 2
    assert tracker.observe(seen(timedelta(days=1), **truck)).entity_id == "E002"


def test_unknown_clothing_only_matches_recent_people():
    tracker = EntityTracker()
    courier = tracker.observe(seen(object_type="person"))
    later = tracker.observe(seen(timedelta(hours=1), object_type="person", clothing="dark hoodie"))
    assert courier.entity_id != later.entity_id
    assert tracker.observe(seen(timedelta(hours=2), object_type="person")).entity_id == "E003"


def test_baseline_uses_past_days_and_today_never_overrides_it():
    baseline = ZoneBaseline()
    assert not baseline.is_unusual("main_gate", 8, "vehicle")
    assert not baseline.is_unusual("main_gate", 18, "vehicle")
    for zone, hour, kind in [("main_gate", 3, "vehicle"), ("main_gate", 23, "person"),
                             ("main_gate", 0, "person"), ("driveway", 13, "vehicle")]:
        assert baseline.is_unusual(zone, hour, kind), (zone, hour, kind)
    day = START.date()
    assert baseline.is_new_today("garage", "vehicle", day)
    baseline.observe(seen())
    assert not baseline.is_new_today("garage", "vehicle", day)
    assert baseline.is_unusual("garage", 12, "vehicle")
