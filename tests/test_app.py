"""The dashboard loads and plays without a Gemini key or network."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import agent.llm

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture
def app(monkeypatch, tmp_path):
    monkeypatch.setattr(agent.llm, "api_key", lambda: "")
    monkeypatch.setattr(agent.llm.Gemini.__init__, "__defaults__",
                        (None, None, tmp_path / "cache.json", *agent.llm.Gemini.__init__.__defaults__[3:]))
    return AppTest.from_file(APP, default_timeout=60).run()


def metrics(app):
    return {m.label: m.value for m in app.metric}


def test_loads_whole_day(app):
    assert not app.exception
    assert len(app.tabs) == 7
    assert (metrics(app)["Frames processed"], metrics(app)["Open alerts"], metrics(app)["Critical alerts"]) == (
        "91", "12", "3")


def test_reset_scrub_and_no_future_leak(app):
    app.sidebar.button[2].click().run()
    assert metrics(app)["Frames processed"] == "0"
    app.sidebar.select_slider[0].set_value(18 * 60).run()  # 00:00, before loitering fires at 00:03
    assert not app.exception
    assert not any("loitering" in c.value for c in app.caption)


def test_example_question_answers_offline(app):
    next(b for b in app.button if b.label == "Show all truck events").click().run()
    assert not app.exception
    assert any("F011" in m.value for m in app.markdown)


def test_queued_question_is_not_lost(app):
    app.session_state["pending"] = ["Show all truck events", "and when did it leave?"]
    app.run()
    assert [role for role, _ in app.session_state["chat"]] == ["user", "assistant"] * 2
    assert not app.session_state["pending"]
