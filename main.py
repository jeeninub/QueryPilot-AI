import pandas as pd
import streamlit as st

from querypilot.config import load_settings
from querypilot.pipeline import QueryPilot, describe

st.set_page_config(page_title="QueryPilot", page_icon=":material/database:")

EXAMPLE_QUESTIONS = [
    "How many white Adidas t-shirts are in stock?",
    "Which brand has the highest inventory value?",
    "What would we earn from all Van Heusen shirts after discounts?",
]


@st.cache_resource(show_spinner="Loading the model and database...")
def load_pilot() -> QueryPilot:
    return QueryPilot.from_settings(load_settings())


def show(answer) -> None:
    if answer.refusal:
        st.info(answer.refusal)
    elif answer.error:
        st.error("I could not write a working query for that. Try naming the brand, size or color.")
    else:
        st.markdown(f"**{describe(answer.result)}**")
        if answer.result.rows and len(answer.result.rows) * len(answer.result.columns) > 1:
            st.dataframe(
                pd.DataFrame(answer.result.rows, columns=answer.result.columns), hide_index=True
            )
        with st.expander("SQL that ran"):
            st.code(answer.sql, language="sql")
    if answer.failed_attempts:
        with st.expander(f"Failed attempts ({len(answer.failed_attempts)})"):
            for sql, reason in answer.failed_attempts:
                st.code(sql, language="sql")
                st.caption(reason)


st.title("QueryPilot")
st.write("Ask the t-shirt store database a question. You get the rows and the SQL behind them.")

try:
    pilot = load_pilot()
except ValueError as error:
    st.error(f"{error} See the setup steps in the README.")
    st.stop()

with st.sidebar:
    st.subheader("Tables")
    st.code(pilot.db.schema, language=None, wrap_lines=True)

history = st.session_state.setdefault("history", [])

clicked = None
if not history:
    for example in EXAMPLE_QUESTIONS:
        if st.button(example):
            clicked = example

for past in history:
    st.chat_message("user").write(past.question)
    with st.chat_message("assistant"):
        show(past)

question = st.chat_input("Ask about stock, prices or discounts") or clicked
if question:
    with st.spinner("Writing and running the query..."):
        try:
            history.append(pilot.ask(question))
        except Exception as error:  # network, quota or key problems from the model API
            st.error(f"The model request failed: {type(error).__name__}. Please try again.")
            st.stop()
    st.rerun()
