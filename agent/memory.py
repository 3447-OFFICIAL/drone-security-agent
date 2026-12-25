"""Context memory: who has been seen, how often, and what is normal for each zone."""

import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from agent.models import Detection, Entity, Event

VISIT_GAP = timedelta(minutes=20)
DAY_STARTS = timedelta(hours=6)  # the surveillance day runs 06:00 to 06:00
HISTORY_FILE = Path(__file__).resolve().parent.parent / "data" / "baseline_history.json"
MIN_DAYS = 3  # past days needed before something counts as routine
NAME_KEYS = ("colour", "make", "model", "class", "clothing", "species")


def day_of(ts: datetime) -> date:
    """The surveillance day a timestamp belongs to."""
    return (ts - DAY_STARTS).date()


def display_name(object_type: str, attrs: dict) -> str:
    """'Blue Ford F150', 'Grey sedan', 'Person in dark hoodie', 'Brown dog'."""
    if object_type == "person":
        name = f"person in {attrs['clothing']}" if "clothing" in attrs else "person"
    elif object_type == "animal":
        name = f"{attrs.get('colour', '')} {attrs.get('species', 'animal')}"
    elif object_type == "vehicle":
        kind = f"{attrs['make']} {attrs['model'].replace('-', '')}" if "model" in attrs else attrs.get("class", "vehicle")
        name = f"{attrs.get('colour', '')} {kind}"
    else:
        name = object_type
    name = name.strip()
    return name[0].upper() + name[1:]


@dataclass
class Visit:
    """One continuous presence of an entity."""

    start: datetime
    end: datetime
    zones: list[str]

    @property
    def dwell_s(self) -> float:
        return (self.end - self.start).total_seconds()


class EntityTracker:
    """Link detections to entities within a surveillance day and log what changes.

    ponytail: matching is attribute equality, so two lookalike vehicles become one entity.
    """

    def __init__(self) -> None:
        self.entities: dict[str, Entity] = {}
        self.attributes: dict[str, dict] = {}
        self.visits: dict[str, list[Visit]] = {}
        self.events: list[Event] = []

    def observe(self, d: Detection) -> Entity:
        """Feed detections in time order; returns the entity this one belongs to."""
        entity = self._match(d)
        if entity is None:
            entity = Entity(f"E{len(self.entities) + 1:03d}", d.object_type, "", d.ts, d.ts)
            self.entities[entity.entity_id] = entity
            self.attributes[entity.entity_id] = {}
            self.visits[entity.entity_id] = []
        attrs = self.attributes[entity.entity_id]
        for key, value in d.attributes.items():
            attrs.setdefault(key, value)

        visits = self.visits[entity.entity_id]
        line = None
        if not visits or d.ts - visits[-1].end > VISIT_GAP:
            visits.append(Visit(d.ts, d.ts, [d.zone]))
            line = "spotted at" if len(visits) == 1 else "seen again at"
        else:
            visits[-1].end = d.ts
            if d.zone != visits[-1].zones[-1]:
                visits[-1].zones.append(d.zone)
                line = "spotted at"

        entity.signature = " ".join([d.object_type, *(attrs[k] for k in NAME_KEYS if k in attrs)])
        entity.last_seen = d.ts
        entity.visits = len(visits)
        entity.total_dwell_s = sum(v.dwell_s for v in visits)
        if d.zone not in entity.zones:
            entity.zones.append(d.zone)

        if line:
            suffix = f" (visit {len(visits)} today)" if line == "seen again at" else ""
            text = f"{display_name(d.object_type, attrs)} {line} {d.zone.replace('_', ' ')}, {d.ts:%H:%M}{suffix}."
            self.events.append(Event(d.ts, d.frame_id, entity.entity_id, text))
        return entity

    def context_for(self, entity_id: str) -> str:
        """Short summary of an entity for the LLM."""
        entity, visits = self.entities[entity_id], self.visits[entity_id]
        parts = [
            f"visit {i}: {v.start:%H:%M}-{v.end:%H:%M} ({v.dwell_s / 60:.0f} min) at "
            + " > ".join(zone.replace("_", " ") for zone in v.zones)
            for i, v in enumerate(visits, start=1)
        ]
        name = display_name(entity.object_type, self.attributes[entity_id])
        return f"{name} ({entity.object_type}), visits today: {len(visits)}. " + "; ".join(parts) + "."

    def _match(self, d: Detection) -> Entity | None:
        """Most recent compatible entity. With nothing identifying in common, it must be recent."""
        candidates = []
        for entity in self.entities.values():
            if entity.object_type != d.object_type or day_of(entity.last_seen) != day_of(d.ts):
                continue
            known = self.attributes[entity.entity_id]
            shared = known.keys() & d.attributes.keys()
            if any(known[k] != d.attributes[k] for k in shared):
                continue
            if shared or d.ts - entity.last_seen <= VISIT_GAP:
                candidates.append(entity)
        return max(candidates, key=lambda e: e.last_seen, default=None)


class ZoneBaseline:
    """Past days say what is routine; today's counts are a separate signal.

    Today never overrides the past, so an intruder cannot make their own presence look normal.
    """

    def __init__(self, path: Path = HISTORY_FILE) -> None:
        self.today: Counter[tuple[date, str, int, str]] = Counter()
        self.history: defaultdict[tuple[str, int, str], set[str]] = defaultdict(set)
        for day, zone, hour, object_type in json.loads(Path(path).read_text(encoding="utf-8"))["sightings"]:
            self.history[zone, hour, object_type].add(day)

    def observe(self, d: Detection) -> None:
        """Count a detection. Ask the questions below first, or it becomes its own precedent."""
        self.today[day_of(d.ts), d.zone, d.ts.hour, d.object_type] += 1

    def is_unusual(self, zone: str, hour: int, object_type: str) -> bool:
        """True if fewer than MIN_DAYS past days had this within an hour of ``hour``."""
        days = set().union(*(self.history.get((zone, (hour + off) % 24, object_type), ()) for off in (-1, 0, 1)))
        return len(days) < MIN_DAYS

    def is_new_today(self, zone: str, object_type: str, day: date) -> bool:
        """True if nothing of this type has been counted in this zone today."""
        return not any(d == day and z == zone and t == object_type for d, z, _, t in self.today)
