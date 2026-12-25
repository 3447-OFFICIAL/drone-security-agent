"""Streamlit dashboard for the Drone Security Analyst Agent. Run: streamlit run app.py"""

import json
import os
import time
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import pydeck as pdk
import streamlit as st

from agent import llm
from agent.index import Index
from agent.memory import display_name
from agent.pipeline import run, window
from agent.qa import QA
from agent.risk import merge_incidents
from agent.simulator import DAY_FILE, load_day

ROOT = Path(__file__).resolve().parent
DB = ROOT / "data" / "app.db"
END = 24 * 60  # playhead is minutes after 06:00
COLOUR = {"critical": "red", "high": "orange", "medium": "violet", "low": "blue"}
EXAMPLES = ["What vehicles came today?", "Show all truck events", "What happened after midnight?"]

st.set_page_config(page_title="Drone Security Analyst", page_icon="🛸", layout="wide")

# Streamlit Cloud secrets, made visible to the agent code.
for name in ("GEMINI_API_KEY", "GEMINI_MODEL"):
    try:
        os.environ.setdefault(name, str(st.secrets[name]))
    except Exception:  # no secrets file, or no such secret: both are normal
        pass


def gemini() -> llm.Gemini:
    """Short timeout and one retry, so a slow model cannot freeze the page."""
    return llm.Gemini(waits=(2,), timeout_ms=20_000)


@st.cache_resource  # not cache_data: the slider formats 1441 labels and must not copy the day each time
def recorded():
    frames, telemetry = load_day()
    zones = json.loads(DAY_FILE.read_text(encoding="utf-8"))["property"]["zones"]
    return frames, telemetry, zones


def day_start() -> datetime:
    return recorded()[0][0].ts.replace(hour=6, minute=0, second=0, microsecond=0)


def moment(minute: int) -> datetime:
    return day_start() + timedelta(minutes=minute, seconds=59)


@st.cache_data(show_spinner=False, max_entries=300)
def replay(minute: int):
    """Everything the agent knew at that moment, so nothing from the future leaks in."""
    alerts, tracker = run(until=moment(minute))
    entities = [
        {"ID": e.entity_id, "Entity": display_name(e.object_type, tracker.attributes[e.entity_id]),
         "Type": e.object_type, "First": f"{e.first_seen:%H:%M}", "Last": f"{e.last_seen:%H:%M}",
         "Visits": e.visits, "Dwell (min)": round(e.total_dwell_s / 60, 1),
         "Zones": ", ".join(z.replace("_", " ") for z in e.zones)}
        for e in tracker.entities.values()
    ]
    return alerts, tracker.events, entities


@st.cache_resource(show_spinner="Building the index for the day…")
def full_day():
    """Built once per server process: the database, the day summary and the analyst notes."""
    DB.unlink(missing_ok=True)
    with Index(DB) as index:
        alerts, tracker = run(index=index)
    model = gemini()
    notes = {}
    for a in alerts:
        summary = tracker.context_for(a.entity_id) if a.entity_id else ""
        if note := llm.analyst(a, llm.alert_context(a, alerts, summary), model):
            notes[a.alert_id] = (a.ts_end, note)
    return llm.summarize_day(tracker.events, alerts, model), notes


def clock(minute: int) -> str:
    return f"{moment(minute):%d %b %H:%M}"


def set_state(**values) -> None:
    st.session_state.update(values)


# --- playback state -----------------------------------------------------------------------------
state = st.session_state
state.setdefault("minute", END)  # open on the whole day, not an empty dashboard
state.setdefault("playing", False)
state.setdefault("speed", 10)
if state.playing:  # move the playhead before the slider widget exists
    now = time.time()
    state.carry = state.get("carry", 0.0) + min(now - state.get("tick", now), 3) * state.speed
    state.tick = now
    state.minute = min(END, state.minute + int(state.carry))
    state.carry -= int(state.carry)
    if state.minute >= END:
        state.playing = False

