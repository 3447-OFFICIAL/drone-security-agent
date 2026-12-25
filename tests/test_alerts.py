"""Alerts for the scripted day must match data/SCENARIOS.md, in both modes."""

from copy import deepcopy
from datetime import datetime, timedelta

from agent.memory import EntityTracker
from agent.models import Detection
from agent.risk import AlertBook, merge_incidents, score
from agent.rules import Hit, RuleEngine, load_config
from scripts.run_alerts import run

SEPARATE = [
    ("11:01", "package_delivery", "low"),
    ("13:50", "long_parking", "medium"),
    ("15:00", "high_wind", "high"),
    ("17:40", "repeat_visitor", "low"),
    ("18:57", "low_battery", "high"),
    ("23:58", "night_person", "high"),
    ("23:58", "loitering", "high"),
    ("02:30", "night_person", "critical"),
    ("02:30", "perimeter_breach", "critical"),
    ("02:33", "intrusion_path", "critical"),
    ("03:10", "repeat_visitor", "low"),
    ("03:10", "unknown_night_vehicle", "medium"),
]
MERGED = [
    ("11:01", "package_delivery", "low"),
    ("13:50", "long_parking", "medium"),
    ("15:00", "high_wind", "high"),
    ("17:40", "repeat_visitor", "low"),
    ("18:57", "low_battery", "high"),
    ("23:58", "night_person", "high"),
    ("02:30", "perimeter_breach", "critical"),
    ("03:10", "unknown_night_vehicle", "medium"),
]


def rows(alerts):
    return sorted((f"{a.ts_start:%H:%M}", a.rule, a.severity) for a in alerts)


def test_scripted_day_both_modes():
    alerts, tracker = run()
    assert rows(alerts) == sorted(SEPARATE)
    assert rows(run(merge=True)[0]) == sorted(MERGED)
    assert all(tracker.entities[a.entity_id].object_type != "animal" for a in alerts if a.entity_id)
    loiter = next(a for a in alerts if a.rule == "loitering")
    assert len(loiter.frame_ids) == 4


def test_merge_leaves_input_unchanged():
    alerts, _ = run()
    before = deepcopy(alerts)
    merge_incidents(alerts, timedelta(minutes=10))
    assert alerts == before


def test_unknown_vehicle_at_night_is_high():
    config, tracker = load_config(), EntityTracker()
    ts = datetime.fromisoformat("2026-12-25T01:00:00+05:30")
    d = Detection("F", ts, "vehicle", {"colour": "red"}, "present", "main_gate", 1.0, "rules")
    hits = RuleEngine(config).check(d, tracker.observe(d), tracker, [])
    assert [(h.rule, score(h, config)[1]) for h in hits] == [("unknown_night_vehicle", "high")]


def test_dedupe_window_is_inclusive_at_ten_minutes():
    book = AlertBook(load_config())
    start = datetime.fromisoformat("2026-12-24T12:00:00+05:30")
    for offset in (timedelta(), timedelta(minutes=10), timedelta(minutes=20, seconds=1)):
        book.add(Hit("night_person", "high", start + offset, "garage", "m", "r", ["F"], entity_id="E1"))
    assert len(book.alerts) == 2
