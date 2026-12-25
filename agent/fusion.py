"""Join each frame with the latest telemetry reading at or before it."""

from bisect import bisect_right
from datetime import timedelta

from agent.models import Frame, Observation, Telemetry

MAX_GAP = timedelta(seconds=60)


def fuse(frames: list[Frame], telemetry: list[Telemetry]) -> list[Observation]:
    """``telemetry`` must be time-sorted. A reading older than MAX_GAP counts as missing."""
    times = [t.ts for t in telemetry]
    observations = []
    for frame in frames:
        i = bisect_right(times, frame.ts) - 1
        match = telemetry[i] if i >= 0 and frame.ts - times[i] <= MAX_GAP else None
        observations.append(Observation(frame, match))
    return observations
