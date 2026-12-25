"""Run the simulated day through the detector and memory, then print what it remembers.

Run from the repo root: .venv/Scripts/python -m scripts.run_memory
"""

from agent.detector import RuleDetector
from agent.memory import EntityTracker, ZoneBaseline, day_of, display_name
from agent.simulator import simulate


def run() -> tuple[EntityTracker, list[str]]:
    """Returns the tracker and one line per entity visit that was unusual when it began."""
    detector, tracker, baseline = RuleDetector(), EntityTracker(), ZoneBaseline()
    unusual: dict[tuple[str, int], str] = {}
    for observation in simulate():
        for d in detector.detect(observation):
            is_unusual = baseline.is_unusual(d.zone, d.ts.hour, d.object_type)
            new_today = baseline.is_new_today(d.zone, d.object_type, day_of(d.ts))
            baseline.observe(d)
            entity = tracker.observe(d)
            if is_unusual:
                name = display_name(entity.object_type, tracker.attributes[entity.entity_id])
                note = ", first of its type there today" if new_today else ""
                unusual.setdefault((entity.entity_id, entity.visits), f"{d.ts:%H:%M} {d.zone}: {name}{note}")
    return tracker, list(unusual.values())


def main() -> None:
    tracker, unusual = run()
    print(f"{'id':5} {'entity':38} {'first':5} {'last':5} {'visits':6} {'dwell':>6}  zones")
    for e in tracker.entities.values():
        name = display_name(e.object_type, tracker.attributes[e.entity_id])
        print(f"{e.entity_id:5} {name:38} {e.first_seen:%H:%M} {e.last_seen:%H:%M} {e.visits:<6} "
              f"{e.total_dwell_s / 60:5.1f}m  {', '.join(e.zones)}")
    print("\nEvent log")
    print("\n".join(event.text for event in tracker.events))
    print("\nUnusual compared with the past week (first sighting per visit)")
    print("\n".join(unusual))
    truck = next(e for e in tracker.entities.values() if e.signature.startswith("vehicle blue Ford"))
    print(f"\ncontext_for({truck.entity_id}):\n{tracker.context_for(truck.entity_id)}")


if __name__ == "__main__":
    main()
