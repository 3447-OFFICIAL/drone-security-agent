"""Run the full day through the rules and print the alerts with their reasoning.

Run from the repo root: .venv/Scripts/python -m scripts.run_alerts [--merge]
"""

import sys
from datetime import timedelta

from agent import pipeline
from agent.memory import EntityTracker
from agent.models import Alert
from agent.risk import merge_incidents
from agent.rules import load_config


def run(merge: bool = False) -> tuple[list[Alert], EntityTracker]:
    """Alerts in time order; ``merge`` joins one entity's overlapping incidents."""
    alerts, tracker = pipeline.run()
    if merge:
        alerts = merge_incidents(alerts, timedelta(minutes=load_config()["dedupe_minutes"]))
    return sorted(alerts, key=lambda a: a.ts_start), tracker


def main() -> None:
    merge = "--merge" in sys.argv[1:]
    alerts, _ = run(merge)
    print(f"{len(alerts)} alerts ({'merged' if merge else 'separate'})\n")
    for a in alerts:
        print(f"{a.ts_start:%H:%M}-{a.ts_end:%H:%M} {a.severity.upper():8} {a.score:5.0f} {a.rule:22} {a.message}")
        print(f"      why: {a.reasoning}")
        print(f"      do:  {a.recommendation}  [frames: {', '.join(a.frame_ids) or 'telemetry'}]")


if __name__ == "__main__":
    main()