with st.sidebar:
    st.title("🛸 Drone Security")
    left, middle, right = st.columns(3)
    left.button("Play", on_click=set_state, width="stretch",
                kwargs={"playing": True, "tick": time.time(), "minute": 0 if state.minute >= END else state.minute})
    middle.button("Pause", on_click=set_state, kwargs={"playing": False}, width="stretch")
    right.button("Reset", on_click=set_state, kwargs={"playing": False, "minute": 0}, width="stretch")
    st.slider("Speed (simulated minutes per second)", 1, 60, key="speed")
    st.select_slider("Time", options=range(END + 1), format_func=clock, key="minute")
    if llm.api_key():
        st.success("Gemini: key found", icon="✨")
    else:
        st.info("Gemini: off (rules and templates)", icon="🧩")

summary, notes = full_day()
alerts, events, entities = replay(state.minute)
frames, telemetry, zones = recorded()
now = moment(state.minute)
seen = [f for f in frames if f.ts <= now]

st.markdown(f"##### {summary}")
st.caption(f"Summary of the whole day. Everything marked “up to now” shows {clock(state.minute)}.")
cards = st.columns(4)
cards[0].metric("Frames processed", len(seen))
cards[1].metric("Entities", len(entities))
cards[2].metric("Open alerts", len(alerts), help="Incidents raised so far; nothing is auto-resolved.")
cards[3].metric("Critical alerts", sum(a.severity == "critical" for a in alerts))

tabs = st.tabs(["Live", "Alerts", "Event log", "Frame index", "Ask the agent", "Entities", "Experiments"])
live, alerts_tab, log_tab, search_tab, ask_tab, entity_tab, experiment_tab = tabs

with live:
    info, chart = st.columns([2, 3])
    reading = next((t for t in reversed(telemetry) if t.ts <= now), None)
    with info:
        if seen:
            st.markdown(f"#### {seen[-1].ts:%H:%M} · {seen[-1].camera_zone.replace('_', ' ')}")
            st.info(seen[-1].description, icon="🎥")
        else:
            st.info("No frames yet.")
        if reading:
            a, b, c = st.columns(3)
            a.metric("Altitude", f"{reading.altitude_m:.0f} m", "docked" if reading.altitude_m == 0 else "airborne",
                     delta_color="off")
            b.metric("Battery", f"{reading.battery_pct:.0f}%")
            c.metric("Wind (km/h)", f"{reading.wind_kmh:.0f}")
        st.markdown("**Latest events** (up to now)")
        for event in reversed(events[-6:]):
            st.write(event.text)
    with chart:
        points = [{"name": z.replace("_", " "), "lat": p[0], "lon": p[1]} for z, p in zones.items()]
        layers = [
            pdk.Layer("ScatterplotLayer", points, get_position="[lon, lat]", get_radius=6,
                      get_fill_color=[90, 130, 200, 140]),
            pdk.Layer("TextLayer", points, get_position="[lon, lat]", get_text="name", get_size=13,
                      get_color=[235, 235, 245], get_pixel_offset=[0, -16]),
        ]
        if reading:
            drone = [{"name": "drone", "lat": reading.lat, "lon": reading.lon}]
            layers.append(pdk.Layer("ScatterplotLayer", drone, get_position="[lon, lat]", get_radius=5,
                                    get_fill_color=[255, 90, 60, 255], stroked=True,
                                    get_line_color=[255, 255, 255]))
        view = pdk.ViewState(latitude=18.5201, longitude=73.8501, zoom=17.4)
        st.pydeck_chart(pdk.Deck(layers=layers, initial_view_state=view), height=460)
        st.caption("Blue: zones. Orange: drone.")

