"""Generate data/sim_day.json: hand-written captions plus seeded telemetry.

Run: py -3.12 scripts/make_sim_data.py
"""

import json
import random
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

TZ = timezone(timedelta(hours=5, minutes=30))
DAY_START = datetime(2026, 12, 24, 6, 0, tzinfo=TZ)
DAY_END = DAY_START + timedelta(days=1)
TELEMETRY_STEP_S = 55
OUT = Path(__file__).resolve().parent.parent / "data" / "sim_day.json"

# zone -> (lat, lon, heading_deg)
ZONES = {
    "main_gate": (18.5195, 73.8500, 180),
    "driveway": (18.5198, 73.8500, 190),
    "garage": (18.5201, 73.8497, 270),
    "parking": (18.5199, 73.8504, 90),
    "backyard": (18.5205, 73.8500, 0),
    "perimeter_fence": (18.5207, 73.8506, 45),
    "warehouse_door": (18.5204, 73.8507, 110),
}

DOCK = (18.5200, 73.8500, 0.0)  # lat, lon, heading of the docked drone

# (clock time, battery %): straight lines between points; only 19:00 goes below the limit.
BATTERY = [
    ("06:00", 100), ("09:00", 68), ("10:00", 96), ("12:30", 62), ("14:00", 95), ("15:00", 80),
    ("15:20", 84), ("17:30", 52), ("18:55", 21), ("19:00", 18), ("19:03", 18), ("20:45", 100),
    ("23:30", 100), ("00:15", 72), ("02:10", 96), ("03:30", 66), ("05:00", 100),
]

