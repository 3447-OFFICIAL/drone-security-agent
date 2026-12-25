"""Step 7 acceptance tests: the scripted day, an in-memory database and no Gemini key."""

import json
import random
from datetime import datetime, timedelta

import pytest

from agent.detector import RuleDetector
from agent.index import Index
from agent.llm import Gemini
from agent.memory import EntityTracker
from agent.models import Detection, Frame, Observation
from agent.pipeline import run, window
from agent.qa import QA
from agent.risk import AlertBook, merge_incidents
from agent.rules import Hit, load_config

START = datetime.fromisoformat("2026-12-24T06:00:00+05:30")
TABLES = ("frames", "detections", "entities", "events", "alerts", "search")


def clock(ts):
    return f"{ts:%H:%M}"


@pytest.fixture(scope="module")
def day():
    with Index(":memory:") as index:
        alerts, tracker = run(index=index)
        yield index, alerts, tracker


def rows(index):
    return {t: sorted(map(tuple, index.db.execute(f"SELECT * FROM {t}")), key=repr) for t in TABLES}


def of(alerts, rule):
    return [a for a in alerts if a.rule == rule]


def test_detection_f150_caption_variants():
    captions = ["a dark blue pickup, looks like a Ford F-150, rolling through the gate",
                "blue F150 parked", "a blue Ford pickup by the wall", "Blue F-150 reversing",
                "a blue pickup truck (Ford F-150) pulls up"]
    for text in captions:
        [d] = RuleDetector().detect(Observation(Frame("F", START, "garage", text), None))
        assert (d.object_type, d.attributes["colour"], d.attributes["make"], d.attributes["model"]) == (
            "vehicle", "blue", "Ford", "F-150"), text


def test_logging_lines(day):
    lines = [e.text for e in day[2].events]
    assert "Blue Ford F150 spotted at main gate, 08:15." in lines
    assert "Blue Ford F150 spotted at garage, 08:18." in lines
    tracker = EntityTracker()
    frame = Frame("F", START.replace(hour=8, minute=15), "garage", "a blue Ford F-150")
    for d in RuleDetector().detect(Observation(frame, None)):
        tracker.observe(d)
    assert [e.text for e in tracker.events] == ["Blue Ford F150 spotted at garage, 08:15."]


def test_memory_visits_and_quiet_dog(day):
    _, alerts, tracker = day
    truck = next(e for e in tracker.entities.values() if "F-150" in e.signature)
    assert truck.visits == 3
    assert [clock(v.start) for v in tracker.visits[truck.entity_id]] == ["08:15", "17:40", "03:10"]
    assert not [a for a in alerts if a.entity_id and tracker.entities[a.entity_id].object_type == "animal"]


def test_alerts(day):
    _, alerts, tracker = day
    [loiter] = of(alerts, "loitering")
    assert (loiter.severity, clock(loiter.ts_start)) == ("high", "23:58")
    assert [a.severity for a in of(alerts, "perimeter_breach")] == ["critical"]
    [path] = of(alerts, "intrusion_path")
    assert path.severity == "critical"
    merged = merge_incidents(alerts, timedelta(minutes=10))
    [incident] = [m for m in merged if m.entity_id == path.entity_id]
    assert incident.severity == "critical" and "intrusion_path" in incident.reasoning
    assert len(of(alerts, "low_battery")) == 1 and len(of(alerts, "high_wind")) == 1
    [parking] = of(alerts, "long_parking")
    assert tracker.entities[parking.entity_id].signature == "vehicle grey sedan"


def test_long_dedupe_keeps_one_incident_per_streak():
    """A streak's later hit can arrive over 10 minutes after the last one; it is still one incident."""
    book = AlertBook(load_config())
    for minutes in (2, 14):
        book.add(Hit("loitering", "high", START + timedelta(minutes=minutes), "garage", "m", "r", ["F"],
                     since=START, entity_id="E1"))
    assert len(book.alerts) == 1


def test_index(day):
    index = day[0]
    trucks = index.query_by_object("truck")
    captions = {f["frame_id"] for f in index.full_text("F-150")}
    assert len(trucks) == 14 and {m["frame_id"] for m in trucks} == captions
    start, end = window("23:30", "00:30")
    frames = index.query_by_time(start, end)
    assert len(frames) == 5 and all(start <= f["ts"] <= end for f in frames)
    before = rows(index)
    run(index=index)
    assert rows(index) == before


def test_qa_without_key(day, tmp_path):
    qa = QA(day[0], Gemini(key="", cache_path=tmp_path / "cache.json"))
    assert "F011" in qa.answer("When did the blue truck arrive?")
    assert "F017" in qa.answer("and when did it leave?")
    van = qa.answer("What vehicles came today?")
    assert "F025" in van and "F011" in van
    assert "F082" in qa.answer("What happened after midnight?")
    assert "F055" in qa.answer("Show all truck events")


WORDS = ["", "blue", "F-150", "person", "no", "dog", "climbing", "parked", "van", "package", "gate", '"', "'",
         "\n", "🚗", "नमस्ते", "nobody", "leaving", "hoodie", "%", ";", "DROP TABLE frames", "x" * 300]
ZONES = ["main_gate", "garage", "driveway", "backyard", "perimeter_fence", "parking", "warehouse_door", "roof"]


def random_day(path, seed=7, count=500):
    rng = random.Random(seed)
    times = sorted(START + timedelta(seconds=rng.randrange(86400)) for _ in range(count))
    times[10] = times[11]  # two frames at the same instant
    frames = [{"frame_id": f"R{i:03d}", "ts": ts.isoformat(), "camera_zone": rng.choice(ZONES),
               "description": " ".join(rng.choices(WORDS, k=rng.randrange(0, 9)))}
              for i, ts in enumerate(times)]
    telemetry = [{"ts": ts.isoformat(), "lat": 18.52, "lon": 73.85, "altitude_m": rng.choice([0, 30]),
                  "battery_pct": rng.uniform(5, 100), "heading_deg": 0, "wind_kmh": rng.uniform(0, 60),
                  "zone": rng.choice(ZONES)}
                 for ts in times[::3] if not 8 <= ts.hour < 14]  # long stretch with no telemetry
    path.write_text(json.dumps({"frames": frames, "telemetry": telemetry}), encoding="utf-8")
    return {f["frame_id"] for f in frames}


def test_robustness_500_random_frames(tmp_path):
    ids = random_day(tmp_path / "random.json")
    with Index(":memory:") as index:
        alerts, _ = run(index=index, path=tmp_path / "random.json")
        assert alerts and all(set(a.frame_ids) <= ids for a in alerts)
        assert index.db.execute("SELECT count(*) FROM alerts").fetchone()[0] == len(alerts)
        before = rows(index)
        run(index=index, path=tmp_path / "random.json")
        assert rows(index) == before
