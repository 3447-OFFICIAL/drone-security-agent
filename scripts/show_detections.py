"""Print detections for the first 15 frames, then every frame that disagrees with the hand labels.

Run from the repo root: .venv/Scripts/python -m scripts.show_detections
"""

import json
from pathlib import Path

from agent.detector import RuleDetector
from agent.simulator import simulate

LABELS = Path(__file__).resolve().parent.parent / "data" / "detector_labels.json"


def mismatches() -> list[str]:
    """Compare type, action, attributes and zone for every frame."""
    labels = json.loads(LABELS.read_text(encoding="utf-8"))
    detector, wrong = RuleDetector(), []
    for obs in simulate():
        frame = obs.frame
        want = sorted([t, a, attrs, frame.camera_zone] for t, a, attrs in labels.get(frame.frame_id, []))
        got = sorted([d.object_type, d.action, d.attributes, d.zone] for d in detector.detect(obs))
        if want != got:
            wrong.append(
                f"{frame.frame_id} {frame.description!r}\n"
                f"    want {[w[:3] for w in want]}\n    got  {[g[:3] for g in got]}"
            )
    return wrong


def main() -> None:
    detector = RuleDetector()
    for obs, _ in zip(simulate(), range(15)):
        frame = obs.frame
        print(f"{frame.frame_id} {frame.ts:%H:%M} {frame.camera_zone:16} {frame.description}")
        for d in detector.detect(obs):
            attrs = " ".join(f"{k}={v}" for k, v in d.attributes.items())
            print(f"      -> {d.object_type} {d.action} [{attrs}] zone={d.zone} conf={d.confidence}")
    wrong = mismatches()
    print(f"\nWrong captions: {len(wrong)} of 91")
    print("\n".join(wrong))


if __name__ == "__main__":
    main()
