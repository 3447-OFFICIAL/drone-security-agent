"""Gemini features with a fake client: no key, no network."""

import json
from datetime import datetime
from types import SimpleNamespace

import pytest
from google.genai import types

from agent.index import Index
from agent.llm import Gemini, LLMDetector, analyst, summarize_day
from agent.models import Alert, Frame, Observation
from agent.pipeline import run
from agent.qa import QA

NOON = datetime.fromisoformat("2026-12-24T12:00:00+05:30")


class FakeClient:
    """Returns the queued replies in order and counts the requests."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), 0
        self.models = self

    def generate_content(self, **kwargs):
        self.requests += 1
        return self.replies.pop(0)


def said(text):
    content = types.Content(role="model", parts=[types.Part(text=text)])
    return SimpleNamespace(text=text, function_calls=None, candidates=[SimpleNamespace(content=content)])


def called(name, **args):
    call = types.FunctionCall(name=name, args=args, id="1")
    content = types.Content(role="model", parts=[types.Part(function_call=call)])
    return SimpleNamespace(text=None, function_calls=[call], candidates=[SimpleNamespace(content=content)])


def fake(tmp_path, *replies):
    return Gemini(client=FakeClient(*replies), cache_path=tmp_path / "cache.json", sleep=lambda s: None)


def observe(caption):
    return Observation(Frame("F1", NOON, "garage", caption), None)


def alert(severity):
    return Alert("A1", "loitering", severity, 100, "Person loitering.", NOON, NOON, ["F1"], "garage", "Watch.")


@pytest.fixture(scope="module")
def index(tmp_path_factory):
    with Index(tmp_path_factory.mktemp("db") / "agent.db") as db:
        run(index=db)
        yield db


def test_no_key_falls_back_everywhere(tmp_path, index):
    gemini = Gemini(key="", cache_path=tmp_path / "cache.json")
    detector = LLMDetector(gemini)
    assert detector.detect(observe("a brown dog"))[0].source == "rules"
    assert "Watch." in analyst(alert("high"), "", gemini)
    assert "1 high" in summarize_day([], [alert("high")], gemini)
    qa = QA(index, gemini)
    assert "F011" in qa.answer("When did the blue truck arrive?")
    assert "F017" in qa.answer("and when did it leave?")
    assert qa.answer("any giraffes?") == "Nothing found in the index for that question."


def test_valid_reply_is_used_and_cached(tmp_path):
    reply = json.dumps({"detections": [{"object_type": "animal", "action": "present", "confidence": 0.9,
                                        "species": "dog"}]})
    gemini = fake(tmp_path, said(reply))
    detector = LLMDetector(gemini)
    for _ in range(2):
        [found] = detector.detect(observe("a hound"))
        assert (found.source, found.zone, found.attributes) == ("llm", "garage", {"species": "dog"})
    assert gemini.client.requests == 1 and detector.fallbacks == 0


def test_bad_reply_falls_back_even_on_a_quiet_frame(tmp_path):
    detector = LLMDetector(fake(tmp_path, said('{"detections": [{"object_type": "ufo"}]}')))
    assert detector.detect(observe("empty garage")) == [] and detector.fallbacks == 1
    assert not (tmp_path / "cache.json").exists()


def test_analyst_only_for_high_and_critical(tmp_path):
    gemini = fake(tmp_path, said("Send a guard."))
    assert analyst(alert("medium"), "", gemini) == ""
    assert analyst(alert("high"), "", gemini) == analyst(alert("high"), "", gemini) == "Send a guard."
    assert gemini.client.requests == 1


def test_tool_call_then_answer_and_invented_frames_are_flagged(tmp_path, index):
    qa = QA(index, fake(tmp_path, called("query_by_object", term="truck"), said("Arrived 08:15 (F011, F999).")))
    text = qa.answer("When did the truck arrive?")
    assert "Unverified" in text and "F999" in text.split("Unverified")[1] and "F011" not in text.split("[")[1]
    assert qa.run_tool("query_by_time", {"start": "soon", "end": "later"})["error"]
