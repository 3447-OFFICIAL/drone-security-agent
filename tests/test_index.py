"""The SQLite index: idempotent ingest and queries over the scripted day."""

import pytest

from agent.index import Index
from agent.pipeline import run, window

TABLES = ("frames", "detections", "entities", "events", "alerts", "search")


def contents(index):
    return {t: sorted(map(tuple, index.db.execute(f"SELECT * FROM {t}")), key=repr) for t in TABLES}


@pytest.fixture(scope="module")
def index(tmp_path_factory):
    with Index(tmp_path_factory.mktemp("db") / "agent.db") as db:
        run(index=db)
        yield db


def test_rerun_changes_nothing(index):
    before = contents(index)
    assert {t: len(rows) for t, rows in before.items()} == {
        "frames": 91, "detections": 41, "entities": 11, "events": 20, "alerts": 12, "search": 91}
    run(index=index)
    assert contents(index) == before


def test_synonyms_search_detections_not_captions(index):
    trucks = [m["frame_id"] for m in index.query_by_object("truck")]
    assert len(trucks) == 14
    for term in ("pickup", "F150", "F-150", "trucks"):
        assert [m["frame_id"] for m in index.query_by_object(term)] == trucks
    assert len(index.query_by_object("car")) == 6
    people = index.query_by_object("man")
    assert len(people) == 8 and len(index.query_by_object("people")) == 8


def test_time_zone_entity_and_alert_queries(index):
    assert len(index.query_by_time(*window("23:30", "00:30"))) == 5
    assert {f["zone"] for f in index.query_by_zone("garage")} == {"garage"}
    assert index.get_entity("E003").visits == 3 and index.get_entity("E999") is None
    assert len(index.get_alerts("high")) == 7 and len(index.get_alerts()) == 12


def test_full_text_takes_punctuation(index):
    assert len(index.full_text("F-150")) == 14
    assert index.full_text('hoodie "gate') and index.full_text("") == []
