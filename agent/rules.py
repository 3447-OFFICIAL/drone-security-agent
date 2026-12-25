"""Decide which rules a detection or telemetry reading trips. Numbers and texts come from rules.yaml."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from agent.memory import EntityTracker, display_name
from agent.models import Detection, Entity, Telemetry

RULES_FILE = Path(__file__).with_name("rules.yaml")


def load_config(path: Path = RULES_FILE) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


@dataclass
class Hit:
    """One rule tripped once, before scoring and dedupe."""

    rule: str
    base_severity: str
    ts: datetime
    zone: str
    message: str
    recommendation: str
    frame_ids: list[str] = field(default_factory=list)
    since: datetime | None = None  # when the activity began, if earlier than ts
    entity_id: str | None = None  # None for drone safety rules
    known: bool = False
    magnitude: float = 0.0  # a worse safety reading replaces the incident message
    notes: list[str] = field(default_factory=list)


class RuleEngine:
    """Stateful over one day: feed detections in time order, after the tracker has seen them."""

    def __init__(self, config: dict) -> None:
        self.config = config
        self.fired: set[tuple[str, str, int]] = set()  # once-per-visit rules
        self.streaks: dict[str, tuple[int, str, list[tuple[datetime, str]]]] = {}
        self.last_breach: datetime | None = None

    def is_night(self, ts: datetime) -> bool:
        night = self.config["night"]
        return ts.hour >= night["start_hour"] or ts.hour < night["end_hour"]

    def check(self, d: Detection, entity: Entity, tracker: EntityTracker, notes: list[str]) -> list[Hit]:
        if d.object_type == "animal":
            return []
        attrs = tracker.attributes[entity.entity_id]
        visit = tracker.visits[entity.entity_id][-1]
        known = entity.visits > 1 or any(
            vehicle.items() <= attrs.items() for vehicle in self.config["known_vehicles"]
        )
        hits: list[Hit] = []

        def hit(rule: str, severity: str | None = None, since: datetime | None = None,
                frame_ids: list[str] | None = None, once: bool = False) -> None:
            if once:
                key = (rule, entity.entity_id, entity.visits)
                if key in self.fired:
                    return
                self.fired.add(key)
            spec = self.config["rules"][rule]
            words = {"name": display_name(d.object_type, attrs), "zone": d.zone.replace("_", " "),
                     "time": f"{d.ts:%H:%M}"}
            hits.append(Hit(
                rule, severity or spec["base_severity"], d.ts, d.zone,
                spec["message"].format(**words), spec["recommendation"].format(**words),
                frame_ids or [d.frame_id], since, entity.entity_id, known, notes=list(notes),
            ))

        rules = self.config["rules"]
        if d.object_type == "person":
            if self.is_night(d.ts):
                hit("night_person")

            number, zone, seen = self.streaks.get(entity.entity_id, (0, "", []))
            if (number, zone) != (entity.visits, d.zone):
                seen = []
            seen.append((d.ts, d.frame_id))
            self.streaks[entity.entity_id] = (entity.visits, d.zone, seen)
            need = rules["loitering"]["conditions"]
            if len(seen) >= need["min_frames"] or d.ts - seen[0][0] >= timedelta(minutes=need["min_minutes"]):
                hit("loitering", since=seen[0][0], frame_ids=[frame for _, frame in seen])

            breach = rules["perimeter_breach"]["conditions"]
            if d.action == breach["action"] or d.zone == breach["zone"]:
                self.last_breach = d.ts
                hit("perimeter_breach")

            window = timedelta(minutes=rules["intrusion_path"]["conditions"]["within_minutes"])
            if (d.zone in self.config["restricted_zones"] and self.last_breach
                    and d.ts - self.last_breach <= window):
                hit("intrusion_path")

        elif d.object_type == "vehicle":
            long = timedelta(minutes=rules["long_parking"]["conditions"]["min_minutes"])
            if d.action == "parked" and not known and d.ts - visit.start >= long:
                hit("long_parking", once=True)
            if entity.visits >= rules["repeat_visitor"]["conditions"]["min_visits"]:
                hit("repeat_visitor", once=True)
            if self.is_night(d.ts):
                hit("unknown_night_vehicle", rules["unknown_night_vehicle"]["seen_severity"] if known else None)

        elif d.object_type == "package":
            hit("package_delivery")
        return hits

    def check_telemetry(self, t: Telemetry) -> list[Hit]:
        """Drone safety rules. ``t.zone`` is the watched zone, not where the drone is."""
        rules = self.config["rules"]
        tripped = []
        if t.battery_pct < rules["low_battery"]["conditions"]["below_pct"]:
            tripped.append(("low_battery", t.battery_pct, 100 - t.battery_pct))
        if t.wind_kmh > rules["high_wind"]["conditions"]["above_kmh"]:
            tripped.append(("high_wind", t.wind_kmh, t.wind_kmh))
        return [
            Hit(
                rule, rules[rule]["base_severity"], t.ts, "dock",
                rules[rule]["message"].format(value=value, time=f"{t.ts:%H:%M}"),
                rules[rule]["recommendation"], magnitude=magnitude,
            )
            for rule, value, magnitude in tripped
        ]
