"""Chat: ask questions about our data in plain English.

Wraps Emily's agent (app/agent.py): Gemini picks tables, writes SQL, runs it on BigQuery,
and can call our model's Cloud Function for upcoming games. For transparency, each answer
shows the tables used, the SQL the agent ran, and any other tool calls.
"""
import streamlit as st
from ui import setup_page

setup_page("Chat", show_header=False)

from agent import build_agent

st.title("💬 Chat with the Data")
st.caption("Ask about sportsbook vs Polymarket prices, game results, accuracy, "
           "or our model's predictions. Answers come from our BigQuery tables.")

EXAMPLES = [
    "Which 5 games in the latest snapshot have the biggest gap between the books and Polymarket?",
    "Which venue has the lower Brier score so far, and over how many games?",
    "What does our model predict for the next BOS game?",
    "How often did the home team win?",
]
MAX_TURNS = 6          # send only the last few messages so follow-up questions work


@st.cache_resource      # build the agent once, not on every question
def get_agent():
    return build_agent()


if "chat" not in st.session_state:
    st.session_state.chat = []     # list of dicts: role, content, and optional details


def show_details(details: dict):
    """Show tables used, SQL, and other tool calls under an answer."""
    if details.get("tables"):
        st.caption("Tables used: " + ", ".join(details["tables"]))
    if details.get("sql") or details.get("tools"):
        with st.expander("Show how the agent got this answer"):
            for sql in details.get("sql", []):
                st.code(sql, language="sql")
            for name, args in details.get("tools", []):
                st.markdown(f"**Tool:** `{name}` {args}")


def ask_agent(question: str) -> dict:
    """Run the agent and collect the answer plus the steps it took."""
    history = [{"role": m["role"], "content": m["content"]}
               for m in st.session_state.chat[-MAX_TURNS:]]
    history.append({"role": "user", "content": question})
    result = get_agent().invoke({"messages": history}, config={"recursion_limit": 20})

    sql, tools = [], []
    for msg in result["messages"]:
        for tc in getattr(msg, "tool_calls", None) or []:
            if tc["name"] == "run_sql":
                sql.append(tc["args"].get("query", ""))
            elif tc["name"] not in ("table_info", "describe_table"):
                tools.append((tc["name"], tc["args"]))

    out = result["structured_response"]
    return {"answer": out.answer, "tables": out.tables_used, "sql": sql, "tools": tools}


# ---- Example questions (only before the first message) ----
clicked = None
if not st.session_state.chat:
    st.write("Try an example:")
    cols = st.columns(2)
    for i, example in enumerate(EXAMPLES):
        if cols[i % 2].button(example, use_container_width=True):
            clicked = example

# ---- Chat history ----
for m in st.session_state.chat:
    with st.chat_message(m["role"]):
        st.markdown(m["content"])
        if m["role"] == "assistant":
            show_details(m.get("details", {}))

# ---- New question ----
question = st.chat_input("e.g. Which game today has the biggest gap?") or clicked

if question:
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        with st.spinner("Querying BigQuery... (this can take 10-30 seconds)"):
            try:
                res = ask_agent(question)
            except Exception:
                res = None
        if res is None:
            st.error("Sorry, the agent couldn't answer that. Please try rephrasing the question.")
        else:
            st.markdown(res["answer"])
            show_details(res)

    st.session_state.chat.append({"role": "user", "content": question})
    if res is not None:
        st.session_state.chat.append({"role": "assistant", "content": res["answer"],
                                      "details": {k: res[k] for k in ("tables", "sql", "tools")}})

# ---- Reset ----
if st.session_state.chat and st.button("🗑️ Clear chat"):
    st.session_state.chat = []
    st.rerun()