"""simulator -> fusion -> detector -> memory -> rules -> risk -> index, live.

python -m agent.pipeline --speed 0 --query truck
python -m agent.pipeline --between 23:30 00:30
"""

import argparse
import heapq
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, time as clock_time, timedelta
from pathlib import Path

from agent.detector import RuleDetector
from agent.index import DEFAULT_DB, PROPERTY_TZ, SEVERITIES, Index
from agent.llm import Gemini, alert_context, analyst, summarize_day
from agent.memory import DAY_STARTS, EntityTracker, ZoneBaseline, day_of
from agent.models import Alert, Telemetry
from agent.risk import AlertBook, merge_incidents
from agent.rules import RuleEngine, load_config
from agent.simulator import DAY_FILE, load_day, simulate


def run(
    speed: float | None = None,
    index: Index | None = None,
    emit: Callable[[str], None] = lambda line: None,
    path: Path = DAY_FILE,
    until: datetime | None = None,
) -> tuple[list[Alert], EntityTracker]:
    """Process a day file in time order, stopping at ``until``. Returns separate alerts and the tracker."""
    if speed is not None and speed <= 0:
        raise ValueError("speed must be positive, or None for no waiting")
    config = load_config()
    detector, tracker, baseline = RuleDetector(), EntityTracker(), ZoneBaseline()
    engine, book = RuleEngine(config), AlertBook(config)
    announced: dict[str, int] = {}

    def announce(alerts: list[Alert]) -> None:
        for a in alerts:
            rank = SEVERITIES.index(a.severity)
            if rank > announced.get(a.alert_id, -1):
                announced[a.alert_id] = rank
                emit(f"  !! {a.severity.upper()} [{a.rule}] {a.message}")

    # Telemetry and frames share one clock, so drone safety alerts appear when they happen.
    readings = [t for t in load_day(path)[1] if until is None or t.ts <= until]
    stream = heapq.merge(readings, simulate(path, end=until),
                         key=lambda x: x.ts if isinstance(x, Telemetry) else x.frame.ts)
    previous = None
    for item in stream:
        ts = item.ts if isinstance(item, Telemetry) else item.frame.ts
        if speed and previous:
            time.sleep((ts - previous).total_seconds() / speed)
        previous = ts

        if isinstance(item, Telemetry):
            touched = [book.add(hit) for hit in engine.check_telemetry(item)]
            if index and touched:
                index.ingest(None, alerts=touched)
            announce(touched)
            continue

        detections, touched, seen, first_event = [], [], [], len(tracker.events)
        for d in detector.detect(item):
            unusual = baseline.is_unusual(d.zone, d.ts.hour, d.object_type)
            baseline.observe(d)
            entity = tracker.observe(d)
            detections.append(replace(d, entity_id=entity.entity_id))
            seen.append(entity)
            notes = ["unusual here at this hour compared with the past week"] if unusual else []
            touched += [book.add(hit) for hit in engine.check(d, entity, tracker, notes)]
        events = tracker.events[first_event:]
        if index:
            index.ingest(item, detections, events, touched, seen)
        for event in events:
            emit(event.text)
        announce(touched)

    return book.alerts, tracker


def window(start: str, end: str) -> tuple[datetime, datetime]:
    """Clock times inside the surveillance day; the whole end minute is included."""
    day = day_of(load_day()[0][0].ts)

    def at(text: str) -> datetime:
        ts = datetime.combine(day, clock_time.fromisoformat(text), PROPERTY_TZ)
        return ts if ts - ts.replace(hour=0, minute=0) >= DAY_STARTS else ts + timedelta(days=1)

    return at(start), at(end) + timedelta(seconds=59, microseconds=999999)


def show_object(index: Index, term: str) -> None:
    matches = index.query_by_object(term)
    if not matches:
        frames = index.full_text(term)
        print(f"\n== No object '{term}'. Text search: {len(frames)} frames ==")
        for f in frames:
            print(f"{f['ts']:%H:%M} {f['frame_id']} {f['zone']:16} {f['description']}")
        return
    print(f"\n== '{term}': {len(matches)} detections ==")
    for m in matches:
        print(f"{m['ts']:%H:%M} {m['frame_id']} {m['zone']:16} {m['action']:9} {m['description']}")
    keys = {(m["day"], m["entity_id"]) for m in matches}
    events = index.events_for(keys)
    print(f"\n== Event log for '{term}': {len(events)} lines ==")
    print("\n".join(e["text"] for e in events))
    alerts = [a for a in index.get_alerts() if (str(day_of(a.ts_start)), a.entity_id) in keys]
    print(f"\n== Alerts for '{term}': {len(alerts)} ==")
    for a in alerts:
        print(f"{a.ts_start:%H:%M} {a.severity.upper():8} [{a.rule}] {a.message}")


def show_between(index: Index, start: str, end: str) -> None:
    frames = index.query_by_time(*window(start, end))
    print(f"\n== Frames between {start} and {end}: {len(frames)} ==")
    for f in frames:
        print(f"{f['ts']:%H:%M:%S} {f['frame_id']} {f['zone']:16} {f['description']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Replay the day, index it and query it.")
    parser.add_argument("--speed", type=float, default=0, help="real-time factor; 0 does not wait")
    parser.add_argument("--query", help="object or words, e.g. truck")
    parser.add_argument("--between", nargs=2, metavar=("HH:MM", "HH:MM"))
    parser.add_argument("--merge", action="store_true", help="also print alerts merged per person or vehicle")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    args = parser.parse_args()

    with Index(args.db) as index:
        alerts, tracker = run(args.speed or None, index, lambda line: print(line, flush=True))
        if args.merge:
            merged = merge_incidents(alerts, timedelta(minutes=load_config()["dedupe_minutes"]))
            print(f"\n== Merged alerts: {len(merged)} ==")
            for a in merged:
                print(f"{a.ts_start:%H:%M} {a.severity.upper():8} [{a.rule}] {a.message}")
        gemini = Gemini()
        print("\n== Analyst notes (high and critical) ==")
        for a in alerts:
            summary = tracker.context_for(a.entity_id) if a.entity_id else ""
            if note := analyst(a, alert_context(a, alerts, summary), gemini):
                print(f"{a.ts_start:%H:%M} [{a.rule}] {note}", flush=True)
        print(f"\n== Day summary ==\n{summarize_day(tracker.events, alerts, gemini)}")
        if args.query:
            show_object(index, args.query)
        if args.between:
            show_between(index, *args.between)


if __name__ == "__main__":
    main()
