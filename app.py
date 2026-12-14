# app.py
# Web interface for the ward directory assistant, built with Streamlit.
# It uses exactly the same agent, safeguards and records as main.py, so the interface only changes how results are shown.
# The page runs on this PC and opens in the browser, so it still works when the network is down and only local Gemma is available.
# The sidebar shows the mode, the directory export time and the freshness date, so the administrator always knows what an answer is based on.
#
# Run from the project folder: streamlit run app.py

from datetime import date

import streamlit as st

import config
from core.agent import DirectoryAgent
from core.directory import Directory
from core.freshness import format_date
from core.models import MODES, build_clients
from core.outcomes import (
    ANSWER, CLARIFICATION, HEADINGS, REFUSAL, STOPPED, VERIFICATION, answer_or_verification,
)

# Example requests shown as buttons, covering both use cases and the main safeguards
EXAMPLES = [
    "the nursing home in Bishopstown",
    "who is the registrar for the stroke consultant",
    "Dr Murphy's registrar",
    "Okview nursing hom",
    "Lee Valley home care",
    "registrar for Dr Hennessy",
]

# Streamlit box style for each kind of outcome, so warnings look different from verified answers
BOX_STYLES = {
    ANSWER: st.success,
    VERIFICATION: st.warning,
    CLARIFICATION: st.info,
    REFUSAL: st.error,
    STOPPED: st.error,
}


@st.cache_resource
def load_directory():
    # Loads the directory once and reuses it, since Streamlit reruns this file after every click
    return Directory.load()


def get_agent(directory, mode):
    # Builds a new agent only when the mode changes, so model clients are not recreated on every click
    if st.session_state.get("agent_mode") != mode:
        st.session_state.agent = DirectoryAgent(directory, clients=build_clients(mode))
        st.session_state.agent_mode = mode
    return st.session_state.agent


def show_sidebar(directory):
    # Mode selection and the information every answer depends on
    st.sidebar.title("Settings")
    mode = st.sidebar.selectbox("Mode", list(MODES.keys()), format_func=lambda key: MODES[key])

    exported = directory.exported_at
    st.sidebar.markdown("**Directory copy exported**")
    st.sidebar.write(f"{format_date(exported)} at {exported:%H:%M}" if exported else "Unknown")
    st.sidebar.markdown("**Freshness checked as of**")
    st.sidebar.write(f"{format_date(date.fromisoformat(config.TEST_TODAY))} (fixed test date)")
    st.sidebar.markdown("**Records**")
    st.sidebar.write(f"{len(directory.records)} fictional records")

    show_steps = st.sidebar.checkbox("Show how the agent reached each answer", value=True)
    if st.sidebar.button("Clear history"):
        st.session_state.history = []
    return mode, show_steps


def show_record(record, outcome):
    # Shows contact details from the stored record, with its source and freshness
    with st.container(border=True):
        st.markdown(f"**{record.display_name()}**")
        for line in record.contact_lines():
            st.write(line)
        freshness = outcome.freshness.get(record.id)
        st.caption(f"Source: {record.source}" + (f" · {freshness.summary()}" if freshness else ""))


def show_outcome(outcome, entry_index=None, directory=None, agent=None):
    # Shows the outcome in a coloured box with a clear heading
    # An answer's details are already on the record card, so its box just confirms the record passed the checks
    message = "Fresh and complete record" if outcome.kind == ANSWER else outcome.message
    show_box = BOX_STYLES[outcome.kind]
    show_box(f"**{HEADINGS[outcome.kind]}**  \n{message}")

    if outcome.kind == CLARIFICATION and entry_index is not None:
        # Each option is a button, and code selects and rechecks the chosen record without Gemma
        st.write("Choose the record you meant:")
        for record in outcome.records:
            if st.button(record.display_name(), key=f"choice_{entry_index}_{record.id}"):
                choice = answer_or_verification(record, directory, agent.checker)
                st.session_state.history[entry_index]["choice"] = choice
                st.rerun()
        return

    for record in outcome.records:
        show_record(record, outcome)

    if outcome.note:
        st.caption(f"Note: {outcome.note}")


def show_steps(result):
    # Lists each action Gemma chose, so the agent's path to the answer can be followed
    with st.expander(f"How the agent reached this ({len(result.steps)} step(s))"):
        for attempt in result.models_tried:
            st.write(f"{attempt['model']} could not be used: {attempt['error'][:150]}")

        if not result.steps:
            st.write("No model steps: this was answered by the scope check or keyword search.")
            return

        rows = []
        for step in result.steps:
            arguments = step.arguments or {}
            detail = arguments.get("query") or arguments.get("record_id") or arguments.get("record_ids") or ""
            rows.append({
                "Step": step.number,
                "Action": step.action or "invalid",
                "Details": str(detail),
                "Records found": len(step.result["results"]) if step.result else "",
                "Time (ms)": step.latency_ms,
                "Problem": step.error or "",
            })
        st.table(rows)


def main():
    st.set_page_config(page_title="Ward Directory Assistant", page_icon="☎", layout="wide")
    st.title("Ward Directory Assistant")
    st.caption("Find external organisation contacts and registrar assignments. All data is fictional.")

    directory = load_directory()
    st.session_state.setdefault("history", [])

    mode, steps_visible = show_sidebar(directory)
    agent = get_agent(directory, mode)

    # Example buttons fill in a request with one click, which helps when demonstrating the assistant
    st.write("Try an example:")
    columns = st.columns(3)
    example = None
    for index, text in enumerate(EXAMPLES):
        if columns[index % 3].button(text, key=f"example_{index}"):
            example = text

    request = st.chat_input("Type a request, for example: registrar for the cardiology consultant")
    request = request or example

    if request:
        with st.spinner("Searching the directory..."):
            result = agent.run(request)
        st.session_state.history.insert(0, {"result": result, "choice": None})

    # Newest request first
    for index, entry in enumerate(st.session_state.history):
        result = entry["result"]
        with st.container(border=True):
            st.markdown(f"#### {result.request}")
            st.caption(f"Answered by {result.mode} in {result.total_ms / 1000:.1f} s")
            show_outcome(result.outcome, index, directory, agent)
            if entry["choice"] is not None:
                st.markdown("**Your choice**")
                show_outcome(entry["choice"])
            if steps_visible:
                show_steps(result)


if __name__ == "__main__":
    main()
