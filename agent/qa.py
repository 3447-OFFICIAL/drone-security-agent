"""Answer questions from the index: Gemini function calling, or a keyword lookup without it.

python -m agent.qa "When did the blue truck arrive?" "and when did it leave?"
"""

import re
import sys

from google.genai import types

from agent.index import DEFAULT_DB, SEVERITIES, Index
from agent.llm import COLOURS, Gemini
from agent.pipeline import window

SYSTEM = """You answer questions about one property's surveillance day (24 December 06:00 to
25 December 06:00, local time) for its owner. Call the tools and answer only from their results.
Cite the frame ids and times behind every statement, like (F011, 08:15). Telemetry alerts have no
frame; cite their time. If the results do not contain the answer, say you found nothing. Never guess."""

MAX_ROUNDS = 5
MAX_ROWS = 60


def _tool(name: str, description: str, **params: str) -> types.FunctionDeclaration:
    return types.FunctionDeclaration(
        name=name, description=description,
        parameters_json_schema={"type": "object", "required": list(params),
                                "properties": {k: {"type": "string", "description": v} for k, v in params.items()}},
    )


TOOLS = types.Tool(function_declarations=[
    _tool("query_by_time", "Frames between two clock times; may cross midnight.",
          start="HH:MM, 24 hour", end="HH:MM, 24 hour"),
    _tool("query_by_object", "Detections, log lines and alerts for an object.",
          term="truck, car, van, person, dog, package, vehicle or animal"),
    _tool("query_by_zone", "Frames of one zone.",
          zone="main_gate, garage, driveway, backyard, perimeter_fence, parking or warehouse_door"),
    _tool("get_entity", "One tracked entity: first and last seen, visits, zones, dwell.", entity_id="e.g. E003"),
    _tool("get_alerts", "Alerts at or above a severity.", min_severity="low, medium, high or critical"),
])


def _row(item: dict, *extra: str) -> dict:
    row = {"frame_id": item["frame_id"], "time": f"{item['ts']:%d %b %H:%M}", "zone": item["zone"],
           "description": item["description"]}
    return row | {key: item[key] for key in extra}