with alerts_tab:
    merged = st.toggle("Merge alerts about the same person or vehicle")
    shown = merge_incidents(alerts, timedelta(minutes=10)) if merged else alerts
    if not shown:
        st.info("No alerts up to now.")
    for a in sorted(shown, key=lambda x: x.ts_start, reverse=True):
        with st.container(border=True):
            st.markdown(f":{COLOUR[a.severity]}-background[**{a.severity.upper()}**] **{a.message}**")
            st.caption(f"{a.ts_start:%H:%M} to {a.ts_end:%H:%M} · rule `{a.rule}` · score {a.score:.0f} · "
                       f"frames: {', '.join(a.frame_ids) or 'telemetry'}")
            st.write(f"Why: {a.reasoning}")
            done, note = notes.get(a.alert_id, (None, None))
            if note and done <= now:  # the note describes the finished incident
                st.markdown(f"**Analyst:** {note}")
            else:
                st.markdown(f"**Recommended:** {a.recommendation}")

with log_tab:
    text = st.text_input("Filter (up to now)", placeholder="F150, main gate, visit 2…")
    rows = [{"Time": f"{e.ts:%H:%M}", "Entity": e.entity_id, "Frame": e.frame_id, "Event": e.text} for e in events]
    rows = [r for r in rows if text.lower() in r["Event"].lower()]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height=480)

with search_tab, Index(DB) as index:
    st.caption("Searches the whole day.")
    mode = st.radio("Search by", ["Object or words", "Zone", "Time range"], horizontal=True)
    if mode == "Zone":
        found = index.query_by_zone(st.selectbox("Zone", list(zones)))
    elif mode == "Time range":
        a, b = st.columns(2)
        start = a.time_input("From", datetime(2026, 1, 1, 23, 30).time())
        end = b.time_input("To", datetime(2026, 1, 1, 0, 30).time())
        found = index.query_by_time(*window(f"{start:%H:%M}", f"{end:%H:%M}"))
    else:
        term = st.text_input("Object or words", "truck")
        found = index.query_by_object(term) or index.full_text(term)
    st.write(f"{len(found)} matching frames")
    st.dataframe(
        pd.DataFrame([{"Time": f"{f['ts']:%H:%M}", "Frame": f["frame_id"], "Zone": f["zone"],
                       "Description": f["description"]} for f in found]),
        hide_index=True, width="stretch",
    )

with ask_tab, Index(DB) as index:
    st.caption("Answers cover the whole day and cite frame ids and times.")
    if "qa" not in state:
        state.qa, state.chat, state.pending = QA(index, gemini()), [], []
    state.qa.index = index  # a fresh connection for this script thread

    def ask(question: str = "") -> None:
        """Runs before the script body, so a fast second question cannot cancel the first."""
        state.pending.append(question or state.ask)

    for column, example in zip(st.columns(len(EXAMPLES)), EXAMPLES):
        column.button(example, width="stretch", on_click=ask, args=(example,))
    history = st.container()
    st.chat_input("Ask about the day", key="ask", on_submit=ask)
    # A new submission restarts the script mid-answer, so a question leaves the queue only once answered.
    while state.pending:
        with st.spinner(f"Looking: {state.pending[0]}"):
            reply = state.qa.answer(state.pending[0])
        state.chat += [("user", state.pending.pop(0)), ("assistant", reply)]
    with history:
        for role, message in state.chat:
            with st.chat_message(role):
                st.markdown(message.replace("\n", "  \n"))

with entity_tab:
    st.caption("Tracked up to now.")
    st.dataframe(pd.DataFrame(entities), hide_index=True, width="stretch", height=460)

with experiment_tab:
    report = ROOT / "docs" / "detector_eval.md"
    if report.exists():
        st.markdown(report.read_text(encoding="utf-8"))
    else:
        st.info("The rules-versus-Gemini comparison has not been run yet. The wording probe is below.")
        probe = ROOT / "docs" / "step2_probe.md"
        if probe.exists():
            st.markdown(probe.read_text(encoding="utf-8"))

if state.playing:
    time.sleep(1)
    st.rerun()
