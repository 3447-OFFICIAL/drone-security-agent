"""Core data types shared by every stage of the pipeline.

All ``ts`` fields are timezone-aware datetimes in the property's local offset.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal


@dataclass(frozen=True)
class Telemetry:
    """One drone telemetry reading.

    ``zone`` is the zone being watched, not the drone's position. Altitude 0 means docked.
    """

    ts: datetime
    lat: float
    lon: float
    altitude_m: float
    battery_pct: float
    heading_deg: float
    wind_kmh: float
    zone: str


@dataclass(frozen=True)
class Frame:
    """One captioned video frame (the caption stands in for the image)."""

    frame_id: str
    ts: datetime
    camera_zone: str
    description: str


@dataclass(frozen=True)
class Observation:
    """A frame fused with the latest telemetry at or before it; None if there is none close enough."""

    frame: Frame
    telemetry: Telemetry | None


@dataclass(frozen=True)
class Detection:
    """One object or activity recognised in a frame."""

    frame_id: str
    ts: datetime
    object_type: str
    attributes: dict[str, Any]
    action: str
    zone: str
    confidence: float
    source: Literal["rules", "llm"]
    entity_id: str | None = None  # set once memory has matched it


@dataclass
class Entity:
    """A person, vehicle or animal tracked across the day."""

    entity_id: str
    object_type: str
    signature: str
    first_seen: datetime
    last_seen: datetime
    visits: int = 1
    zones: list[str] = field(default_factory=list)
    total_dwell_s: float = 0.0


@dataclass(frozen=True)
class Event:
    """A human-readable log line about an entity."""

    ts: datetime
    frame_id: str
    entity_id: str
    text: str


@dataclass
class Alert:
    """A security or safety alert; mutable so repeats can extend it."""

    alert_id: str
    rule: str
    severity: str
    score: float
    message: str
    ts_start: datetime
    ts_end: datetime
    frame_ids: list[str]
    zone: str
    recommendation: str
    reasoning: str = ""
    entity_id: str | None = None
