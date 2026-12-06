"""Ask the Rules: search Polymarket's market rules (RAG).

Calls search_market_rules from app/tools.py. Until the RAG tool is live
(VECTOR_SEARCH over Polymarket's resolution rules), the tool returns a
"not available yet" message and this page shows a notice instead.
"""
import streamlit as st
from ui import setup_page

setup_page("Ask the Rules", show_header=False)

from tools import search_market_rules

st.title("📜 Ask the Market Rules")
st.caption("Answers come only from Polymarket's resolution rules text, not from general knowledge.")

EXAMPLES = [
    "What happens to an NHL market if the game goes to overtime?",
    "What if a game is postponed or cancelled?",
    "Which source does Polymarket use to settle a game?",
    "Can an NFL game market end in a tie?",
]

if "rules_question" not in st.session_state:
    st.session_state.rules_question = ""
if "rules_history" not in st.session_state:
    st.session_state.rules_history = []    # list of (question, answer)


def ask(question: str) -> str:
    """Call the RAG tool; return a friendly message instead of a stack trace on failure."""
    try:
        return search_market_rules.invoke({"question": question})
    except Exception:
        return "ERROR"


# ---- Example questions ----
st.write("Try an example:")
cols = st.columns(2)
for i, example in enumerate(EXAMPLES):
    if cols[i % 2].button(example, use_container_width=True):
        st.session_state.rules_question = example

# ---- Question box ----
q = st.text_input("Your question", key="rules_question",
                  placeholder="e.g. What happens if the game goes to overtime?")

if st.button("Search the rules", type="primary", disabled=not q):
    with st.spinner("Searching the rules..."):
        answer = ask(q)

    if answer == "ERROR":
        st.error("Something went wrong while searching the rules. Please try again later.")
    elif "not available yet" in answer.lower():
        st.info("Rules search is coming soon. The RAG tool is still being built.")
    else:
        st.session_state.rules_history.insert(0, (q, answer))

# ---- Answers (newest first) ----
for i, (question, answer) in enumerate(st.session_state.rules_history):
    with st.container(border=True):
        st.markdown(f"**Q: {question}**")
        st.markdown(answer)
    if i == 0 and len(st.session_state.rules_history) > 1:
        st.subheader("Earlier questions")