class QA:
    """One conversation. Keeps a short history so follow-ups have something to refer to."""

    def __init__(self, index: Index, gemini: Gemini | None = None) -> None:
        self.index = index
        self.gemini = gemini or Gemini()
        self.turns: list[list] = []  # contents of the last few exchanges
        self.seen_frames: set[str] = set()
        self.last_term = ""

    def run_tool(self, name: str, args: dict) -> dict:
        """Errors come back as data so the model can correct itself."""
        try:
            if name == "query_by_time":
                result = {"frames": [_row(f) for f in
                                     self.index.query_by_time(*window(args["start"], args["end"]))]}
            elif name == "query_by_object":
                matches = self.index.query_by_object(args["term"])
                keys = {(m["day"], m["entity_id"]) for m in matches}
                result = {
                    "detections": [_row(m, "action", "entity_id", "attributes") for m in matches],
                    "log": [e["text"] for e in self.index.events_for(keys)],
                    "alerts": [self._alert(a) for a in self.index.get_alerts() if a.entity_id in {k[1] for k in keys}],
                }
            elif name == "query_by_zone":
                result = {"frames": [_row(f) for f in self.index.query_by_zone(args["zone"])]}
            elif name == "get_entity":
                entity = self.index.get_entity(args["entity_id"])
                result = {"entity": entity and {
                    "signature": entity.signature, "first_seen": f"{entity.first_seen:%H:%M}",
                    "last_seen": f"{entity.last_seen:%H:%M}", "visits": entity.visits, "zones": entity.zones,
                    "dwell_minutes": round(entity.total_dwell_s / 60, 1)}}
            elif name == "get_alerts":
                result = {"alerts": [self._alert(a) for a in self.index.get_alerts(args["min_severity"])]}
            else:
                return {"error": f"no tool called {name}"}
        except (KeyError, ValueError, TypeError) as error:
            return {"error": f"bad arguments: {error}"}
        for key, value in result.items():
            if isinstance(value, list):
                self.seen_frames |= {f for row in value if isinstance(row, dict)
                                     for f in [row.get("frame_id"), *row.get("frame_ids", [])] if f}
                result[key] = value[:MAX_ROWS]
        return result

    @staticmethod
    def _alert(a) -> dict:
        return {"time": f"{a.ts_start:%d %b %H:%M}", "severity": a.severity, "rule": a.rule,
                "message": a.message, "frame_ids": a.frame_ids}

    def answer(self, question: str) -> str:
        text = self._ask_model(question) if self.gemini.available else None
        if text is None:
            return self._lookup(question)
        unknown = sorted(set(re.findall(r"\bF\d{3}\b", text)) - self.seen_frames)
        return text + (f"\n[Unverified frame ids, not in any tool result: {', '.join(unknown)}]" if unknown else "")

    def _ask_model(self, question: str) -> str | None:
        turn = [types.Content(role="user", parts=[types.Part(text=question)])]
        for round_number in range(MAX_ROUNDS):
            # The first round must call a tool, so no answer comes from memory.
            mode = "ANY" if round_number == 0 else "AUTO"
            config = types.GenerateContentConfig(
                system_instruction=SYSTEM, temperature=0, tools=[TOOLS],
                tool_config=types.ToolConfig(function_calling_config=types.FunctionCallingConfig(mode=mode)),
            )
            response = self.gemini.call([c for t in self.turns for c in t] + turn, config)
            if response is None:
                return None
            calls = response.function_calls
            if not calls:
                if not response.text:
                    return None
                turn.append(response.candidates[0].content)
                self.turns = [*self.turns, turn][-4:]
                return response.text.strip()
            turn.append(response.candidates[0].content)  # unchanged: it can carry thought signatures
            turn.append(types.Content(role="user", parts=[
                types.Part.from_function_response(name=c.name, response=self.run_tool(c.name, c.args or {}), id=c.id)
                for c in calls
            ]))
        return None

    def _lookup(self, question: str) -> str:
        """No model: match times, alerts, zones or object words, and list what the index holds."""
        q = question.lower()
        clocks = re.findall(r"\b\d{1,2}:\d{2}\b", q)
        lines: list[str] = []
        if "after midnight" in q:
            clocks = ["00:00", "05:59"]
        words = re.findall(r"[a-z0-9-]+", q)
        zone = next((z for z in ("main_gate", "garage", "driveway", "backyard", "perimeter_fence", "parking",
                                 "warehouse_door") if z.replace("_", " ") in q), None)
        term = next((w for w in words if w not in ("it", "they") and self.index.query_by_object(w)), "")
        if not term and re.search(r"\b(it|he|she|they)\b", q):
            term = self.last_term
        if len(clocks) == 2:
            found = self.run_tool("query_by_time", {"start": clocks[0].zfill(5), "end": clocks[1].zfill(5)})
            lines = [f"{r['time']} {r['frame_id']}: {r['description']}" for r in found.get("frames", [])]
        elif "alert" in q:
            level = next((s for s in SEVERITIES if s in words), "low")
            lines = [f"{a.ts_start:%H:%M} {a.severity}: {a.message}" for a in self.index.get_alerts(level)]
        elif term:
            colour = next((w for w in words if w in COLOURS), None)
            matches = self.index.query_by_object(term)
            if colour:
                matches = [m for m in matches if m["attributes"].get("colour") == colour]
            asks_when = "when" in words  # "what came today" must not filter by action
            if asks_when and re.search(r"\b(leave|left|leaving)\b", q):
                matches = [m for m in matches if m["action"] == "leaving"]
            elif asks_when and re.search(r"\b(arrive|arrived|enter|entered|come|came)\b", q):
                matches = [m for m in matches if m["action"] == "entering"]
            self.last_term = term
            lines = [f"{m['ts']:%H:%M} {m['frame_id']} {m['action']} at {m['zone']}: {m['description']}"
                     for m in matches]
        elif zone:
            lines = [f"{f['ts']:%H:%M} {f['frame_id']}: {f['description']}" for f in self.index.query_by_zone(zone)]
        return "\n".join(lines) if lines else "Nothing found in the index for that question."


def main() -> None:
    with Index(DEFAULT_DB) as index:
        qa = QA(index)
        for question in sys.argv[1:]:
            print(f"\n> {question}\n{qa.answer(question)}", flush=True)


if __name__ == "__main__":
    main()
