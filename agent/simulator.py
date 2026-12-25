"""Replay a recorded day as a stream of Observations."""

import json
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

from agent.fusion import fuse
from agent.models import Frame, Observation, Telemetry

DAY_FILE = Path(__file__).resolve().parent.parent / "data" / "sim_day.json"


def load_day(path: Path = DAY_FILE) -> tuple[list[Frame], list[Telemetry]]:
    """Frames and telemetry from a day file, each in time order."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    frames = [Frame(**{**f, "ts": datetime.fromisoformat(f["ts"])}) for f in raw["frames"]]
    telemetry = [Telemetry(**{**t, "ts": datetime.fromisoformat(t["ts"])}) for t in raw["telemetry"]]
    return sorted(frames, key=lambda f: f.ts), sorted(telemetry, key=lambda t: t.ts)


def simulate(
    path: Path = DAY_FILE,
    speed: float | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> Iterator[Observation]:
    """Yield Observations in time order, ``start`` and ``end`` inclusive.

    ``speed`` is the real-time factor (60 plays a minute per second); None does not wait.
    """
    if speed is not None and speed <= 0:
        raise ValueError("speed must be positive")
    frames, telemetry = load_day(path)
    frames = [f for f in frames if (start is None or f.ts >= start) and (end is None or f.ts <= end)]
    previous = None
    for observation in fuse(frames, telemetry):
        if speed and previous:
            time.sleep((observation.frame.ts - previous).total_seconds() / speed)
        previous = observation.frame.ts
        yield observation
