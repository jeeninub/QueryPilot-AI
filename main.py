import pandas as pd
import streamlit as st

import page_parts
from querypilot.config import Settings, load_settings
from querypilot.llm import KeyRejected, ModelUnavailable
from querypilot.pipeline import Answer, QueryPilot, describe

EXAMPLE_QUESTIONS = [
    "How many white Adidas t-shirts are in stock?",
    "Show the inventory value of each brand",
    "Revenue from Van Heusen after discounts?",
    "Who is our best customer?",
]
STOCK_BY_BRAND_AND_COLOR = (
    "SELECT brand, color, SUM(stock_quantity) FROM t_shirts GROUP BY brand, color"
)

st.set_page_config(
    page_title="QueryPilot: ask a SQL database in plain English", page_icon="assets/logo.svg"
)


@st.cache_resource(show_spinner="Starting up. The first visit takes up to a minute.")
def load_pilot(settings: Settings) -> QueryPilot:
    """Built once per settings, so a new API key takes effect without a restart."""
    return QueryPilot.from_settings(settings)


@st.cache_data(ttl=3600, max_entries=500, show_spinner=False)
def ask(question: str) -> Answer:
    """Cached, so a repeated question does not use up the shared Gemini quota."""
    return load_pilot(load_settings()).ask(question)


def show(answer: Answer) -> None:
    st.subheader(answer.question, anchor=False)
    if answer.refusal:
        st.html(page_parts.answer_line("No answer for this one.", is_value=False))
        st.write(answer.refusal)
        return
    if answer.error:
        st.error("I could not write a working query for that. Try naming a brand, size or color.")
    else:
        rows, columns = answer.result.rows, answer.result.columns
        single = len(rows) == 1 and len(columns) == 1
        st.html(page_parts.answer_line(describe(answer.result), is_value=single))
        if rows and not single:
            show_rows(pd.DataFrame(rows, columns=page_parts.column_names(columns)))
        st.caption("The SQL behind this answer")
        st.code(answer.sql, language="sql", wrap_lines=True)
    if answer.failed_attempts:
        with st.expander(f"Rejected attempts before this: {len(answer.failed_attempts)}"):
            for sql, reason in answer.failed_attempts:
                st.code(sql, language="sql", wrap_lines=True)
                st.caption(reason)


def show_rows(frame: pd.DataFrame) -> None:
    """A table, plus a bar chart when the result is one label and one number per row."""
    is_chartable = (
        2 <= len(frame) <= 12
        and len(frame.columns) == 2
        and pd.api.types.is_string_dtype(frame.iloc[:, 0])
        and pd.api.types.is_numeric_dtype(frame.iloc[:, 1])
        and frame.iloc[:, 0].is_unique
    )
    if not is_chartable:
        st.dataframe(frame, hide_index=True)
        return
    label, number = frame.columns
    table, chart = st.columns([2, 3])
    table.dataframe(frame, hide_index=True)
    chart.bar_chart(
        frame,
        x=label,
        y=number,
        x_label="",
        y_label="",
        horizontal=True,
        sort=False,
        color="#0A6B4F",
        height=60 + 44 * len(frame),
    )


st.html(page_parts.STYLES)
st.html(page_parts.header())
st.title("Ask a SQL database in plain English", anchor=False)
st.write(
    "This one runs a small t-shirt store. Gemini writes the query, the app checks that it only "
    "reads data, and the answer comes straight from the rows."
)

try:
    pilot = load_pilot(load_settings())
except ValueError as error:
    st.error(f"{error} See the setup steps in the README.")
    st.stop()

with st.form("ask", border=False):
    box, button = st.columns([5, 1], vertical_alignment="bottom")
    typed = box.text_input(
        "Your question", placeholder="How many black Nike shirts are left?", max_chars=300
    )
    submitted = button.form_submit_button("Ask", type="primary", width="stretch")

question = typed.strip() if submitted else ""
with st.container(horizontal=True):
    for example in EXAMPLE_QUESTIONS:
        if st.button(example):
            question = example

history = st.session_state.setdefault("history", [])
if question:
    with st.spinner("Writing and checking the query..."):
        try:
            answer = ask(question)
        except KeyRejected:
            st.error("Gemini rejected the API key, so the demo needs a new one from its owner.")
        except ModelUnavailable:
            st.error("Gemini is busy or out of free quota. Please try again in a minute.")
        else:
            if answer.error:
                ask.clear(question)
            history[:] = [answer, *(a for a in history if a.question != answer.question)][:10]
elif submitted:
    st.warning("Type a question first.")

if history:
    with st.container(border=True):
        show(history[0])
    if history[1:]:
        with st.expander(f"Earlier questions: {len(history) - 1}"):
            for past in history[1:]:
                show(past)

if load_settings().database_url is None:
    st.header("What is in the store", anchor=False)
    st.write("Units in stock right now, all sizes together. Use it to check an answer.")
    st.html(page_parts.stock_wall(pilot.db.run(STOCK_BY_BRAND_AND_COLOR).rows))
with st.expander("Tables and columns"):
    st.code(pilot.db.schema, language=None, wrap_lines=True)

st.html(page_parts.footer())
