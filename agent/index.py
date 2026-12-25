"""SQLite index of everything the pipeline sees. Times are stored as UTC, returned in property time.

Rows are keyed by surveillance day plus a stable id, so ingesting a day again updates it in place.
"""

import json
import sqlite3
from collections.abc import Iterable
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from agent.memory import day_of, display_name
from agent.models import Alert, Detection, Entity, Event, Observation

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "agent.db"
PROPERTY_TZ = timezone(timedelta(hours=5, minutes=30))
SEVERITIES = ("low", "medium", "high", "critical")

CLASS = "json_extract(attributes, '$.class')"
MODEL = "json_extract(attributes, '$.model')"
SPECIES = "json_extract(attributes, '$.species')"
SYNONYMS = {
    ("truck", "pickup", "f150", "f-150"): f"({CLASS} IN ('truck', 'pickup') OR {MODEL} = 'F-150')",
    ("car", "sedan", "hatchback"): f"{CLASS} IN ('sedan', 'hatchback')",
    ("person", "man", "woman", "someone", "people"): "object_type = 'person'",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS frames (
    day TEXT, frame_id TEXT, ts TEXT, zone TEXT, description TEXT, telemetry_json TEXT,
    PRIMARY KEY (day, frame_id));
CREATE TABLE IF NOT EXISTS detections (
    day TEXT, frame_id TEXT, seq INTEGER, object_type TEXT, source TEXT, ts TEXT, zone TEXT, action TEXT,
    confidence REAL, attributes TEXT, entity_id TEXT,
    PRIMARY KEY (day, frame_id, seq));
CREATE TABLE IF NOT EXISTS entities (
    day TEXT, entity_id TEXT, object_type TEXT, signature TEXT, first_seen TEXT, last_seen TEXT,
    visits INTEGER, zones TEXT, total_dwell_s REAL,
    PRIMARY KEY (day, entity_id));
CREATE TABLE IF NOT EXISTS events (
    day TEXT, frame_id TEXT, entity_id TEXT, ts TEXT, text TEXT,
    PRIMARY KEY (day, frame_id, entity_id));
CREATE TABLE IF NOT EXISTS alerts (
    day TEXT, rule TEXT, entity_id TEXT NOT NULL, ts_start TEXT, ts_end TEXT, alert_id TEXT,
    severity TEXT, score REAL, message TEXT, frame_ids TEXT, zone TEXT, recommendation TEXT, reasoning TEXT,
    PRIMARY KEY (day, rule, entity_id, ts_start));
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5 (day UNINDEXED, frame_id UNINDEXED, description, detections);
CREATE INDEX IF NOT EXISTS ix_frames_ts ON frames (ts);
CREATE INDEX IF NOT EXISTS ix_frames_zone ON frames (zone);
CREATE INDEX IF NOT EXISTS ix_detections_ts ON detections (ts);
CREATE INDEX IF NOT EXISTS ix_detections_type ON detections (object_type);
CREATE INDEX IF NOT EXISTS ix_detections_zone ON detections (zone);
CREATE INDEX IF NOT EXISTS ix_events_ts ON events (ts);
CREATE INDEX IF NOT EXISTS ix_alerts_ts ON alerts (ts_start);
"""


def _utc(ts: datetime) -> str:
    """Fixed width, so string order is time order."""
    return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _local(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(PROPERTY_TZ)


class Index:
    """Use as a context manager, or call close()."""

    def __init__(self, path: Path | str = DEFAULT_DB) -> None:
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    def __enter__(self) -> "Index":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def ingest(
        self,
        observation: Observation | None,
        detections: Iterable[Detection] = (),
        events: Iterable[Event] = (),
        alerts: Iterable[Alert] = (),
        entities: Iterable[Entity] = (),
    ) -> None:
        """Write one step in one transaction. ``observation`` is None for telemetry-only alerts."""
        detections = list(detections)
        with self.db:
            if observation:
                frame, telemetry = observation.frame, observation.telemetry
                day = str(day_of(frame.ts))
                reading = json.dumps({**asdict(telemetry), "ts": _utc(telemetry.ts)}) if telemetry else None
                self._put("frames", day, frame.frame_id, _utc(frame.ts), frame.camera_zone, frame.description, reading)
                self.db.execute("DELETE FROM detections WHERE day = ? AND frame_id = ?", (day, frame.frame_id))
                for seq, d in enumerate(detections):
                    self._put("detections", day, d.frame_id, seq, d.object_type, d.source, _utc(d.ts), d.zone,
                              d.action, d.confidence, json.dumps(d.attributes, sort_keys=True), d.entity_id)
                words = "; ".join(
                    " ".join([d.object_type, d.action.replace("_", " "), display_name(d.object_type, d.attributes),
                              *map(str, d.attributes.values())])
                    for d in detections
                )
                self.db.execute("DELETE FROM search WHERE day = ? AND frame_id = ?", (day, frame.frame_id))
                self.db.execute("INSERT INTO search VALUES (?, ?, ?, ?)", (day, frame.frame_id, frame.description, words))
            for e in events:
                self._put("events", str(day_of(e.ts)), e.frame_id, e.entity_id, _utc(e.ts), e.text)
            for n in entities:
                self._put("entities", str(day_of(n.first_seen)), n.entity_id, n.object_type, n.signature,
                          _utc(n.first_seen), _utc(n.last_seen), n.visits, json.dumps(n.zones), n.total_dwell_s)
            for a in alerts:
                self._put("alerts", str(day_of(a.ts_start)), a.rule, a.entity_id or "", _utc(a.ts_start),
                          _utc(a.ts_end), a.alert_id, a.severity, a.score, a.message, json.dumps(a.frame_ids),
                          a.zone, a.recommendation, a.reasoning)

    def _put(self, table: str, *values: object) -> None:
        marks = ", ".join("?" * len(values))
        self.db.execute(f"INSERT OR REPLACE INTO {table} VALUES ({marks})", values)

    def _frames(self, where: str, params: tuple) -> list[dict]:
        rows = self.db.execute(f"SELECT * FROM frames WHERE {where} ORDER BY ts", params).fetchall()
        return [{**dict(row), "ts": _local(row["ts"])} for row in rows]

    def query_by_time(self, start: datetime, end: datetime) -> list[dict]:
        """Frames with start <= ts <= end."""
        return self._frames("ts BETWEEN ? AND ?", (_utc(start), _utc(end)))

    def query_by_zone(self, zone: str) -> list[dict]:
        return self._frames("zone = ?", (zone,))

    def query_by_object(self, term: str) -> list[dict]:
        """Detections of an object, by synonym group, else by type, class or species. Captions are
        never searched here, so "no people visible" cannot match "people"."""
        term = term.strip().lower()
        for candidate in (term, term.removesuffix("s")):
            clause = next((sql for words, sql in SYNONYMS.items() if candidate in words), None)
            params: tuple = ()
            if clause is None:
                clause, params = f"(object_type = ? OR {CLASS} = ? OR {SPECIES} = ?)", (candidate,) * 3
            rows = self.db.execute(
                f"SELECT d.*, f.description FROM detections d JOIN frames f USING (day, frame_id) "
                f"WHERE {clause} ORDER BY d.ts", params,
            ).fetchall()
            if rows:
                return [{**dict(r), "ts": _local(r["ts"]), "attributes": json.loads(r["attributes"])} for r in rows]
        return []

    def full_text(self, query: str) -> list[dict]:
        """Frames whose caption or detections contain every word of ``query``."""
        match = " ".join('"' + word.replace('"', '""') + '"' for word in query.split())
        if not match:
            return []
        return self._frames("(day, frame_id) IN (SELECT day, frame_id FROM search WHERE search MATCH ?)", (match,))

    def events_for(self, keys: set[tuple[str, str]]) -> list[dict]:
        """Event log lines for (day, entity_id) pairs."""
        rows = self.db.execute("SELECT * FROM events ORDER BY ts").fetchall()
        return [{**dict(r), "ts": _local(r["ts"])} for r in rows if (r["day"], r["entity_id"]) in keys]

    def get_entity(self, entity_id: str, day: str | None = None) -> Entity | None:
        """Ids restart each day; without ``day`` the latest one is returned."""
        row = self.db.execute(
            "SELECT * FROM entities WHERE entity_id = ? AND (? IS NULL OR day = ?) ORDER BY day DESC LIMIT 1",
            (entity_id, day, day),
        ).fetchone()
        if row is None:
            return None
        return Entity(row["entity_id"], row["object_type"], row["signature"], _local(row["first_seen"]),
                      _local(row["last_seen"]), row["visits"], json.loads(row["zones"]), row["total_dwell_s"])

    def get_alerts(self, min_severity: str = "low") -> list[Alert]:
        wanted = SEVERITIES[SEVERITIES.index(min_severity.lower()):]
        rows = self.db.execute(
            f"SELECT * FROM alerts WHERE severity IN ({', '.join('?' * len(wanted))}) ORDER BY ts_start, rule", wanted
        ).fetchall()
        return [
            Alert(r["alert_id"], r["rule"], r["severity"], r["score"], r["message"], _local(r["ts_start"]),
                  _local(r["ts_end"]), json.loads(r["frame_ids"]), r["zone"], r["recommendation"], r["reasoning"],
                  r["entity_id"] or None)
            for r in rows
        ]
