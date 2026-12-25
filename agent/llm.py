"""Gemini features: a caption detector, an alert analyst and a day summary. All fall back without a key."""

import hashlib
import json
import logging
import os
import time
import tomllib
from collections.abc import Callable
from pathlib import Path

import httpx2
from google import genai
from google.genai import errors, types

from agent.detector import RuleDetector
from agent.models import Alert, Detection, Event, Observation

ROOT = Path(__file__).resolve().parent.parent
CACHE_FILE = ROOT / "data" / "llm_cache.json"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
RETRY_WAITS = (5, 10, 20, 40)

log = logging.getLogger(__name__)


def api_key() -> str:
    """GEMINI_API_KEY from the environment (Streamlit Cloud sets it from secrets) or secrets.toml."""
    if key := os.getenv("GEMINI_API_KEY"):
        return key
    try:
        text = (ROOT / ".streamlit" / "secrets.toml").read_text(encoding="utf-8-sig")
        return tomllib.loads(text).get("GEMINI_API_KEY", "")
    except (OSError, tomllib.TOMLDecodeError):
        return ""


class Gemini:
    """A client with bounded retries and a disk cache of validated replies."""

    def __init__(
        self,
        client: object | None = None,
        key: str | None = None,
        cache_path: Path = CACHE_FILE,
        sleep: Callable[[float], None] = time.sleep,
        waits: tuple[int, ...] = RETRY_WAITS,
        timeout_ms: int = 60_000,
    ) -> None:
        key = api_key() if key is None else key
        if client is None and key:
            client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=timeout_ms))
        self.client = client
        self.model = os.getenv("GEMINI_MODEL", DEFAULT_MODEL)
        self.cache_path = Path(cache_path)
        self.cache: dict[str, str] = (
            json.loads(self.cache_path.read_text(encoding="utf-8")) if self.cache_path.exists() else {}
        )
        self.sleep, self.waits = sleep, waits

    @property
    def available(self) -> bool:
        return self.client is not None

    def call(self, contents: object, config: types.GenerateContentConfig) -> object | None:
        """One request, retried on rate limits, server errors and network trouble. None if it fails."""
        if not self.client:
            return None
        for wait in (*self.waits, None):
            try:
                return self.client.models.generate_content(model=self.model, contents=contents, config=config)
            except errors.APIError as error:
                if wait is None or not (error.code == 429 or error.code >= 500):
                    log.warning("Gemini call failed: %s %s", error.code, error.status)
                    return None
            except httpx2.TransportError as error:
                if wait is None:
                    log.warning("Gemini unreachable: %s", type(error).__name__)
                    return None
            self.sleep(wait)
        return None

    def cached(self, system: str, prompt: str, parse: Callable[[str], object], schema: dict | None = None):
        """``parse(reply)``, from cache when possible. None on failure; only good replies are saved."""
        key = hashlib.sha256(json.dumps([self.model, system, prompt, schema], sort_keys=True).encode()).hexdigest()
        if key in self.cache:
            return parse(self.cache[key])
        config = types.GenerateContentConfig(
            system_instruction=system, temperature=0,
            response_mime_type="application/json" if schema else None, response_json_schema=schema,
        )
        response = self.call(prompt, config)
        if response is None:
            return None
        try:
            text = response.text.strip()
            value = parse(text)
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            log.warning("Unusable Gemini reply: %s", error)
            return None
        self.cache[key] = text
        self.cache_path.write_text(json.dumps(self.cache, indent=0), encoding="utf-8")
        return value


OBJECT_TYPES = ["vehicle", "person", "animal", "package"]
ACTIONS = ["entering", "leaving", "parked", "loitering", "climbing", "trying_door", "dropping", "present"]
COLOURS = ["blue", "white", "grey", "black", "red", "silver", "brown", "green"]
CLASSES = ["pickup", "truck", "van", "sedan", "hatchback", "car", "suv"]
ATTRIBUTES = {
    "vehicle": ("colour", "make", "model", "class"),
    "person": ("clothing",),
    "animal": ("species", "colour"),
    "package": (),
}
TEXT = {"type": "string"}
SCHEMA = {
    "type": "object",
    "required": ["detections"],
    "properties": {"detections": {"type": "array", "items": {
        "type": "object",
        "required": ["object_type", "action", "confidence"],
        "properties": {
            "object_type": {"type": "string", "enum": OBJECT_TYPES},
            "action": {"type": "string", "enum": ACTIONS},
            "confidence": {"type": "number"},
            "colour": {"type": "string", "enum": COLOURS},
            "class": {"type": "string", "enum": CLASSES},
            "make": TEXT, "model": TEXT, "clothing": TEXT, "species": TEXT,
        },
    }}},
}
DETECT_PROMPT = """You read one security camera caption and list what is physically present.
Object types: vehicle, person, animal, package. List nothing for things that are absent or negated.
Actions: entering (coming onto the property), leaving, parked (stationary and left there), loitering
(a person staying around without purpose), climbing, trying_door (testing a door, handle or lock),
dropping (putting a delivery down), present (anything else, including a vehicle merely stopped or idling).
Vehicles: colour, make and model only if stated or certain (write F-150 for that model), and class.
People: clothing as comma separated '<colour> <garment>' items, e.g. 'red hoodie, black backpack';
keep the word 'dark' if the caption uses it. No clothing field if none is described.
Animals: species as a singular common noun, colour if stated. Confidence is 0 to 1."""