# (time, zone, caption)
FRAMES = [
    # 1. F-150 first visit
    ("08:15:07", "main_gate", "a dark blue pickup, looks like a Ford F-150, rolling through the gate"),
    ("08:16:12", "driveway", "blue Ford F-150 driving slowly up the driveway toward the house"),
    ("08:18:03", "garage", "a blue pickup truck (Ford F-150) pulls up and parks in front of the garage"),
    ("08:30:41", "garage", "blue F-150 pickup still parked by the garage door, engine off"),
    ("08:40:19", "garage", "parked blue Ford pickup, F-150 body style, next to the garage"),
    ("08:48:55", "garage", "the blue Ford F-150 is reversing away from the garage"),
    ("08:50:11", "main_gate", "blue F-150 pickup exiting through the main gate"),
    # 2. Delivery
    ("11:00:14", "main_gate", "a white delivery van stops at the main gate"),
    ("11:01:26", "main_gate", "a delivery person steps out of a white van carrying a cardboard box"),
    ("11:02:31", "main_gate", "delivery person drops a package at the front door beside the gate, white van waiting"),
    ("11:04:02", "main_gate", "white delivery van pulls away from the main gate"),
    # 3. Grey sedan
    ("13:10:22", "driveway", "a grey sedan pulls into the driveway and stops, make unclear"),
    ("13:20:05", "driveway", "grey four-door sedan parked in the driveway, nobody getting out"),
    ("13:30:48", "driveway", "a gray sedan still sitting in the driveway"),
    ("13:40:16", "driveway", "same spot: grey sedan parked on the driveway, lights off"),
    ("13:50:33", "driveway", "grey sedan remains parked in the driveway"),
    ("13:55:09", "driveway", "the grey sedan backs out of the driveway and drives off"),
    # 8. Dog
    ("07:00:20", "backyard", "a brown dog trotting across the backyard lawn"),
    ("07:01:33", "backyard", "dog sniffing around the flower beds in the back yard"),
    ("16:00:45", "backyard", "a dog lying on the grass in the backyard"),
    ("16:02:10", "backyard", "brown dog chasing a ball near the back wall"),
    # 1. F-150 returns
    ("17:40:18", "main_gate", "that dark blue Ford F-150 is back, turning in at the gate"),
    ("17:42:27", "garage", "blue pickup, an F-150, parking outside the garage again"),
    ("17:55:40", "garage", "blue Ford F-150 parked at the garage in evening light"),
    ("18:03:58", "garage", "blue F-150 pickup backing out from the garage"),
    ("18:05:21", "main_gate", "blue Ford pickup (F-150) heading out past the main gate"),
    # 6. Loiterer across midnight
    ("23:58:04", "main_gate", "a person in a dark hoodie standing near the main gate at night"),
    ("00:01:17", "main_gate", "person wearing a dark hoodie still lingering by the gate, looking inside"),
    ("00:03:49", "main_gate", "someone in a dark hoodie pacing slowly in front of the main gate"),
    ("00:06:12", "main_gate", "the person in the dark hoodie is still waiting at the gate"),
    # 7. Climb, then door
    ("02:30:09", "perimeter_fence", "a person in a black jacket with a grey backpack climbing over the perimeter fence"),
    ("02:33:14", "warehouse_door", "person in a black jacket, grey backpack, trying the handle of the warehouse door"),
    # 9. F-150 at night
    ("03:10:06", "main_gate", "headlights at the gate: a dark blue pickup, appears to be a Ford F-150, idling"),
    ("03:12:30", "main_gate", "the blue F-150 pickup reverses from the gate and leaves"),
    # Quiet frames
    ("06:05:10", "main_gate", "main gate closed, early morning haze, no activity"),
    ("06:20:44", "perimeter_fence", "fence line clear, dew on the grass"),
    ("06:35:02", "warehouse_door", "warehouse door shut, padlock in place"),
    ("06:50:29", "backyard", "empty backyard, birds on the wall"),
    ("07:20:15", "driveway", "driveway clear, sun just reaching the paving"),
    ("07:40:53", "parking", "empty parking bays, no vehicles present"),
    ("07:58:30", "main_gate", "gate closed, quiet street side"),
    ("09:10:12", "garage", "garage door closed, nothing in front of it"),
    ("09:30:47", "perimeter_fence", "intact fence, a squirrel running along the top rail"),
    ("09:50:05", "warehouse_door", "warehouse entrance quiet, no people visible"),
    ("10:10:36", "backyard", "sprinkler running over the lawn"),
    ("10:30:58", "parking", "parking area vacant"),
    ("10:45:21", "driveway", "clear driveway, shadows of the trees"),
    ("11:20:09", "garage", "closed garage, bright midday light"),
    ("11:45:42", "perimeter_fence", "perimeter looks normal"),
    ("12:05:13", "backyard", "backyard empty, laundry moving slightly on the line"),
    ("12:25:50", "warehouse_door", "warehouse door closed, no one around"),
    ("12:45:27", "main_gate", "gate shut, nothing to report"),
    ("14:10:31", "parking", "no vehicles in the parking bays"),
    ("14:30:06", "garage", "garage area clear"),
    ("14:50:44", "backyard", "trees starting to sway in the backyard"),
    ("15:05:18", "perimeter_fence", "bushes bending hard in strong wind along the fence, no people or vehicles"),
    ("15:15:39", "main_gate", "leaves blowing past the closed gate"),
    ("15:35:02", "driveway", "driveway clear after the gusts, a few fallen leaves"),
    ("15:45:55", "warehouse_door", "warehouse door secure"),
    ("16:25:11", "parking", "parking bays empty in afternoon sun"),
    ("16:50:40", "perimeter_fence", "fence line undisturbed"),
    ("17:15:23", "main_gate", "gate closed, long shadows"),
    ("18:30:08", "driveway", "driveway empty at dusk"),
    ("18:45:34", "backyard", "dim backyard, porch light on"),
    ("19:20:17", "warehouse_door", "security lamp lit over the closed warehouse door"),
    ("19:45:49", "garage", "garage closed, outdoor light on"),
    ("20:15:03", "parking", "dark, empty parking area"),
    ("20:45:28", "main_gate", "closed gate under the street lamp"),
    ("21:15:52", "perimeter_fence", "night view of the fence, all still"),
    ("21:45:14", "backyard", "backyard dark and quiet"),
    ("22:15:37", "driveway", "empty driveway, lamp glow only"),
    ("22:45:09", "warehouse_door", "warehouse door closed, no movement"),
    ("23:20:46", "garage", "garage shut, nothing moving"),
    ("00:30:12", "parking", "parking area empty, no vehicles"),
    ("01:00:55", "backyard", "still night in the backyard, a moth near the lens"),
    ("01:30:24", "warehouse_door", "warehouse door closed, lamp flickering"),
    ("02:00:41", "perimeter_fence", "fence quiet, light fog"),
    ("02:55:19", "driveway", "driveway clear, fog thickening"),
    ("03:40:33", "garage", "garage closed, no activity"),
    ("04:10:07", "main_gate", "gate shut, foggy and empty"),
    ("04:40:50", "perimeter_fence", "fence barely visible through fog, nothing moving"),
    ("05:10:26", "backyard", "first light over the empty backyard"),
    ("05:35:58", "parking", "parking bays empty, dawn"),
    ("08:05:16", "parking", "parking bays empty, clear morning light"),
    ("09:20:37", "driveway", "driveway clear, no vehicles"),
    ("12:35:19", "parking", "empty parking area, heat shimmer on the tarmac"),
    ("14:20:02", "warehouse_door", "warehouse door shut, no one visible"),
    ("16:40:27", "garage", "garage door down, all quiet"),
    ("19:05:41", "main_gate", "gate closed as night falls"),
    ("21:00:33", "warehouse_door", "lamp on over the closed warehouse door"),
    ("01:45:09", "main_gate", "empty road outside the shut gate"),
]


