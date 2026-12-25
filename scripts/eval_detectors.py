"""Run both detectors on every frame and report agreement and accuracy per field.

Run from the repo root: .venv/Scripts/python -m scripts.eval_detectors
"""

import json
import sys
from datetime import date, datetime
from pathlib import Path

from agent.detector import RuleDetector
from agent.llm import Gemini, LLMDetector
from agent.models import Frame, Observation
from agent.simulator import simulate

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "docs" / "detector_eval.md"
FIELDS = ("colour", "make", "action", "zone")
APPLIES = {"colour": ("vehicle", "animal"), "make": ("vehicle",)}  # action and zone apply to every type


def scripted() -> list[tuple[Observation, list[tuple]]]:
    labels = json.loads((ROOT / "data" / "detector_labels.json").read_text(encoding="utf-8"))
    return [(o, [(t, a, attrs, o.frame.camera_zone) for t, a, attrs in labels.get(o.frame.frame_id, [])])
            for o in simulate()]


def unfamiliar() -> list[tuple[Observation, list[tuple]]]:
    rows = json.loads((ROOT / "data" / "heldout_captions.json").read_text(encoding="utf-8"))["captions"]
    ts = datetime.fromisoformat("2026-12-24T12:00:00+05:30")
    return [(Observation(Frame(f"H{i:02d}", ts, zone, text), None), [(t, a, attrs, zone) for t, a, attrs in want])
            for i, (zone, text, want) in enumerate(rows, start=1)]


def as_tuples(detections: list) -> list[tuple]:
    return [(d.object_type, d.action, d.attributes, d.zone) for d in detections]


def value(item: tuple, field: str) -> str | None:
    kind, action, attrs, zone = item
    return {"action": action, "zone": zone}.get(field) or attrs.get(field)


def compare(left: list[list[tuple]], right: list[list[tuple]]) -> dict[str, tuple[int, int]]:
    """(matching, total) per field. Objects are paired by type within a frame."""
    counts = {key: [0, 0] for key in ("object (all frames)", "object (frames with objects)", *FIELDS)}
    for a, b in zip(left, right):
        same = sorted(x[0] for x in a) == sorted(x[0] for x in b)
        counts["object (all frames)"][0] += same
        counts["object (all frames)"][1] += 1
        if a or b:
            counts["object (frames with objects)"][0] += same
            counts["object (frames with objects)"][1] += 1
        unpaired = list(b)
        for x in a:
            y = next((y for y in unpaired if y[0] == x[0]), None)
            if y is None:
                continue
            unpaired.remove(y)
            for field in FIELDS:
                if x[0] in APPLIES.get(field, (x[0],)):
                    counts[field][0] += value(x, field) == value(y, field)  # both empty agrees
                    counts[field][1] += 1
    return {key: tuple(pair) for key, pair in counts.items()}


def cell(pair: tuple[int, int]) -> str:
    matching, total = pair
    return f"{matching}/{total} ({100 * matching / total:.0f}%)" if total else "n/a"


def short(items: list[tuple]) -> str:
    return "; ".join(f"{t} {a} {' '.join(attrs.values())}".strip() for t, a, attrs, _ in items) or "nothing"


def section(title: str, data: list, rules: RuleDetector, llm: LLMDetector) -> list[str]:
    truth, by_rules, by_llm, rows = [], [], [], []
    for observation, want in data:
        r, m = as_tuples(rules.detect(observation)), as_tuples(llm.detect(observation))
        truth.append(want)
        by_rules.append(r)
        by_llm.append(m)
        if sorted(r, key=repr) != sorted(m, key=repr):
            rows.append(f"| {observation.frame.frame_id} | {observation.frame.description} | {short(want)} "
                        f"| {short(r)} | {short(m)} |")
        print(".", end="", flush=True)
    tables = [compare(by_rules, by_llm), compare(truth, by_rules), compare(truth, by_llm)]
    return [
        f"## {title} ({len(data)} captions)", "",
        "| Field | Rules vs LLM (agreement) | Rules vs labels | LLM vs labels |", "|---|---|---|---|",
        *[f"| {key} | {' | '.join(cell(t[key]) for t in tables)} |" for key in tables[0]],
        "", f"### Disagreements: {len(rows)}", "",
        "| Frame | Caption | Label | Rules | LLM |", "|---|---|---|---|---|", *rows, "",
    ]


def main() -> None:
    gemini = Gemini()
    if not gemini.available:
        sys.exit("No GEMINI_API_KEY: comparing would only compare the rules with themselves. Nothing written.")
    rules, llm = RuleDetector(), LLMDetector(gemini)
    body = section("Scripted day", scripted(), rules, llm) + section("Unfamiliar wording", unfamiliar(), rules, llm)
    if llm.fallbacks:
        sys.exit(f"\n{llm.fallbacks} frames fell back to the rules; nothing written. Run again to resume from cache.")
    head = [
        "# Detector evaluation", "",
        f"Model `{gemini.model}`, run {date.today()}, temperature 0, 0 fallbacks.", "",
        "- Captions, labels and rules for the scripted day were all written by Claude, and the rules were "
        "built around those captions, so their scripted score is not evidence of generalisation.",
        "- The unfamiliar captions were also written and labelled by Claude, after the rules were frozen. "
        "The LLM prompt was written by the same author in the same sitting.",
        "- Fields other than object are scored only where both sides found the same object type, so read "
        "them together with the object score. Two empty values count as agreement.",
        "- Zone is set from telemetry (or the camera) for both detectors, so it agrees by construction.",
        "- Clothing and species are not scored. Labels were not changed after seeing results.", "",
    ]
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text("\n".join(head + body), encoding="utf-8")
    print(f"\nwrote {REPORT}")


if __name__ == "__main__":
    main()
