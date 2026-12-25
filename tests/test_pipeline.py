"""Simulator, fusion and rule detector checks."""

from datetime import datetime, timedelta

import agent.simulator
from agent.detector import RuleDetector
from agent.fusion import fuse
from agent.models import Frame, Observation, Telemetry
from agent.simulator import simulate
from scripts.show_detections import mismatches

NOON = datetime.fromisoformat("2026-12-24T12:00:00+05:30")


def test_order_window_and_speed(monkeypatch):
    waits = []
    monkeypatch.setattr(agent.simulator.time, "sleep", waits.append)
    start, end = NOON - timedelta(hours=1), NOON
    times = [o.frame.ts for o in simulate(speed=60, start=start, end=end)]
    assert times == sorted(times) and start <= times[0] and times[-1] <= end
    assert waits == [(b - a).total_seconds() / 60 for a, b in zip(times, times[1:])]


def test_fusion_uses_only_earlier_readings_within_60s():
    reading = Telemetry(NOON, 18.52, 73.85, 30, 80, 0, 10, "garage")
    frames = [Frame(str(s), NOON + timedelta(seconds=s), "driveway", "") for s in (-1, 0, 60, 61)]
    assert [o.telemetry for o in fuse(frames, [reading])] == [None, reading, reading, None]


def test_zone_without_telemetry_comes_from_caption_then_camera():
    def zone(caption):
        return RuleDetector().detect(Observation(Frame("F", NOON, "driveway", caption), None))[0].zone

    assert zone("a dog near the garage") == "garage"
    assert zone("a dog asleep") == "driveway"


def test_negation_cancels_only_the_negated_nouns():
    def found(caption):
        frame = Frame("F", NOON, "driveway", caption)
        return [(d.object_type, d.action) for d in RuleDetector().detect(Observation(frame, None))]

    assert found("no doubt a man is climbing the fence") == [("person", "climbing")]
    assert found("no vehicles but a man at the gate") == [("person", "present")]
    assert found("no people or vehicles") == []


def test_detector_matches_hand_labels():
    assert mismatches() == []