def parse_detections(text: str) -> list[dict]:
    """Strict check of the reply; raises ValueError so the caller falls back."""
    items = json.loads(text)["detections"]
    if not isinstance(items, list):
        raise ValueError("detections is not a list")
    parsed = []
    for item in items:
        kind, action, confidence = item["object_type"], item["action"], item["confidence"]
        if kind not in OBJECT_TYPES or action not in ACTIONS or not isinstance(confidence, (int, float)):
            raise ValueError(f"bad detection: {item}")
        attrs = {}
        for key in ATTRIBUTES[kind]:
            value = item.get(key)
            if value is None or value == "":
                continue
            if not isinstance(value, str):
                raise ValueError(f"{key} must be text")
            value = value.strip().lower().replace("gray", "grey")
            if key == "model" and value in ("f150", "f-150"):
                value = "F-150"
            elif key == "make":
                value = value.title()
            attrs[key] = value
        parsed.append({"object_type": kind, "action": action, "attributes": attrs,
                       "confidence": min(max(float(confidence), 0.0), 1.0)})
    return parsed


class LLMDetector:
    """Detector backed by Gemini; uses the rules whenever Gemini cannot give a valid answer."""

    def __init__(self, gemini: Gemini | None = None) -> None:
        self.gemini = gemini or Gemini()
        self.rules = RuleDetector()
        self.fallbacks = 0  # counted here because a quiet frame returns no detections to inspect

    def detect(self, observation: Observation) -> list[Detection]:
        frame, telemetry = observation.frame, observation.telemetry
        zone = telemetry.zone if telemetry else frame.camera_zone
        prompt = json.dumps({"caption": frame.description, "watched_zone": zone,
                             "local_time": f"{frame.ts:%H:%M}",
                             "drone_altitude_m": telemetry.altitude_m if telemetry else None})
        items = self.gemini.cached(DETECT_PROMPT, prompt, parse_detections, SCHEMA)
        if items is None:
            self.fallbacks += 1
            return self.rules.detect(observation)
        return [Detection(frame_id=frame.frame_id, ts=frame.ts, zone=zone, source="llm", **item)
                for item in items]


ANALYST_PROMPT = """You are a security analyst for one property watched by a docked drone.
In 2 or 3 plain sentences say what happened, why it matters given today's history, and one concrete
recommended action (for example 'Dispatch a guard to the main gate; the drone holds position over the
gate with its spotlight'). Use only the facts given. Do not invent people, vehicles or times.
Earlier alerts may concern other subjects: never say two people or vehicles are the same or connected.
The action is a recommendation; never say that anything has been done or is under way."""


def alert_context(alert: Alert, alerts: list[Alert], entity_summary: str = "") -> str:
    """What the analyst may know: the entity's day and the alerts raised before this one."""
    earlier = [f"{a.ts_start:%H:%M} {a.severity} {a.message}" for a in alerts if a.ts_start < alert.ts_start]
    subject = entity_summary or "Drone safety reading from telemetry."
    return f"{subject} Other alerts earlier today, possibly unrelated: {' | '.join(earlier) or 'none'}"


def analyst(alert: Alert, context: str, gemini: Gemini | None = None) -> str:
    """Note for a high or critical incident, '' for anything lower. Cached by the incident's content."""
    if alert.severity not in ("high", "critical"):
        return ""
    gemini = gemini or Gemini()
    facts = {"rule": alert.rule, "severity": alert.severity, "message": alert.message, "entity": alert.entity_id,
             "from": f"{alert.ts_start:%Y-%m-%d %H:%M}", "to": f"{alert.ts_end:%H:%M}",
             "rule_recommendation": alert.recommendation, "context": context}
    note = gemini.cached(ANALYST_PROMPT, json.dumps(facts), lambda text: text or None)
    return note or f"{alert.message} Recommended: {alert.recommendation}"


SUMMARY_PROMPT = """Summarise the property's day in exactly one sentence, most serious matter first.
Use only the events and alerts given."""


def summarize_day(events: list[Event], alerts: list[Alert], gemini: Gemini | None = None) -> str:
    gemini = gemini or Gemini()
    prompt = json.dumps({"events": [e.text for e in events],
                         "alerts": [f"{a.severity}: {a.message}" for a in alerts]})
    summary = gemini.cached(SUMMARY_PROMPT, prompt, lambda text: text or None)
    if summary:
        return summary
    order = ["low", "medium", "high", "critical"]
    worst = max(alerts, key=lambda a: (order.index(a.severity), a.score), default=None)
    counts = ", ".join(f"{sum(a.severity == s for a in alerts)} {s}" for s in reversed(order))
    return (f"{len(events)} log events and {len(alerts)} alerts ({counts})"
            + (f"; most serious: {worst.message}" if worst else "."))