HISTORY_OUT = OUT.with_name("baseline_history.json")
HISTORY_DAYS = [f"2026-12-{day}" for day in range(17, 24)]
# Routine seen on past days: (zone, hour, object_type, how many of the 7 days). No night people or vehicles.
ROUTINE = [
    ("main_gate", 8, "vehicle", 7), ("driveway", 8, "vehicle", 7), ("garage", 8, "vehicle", 7),
    ("garage", 8, "person", 5), ("main_gate", 17, "vehicle", 6), ("driveway", 17, "vehicle", 6),
    ("garage", 17, "vehicle", 6), ("driveway", 17, "person", 4), ("main_gate", 11, "vehicle", 5),
    ("main_gate", 11, "person", 5), ("main_gate", 11, "package", 4), ("backyard", 7, "animal", 6),
    ("backyard", 16, "animal", 6), ("backyard", 6, "animal", 4), ("perimeter_fence", 9, "animal", 3),
]


def write_history() -> None:
    """Synthetic sightings from the week before, one row per (day, zone, hour, type)."""
    sightings = [[day, zone, hour, kind] for zone, hour, kind, days in ROUTINE for day in HISTORY_DAYS[:days]]
    HISTORY_OUT.write_text(f'{{"synthetic": true,\n"sightings": [\n{json_lines(sightings)}\n]}}\n', encoding="utf-8")


def at(clock: str) -> datetime:
    """Turn a clock time into a datetime inside the 06:00 to 06:00 surveillance day."""
    ts = datetime.combine(DAY_START.date(), time.fromisoformat(clock), TZ)
    return ts if ts >= DAY_START else ts + timedelta(days=1)


def battery_points() -> list[tuple[datetime, float]]:
    """Battery breakpoints as datetimes, ending full at the next 06:00."""
    return [(at(clock), pct) for clock, pct in BATTERY] + [(DAY_END, 100)]


def battery_at(ts: datetime, points: list[tuple[datetime, float]]) -> float:
    """Linear interpolation on the battery curve."""
    for (t0, p0), (t1, p1) in zip(points, points[1:]):
        if t0 <= ts <= t1:
            return p0 + (p1 - p0) * ((ts - t0) / (t1 - t0))
    raise ValueError(f"{ts} is outside the battery curve")


def wind_at(ts: datetime, rng: random.Random) -> float:
    """Calm all day, a ramp before 15:00, about 45 km/h from 15:00 to 15:20."""
    if at("15:00") <= ts <= at("15:20"):
        return 45 + rng.uniform(-1.5, 1.5)
    if at("14:50") <= ts <= at("15:30"):
        return 28 + rng.uniform(-3, 3)
    return 12 + rng.uniform(-5, 5)


def make_telemetry(frames: list[dict]) -> list[dict]:
    """One reading every TELEMETRY_STEP_S seconds; the zone follows the nearest frame."""
    rng = random.Random(7)
    points = battery_points()
    frame_times = [(datetime.fromisoformat(f["ts"]), f["camera_zone"]) for f in frames]
    readings, previous = [], 100.0
    ts = DAY_START
    while ts < DAY_END:
        zone = min(frame_times, key=lambda f: abs(f[0] - ts))[1]
        battery = battery_at(ts, points)
        docked = battery > previous or battery >= 100 or at("15:00") <= ts <= at("15:20")
        previous = battery
        if docked:
            (lat, lon, heading), altitude = DOCK, 0.0
        else:
            lat, lon, heading = ZONES[zone]
            lat += rng.uniform(-0.00003, 0.00003)
            lon += rng.uniform(-0.00003, 0.00003)
            heading = (heading + rng.uniform(-5, 5)) % 360
            altitude = 30 + rng.uniform(-2, 2)
        readings.append({
            "ts": ts.isoformat(),
            "lat": round(lat, 6),
            "lon": round(lon, 6),
            "altitude_m": round(altitude, 1),
            "battery_pct": round(battery, 1),
            "heading_deg": round(heading, 1),
            "wind_kmh": round(wind_at(ts, rng), 1),
            "zone": zone,
        })
        ts += timedelta(seconds=TELEMETRY_STEP_S)
    return readings


def json_lines(items: list[dict]) -> str:
    """One record per line so diffs stay readable."""
    return ",\n".join(json.dumps(item) for item in items)


def main() -> None:
    """Write data/sim_day.json."""
    rows = sorted(FRAMES, key=lambda row: at(row[0]))
    frames = [
        {"frame_id": f"F{i:03d}", "ts": at(clock).isoformat(), "camera_zone": zone, "description": text}
        for i, (clock, zone, text) in enumerate(rows, start=1)
    ]
    telemetry = make_telemetry(frames)
    prop = {"name": "demo property", "lat": 18.52, "lon": 73.85,
            "day_start": DAY_START.isoformat(), "day_end": DAY_END.isoformat(),
            "zones": {z: [lat, lon] for z, (lat, lon, _) in ZONES.items()}}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(
        f'{{"property": {json.dumps(prop)},\n"frames": [\n{json_lines(frames)}\n],\n'
        f'"telemetry": [\n{json_lines(telemetry)}\n]}}\n',
        encoding="utf-8",
    )
    write_history()
    print(f"wrote {OUT.name}: {len(frames)} frames, {len(telemetry)} telemetry readings")


if __name__ == "__main__":
    main()
