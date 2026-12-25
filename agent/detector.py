"""Turn a captioned Observation into Detections with keyword and regex rules."""

import re
from typing import Protocol

from agent.models import Detection, Observation

COLOURS = "blue|white|grey|black|red|silver|brown|green"
VEHICLES = r"pickup|truck|van|sedan|hatchback|car|suv|f-?150"
PEOPLE = r"person|people|someone|man|men|woman|women|guy|courier|intruder"
ANIMALS = r"dog|cat|bird|squirrel|moth"
PACKAGES = r"package|parcel|box"
# Cancel only the negated nouns, never the rest of the clause: a missed person is the worst error.
NOUNS = rf"(?:{PEOPLE}|{VEHICLES}|vehicle|{ANIMALS}|{PACKAGES})s?"
NEGATED = re.compile(rf"\bno (?:[\w-]+ )?{NOUNS}(?: (?:or|and) {NOUNS})*\b")

# First match wins, so order matters.
VEHICLE_ACTIONS = {
    "leaving": r"exiting|leaving|leaves|drives off|pulls away|revers\w+|back(?:s|ing) out|heading out",
    "parked": r"parked|parks|parking(?! (?:bays|area))|still sitting",
    "entering": r"entering|arriv\w+|rolling through|pulls into|turning in|up the driveway",
}
PERSON_ACTIONS = {
    "climbing": r"climb\w*|scaling|scales",
    "trying_door": r"trying the (?:handle|door)",
    "dropping": r"drops|dropping",
    "loitering": r"loitering|lingering|pacing|waiting|standing",
}
CAPTION_ZONES = {
    "warehouse_door": "warehouse",
    "perimeter_fence": "fence|perimeter",
    "main_gate": "main gate",
    "garage": "garage",
    "driveway": "driveway",
    "backyard": "back ?yard",
    "parking": "parking (?:bays|area)",
}


class Detector(Protocol):
    """Anything that can recognise objects in an Observation."""

    def detect(self, observation: Observation) -> list[Detection]: ...


def _find(pattern: str, text: str) -> re.Match[str] | None:
    return re.search(rf"\b(?:{pattern})\b", text)


def _colour_of(nouns: str, text: str) -> str | None:
    """A colour counts only when its noun follows within three words."""
    match = _find(rf"({COLOURS})(?=(?:[\s-]+[\w-]+){{0,3}}?[\s-]+\(?(?:{nouns})s?\b)", text)
    return match.group(1) if match else None


def _action(actions: dict[str, str], text: str) -> str:
    return next((name for name, pattern in actions.items() if _find(pattern, text)), "present")


class RuleDetector:
    """Keyword and regex detector. At most one detection per object type per frame.

    ponytail: two vehicles (or people) in one caption merge into one; split on clauses if it happens.
    """

    def detect(self, observation: Observation) -> list[Detection]:
        text = NEGATED.sub("", observation.frame.description.lower().replace("gray", "grey"))
        found: list[tuple[str, dict, str]] = []

        if _find(rf"(?:{VEHICLES})s?", text):
            attrs = {}
            if colour := _colour_of(VEHICLES, text):
                attrs["colour"] = colour
            if _find(r"f-?150|ford pickup", text):
                attrs |= {"make": "Ford", "model": "F-150", "class": "pickup"}
            elif kind := _find("pickup|van|sedan|hatchback|truck", text):
                attrs["class"] = kind.group()
            found.append(("vehicle", attrs, _action(VEHICLE_ACTIONS, text)))

        if _find(rf"(?:{PEOPLE})s?", text):
            worn = re.findall(rf"\b(?:(?:dark|{COLOURS}) )?(?:hoodie|jacket|backpack)\b", text)
            attrs = {"clothing": ", ".join(worn)} if worn else {}
            found.append(("person", attrs, _action(PERSON_ACTIONS, text)))

        if animal := _find(rf"({ANIMALS})s?", text):
            attrs = {"species": animal.group(1)}
            if colour := _colour_of(animal.group(1), text):
                attrs["colour"] = colour
            found.append(("animal", attrs, "present"))

        if _find(PACKAGES, text):
            found.append(("package", {}, "present"))

        zone = self._zone(observation, text)
        return [
            Detection(
                frame_id=observation.frame.frame_id,
                ts=observation.frame.ts,
                object_type=object_type,
                attributes=attrs,
                action=action,
                zone=zone,
                confidence=self._confidence(attrs, action),
                source="rules",
            )
            for object_type, attrs, action in found
        ]

    @staticmethod
    def _zone(observation: Observation, text: str) -> str:
        """Telemetry first, then the caption, then the frame's camera zone."""
        if observation.telemetry:
            return observation.telemetry.zone
        named = (zone for zone, pattern in CAPTION_ZONES.items() if _find(pattern, text))
        return next(named, observation.frame.camera_zone)

    @staticmethod
    def _confidence(attrs: dict, action: str) -> float:
        """0.5 for the object type, more for each thing that matched."""
        weights = {"colour": 0.15, "make": 0.15, "clothing": 0.15, "species": 0.15, "class": 0.1}
        score = 0.5 + sum(w for key, w in weights.items() if key in attrs) + (0.1 if action != "present" else 0)
        return round(min(score, 1.0), 2)
