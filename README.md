# Drone Security Analyst Agent

A docked drone watches one property for a day. The agent reads simulated telemetry and captioned video
frames, recognises people, vehicles, animals and packages, remembers them across the day, raises alerts,
indexes every frame and answers questions.

It works with no API key. A Gemini key adds analyst notes, a written day summary and conversational Q&A.

## Run it

Python 3.12.

```powershell
py -3.12 -m venv .venv
```

```powershell
.venv\Scripts\python -m pip install -r requirements.txt
```

```powershell
.venv\Scripts\python -m streamlit run app.py
```

The database is built on first run. On macOS or Linux use `.venv/bin/python`.

For Gemini, set `GEMINI_API_KEY`, or put `GEMINI_API_KEY = "..."` in `.streamlit/secrets.toml` (ignored by
git). `GEMINI_MODEL` overrides the default, `gemini-3.5-flash-lite`.

Command line:

```powershell
.venv\Scripts\python -m agent.pipeline --query truck
```

```powershell
.venv\Scripts\python -m agent.qa "When did the blue truck arrive?" "and when did it leave?"
```

## How it works

simulator → fusion → rule detector → memory → rules (`agent/rules.yaml`) → risk score →
incident dedupe → analyst note for high and critical alerts

Detection is rule-based, with or without a key. The Gemini detector in `agent/llm.py` is used only for the
comparison under Experiments and in tests.

| Part | What it does |
|---|---|
| `agent/memory.py` | One entity per person or vehicle across visits; baseline of the past week |
| `agent/risk.py` | Severity × night × novelty × zone sensitivity; repeats become one incident |
| `agent/index.py` | SQLite with full text search over every frame |
| `agent/qa.py` | Gemini function calling over the index, frame ids cited; keyword lookup without a key |

Scenarios and expected alerts: `data/SCENARIOS.md`.

## Tests

```powershell
.venv\Scripts\python -m pytest tests -q
```

## Experiments

- `docs/step2_probe.md`: the rule detector against wording it was not written for.
- `docs/step7_results.md`: what the acceptance tests found and how it was fixed.
- `docs/detector_eval.md` (from `scripts/eval_detectors.py`): rules against `gemini-3.5-flash-lite`. On 18
  captions with unfamiliar wording, object detection matched the labels on 12 for the rules and 17 for
  Gemini; on the 91 scripted captions, 91 and 90. The set is small and written by the same author.

## Limits

- The video is simulated: each frame is a text caption. No computer vision is run.
- Captions, labels and rules were written together, so a perfect score on the scripted day says little
  about new wording.
- The rule detector merges two objects of one type in a frame.
- One property and one day. The database is rebuilt at each start.
- Analyst notes and answers from Gemini can be wrong; check them against the cited frames.
