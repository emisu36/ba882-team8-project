"""Daily Briefing: the LLM summary written after each prediction run.

Reads mart.daily_briefing, written by Emily's daily_briefing DAG
(Gemini via BigQuery ML.GENERATE_TEXT, right after each ml_predict run).
"""
import os

import streamlit as st
from ui import setup_page

setup_page("Daily Briefing", show_header=False)
from google.cloud import bigquery

PROJECT = os.environ.get("GCP_PROJECT", "ba882-team8-fall26")

st.title("📰 Daily Briefing")
st.caption("After each prediction run (12 PM and 6 PM ET), Gemini writes a short summary "
           "of today's games using only the facts from our data.")


@st.cache_data(ttl=600)          # cache for 10 minutes to avoid re-querying BigQuery
def load_briefings():
    sql = f"""
      select
        datetime(snapshot_hour, 'America/New_York') as snapshot_et,
        datetime(generated_at,  'America/New_York') as generated_et,
        n_games,
        model_version_id,
        briefing,
        facts
      from `{PROJECT}.mart.daily_briefing`
      where briefing is not null
        and coalesce(llm_status, '') = ''          -- empty status = Gemini succeeded
      order by snapshot_hour desc
      limit 10"""
    return bigquery.Client(project=PROJECT).query(sql).to_dataframe()


try:
    df = load_briefings()
except Exception:
    st.error("Couldn't load the briefing from BigQuery. Please try again later.")
    st.stop()

if df.empty:
    st.info("No briefing yet. The first one is written after the next prediction run.")
    st.stop()

# ---- Latest briefing ----
latest = df.iloc[0]
st.subheader(f"{latest.snapshot_et:%a %b %d, %I %p} ET")

c1, c2, c3 = st.columns(3)
c1.metric("Upcoming games", int(latest.n_games or 0))
c2.metric("Generated", f"{latest.generated_et:%I:%M %p} ET")
c3.metric("Model version", str(latest.model_version_id or "n/a").replace("mv-model-game-outcome-", ""))

with st.container(border=True):
    st.markdown(latest.briefing)

# Anti-hallucination check: every number in the briefing should appear in these facts
with st.expander("🔍 Facts the LLM was given (grounding)"):
    st.caption("Gemini only sees these facts, so every number in the briefing should appear here.")
    st.text(latest.facts)

# ---- Earlier briefings ----
if len(df) > 1:
    st.divider()
    st.subheader("Earlier briefings")
    for _, row in df.iloc[1:].iterrows():
        with st.expander(f"{row.snapshot_et:%a %b %d, %I %p} ET · {int(row.n_games or 0)} games"):
            st.markdown(row.briefing)

if st.button("🔄 Refresh"):
    load_briefings.clear()
    st.rerun()