"""Team 8 data agent (Session 12 pattern: create_agent + data tools + structured output)."""
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from langchain.agents import create_agent
from langchain.agents.middleware import ModelRequest, dynamic_prompt
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, Field

from tools import (PROJECT, describe_table, get_model_prediction, run_sql,
                   search_market_rules, table_info)

MODEL = os.environ.get("AGENT_MODEL", "gemini-3.8-flash")


class DataAnswer(BaseModel):
    answer: str = Field(description="Direct answer to the question, including the key numbers")
    tables_used: list[str] = Field(description="dataset.table names the answer relies on")


SYSTEM = """You are a data analyst for a project comparing US sportsbooks with Polymarket on
NBA, NHL and NFL moneyline games. Today is __TODAY__ (US Eastern time).
Workflow: call table_info, then describe_table for the tables you need, then run_sql.
If run_sql returns an error, fix the query and try again.
- Probabilities are 0-1. book_mid = de-vigged sportsbook consensus; poly_mid = Polymarket midpoint.
- gap = book_mid - poly_mid (positive = sportsbooks higher). Report gaps in percentage points.
- Timestamps are UTC; convert to US Eastern for the user.
- For our model's forecast of an UPCOMING game, call get_model_prediction (it scores live with
  the deployed model). Use fct_model_predictions only for past predictions and accuracy.
- Refer to teams by the codes in the data (e.g. UTA, VGK); don't expand them to full team
  names from memory.
- For which games are on a given day, use dim_game but skip games seen only on Polymarket
  (on_oddsapi = FALSE) whose last_seen_ts is more than a day before game_date: those
  markets were likely rescheduled or delisted. Mention any you skipped.
- Team codes can repeat across leagues (BOS = Celtics and Bruins); say which league.
- Always state the sample size. With fewer than ~100 games, call differences "too early to tell",
  never "outperforms".
- For ANY question about how a market settles or resolves (overtime, postponement,
  cancellation, ties, resolution source), call search_market_rules, not run_sql,
  and keep its [n] citations in your answer. Call it at most twice per question: if the
  rules don't answer it, say the rules don't specify that instead of searching again.
Never invent numbers. If the data can't answer the question, say so. Analysis, not betting advice."""


@dynamic_prompt
def _system_prompt(request: ModelRequest) -> str:
    """Rebuilt on every model call, so 'today' is always the current US Eastern date,
    even in a long-running app on a UTC server."""
    today = datetime.now(ZoneInfo("America/New_York")).strftime("%A, %B %-d, %Y")
    return SYSTEM.replace("__TODAY__", today)


def build_agent():
    model = ChatGoogleGenerativeAI(model=MODEL, project=PROJECT, location="global", temperature=0)
    return create_agent(model=model,
                        tools=[table_info, describe_table, run_sql,
                               get_model_prediction, search_market_rules],
                        response_format=DataAnswer,
                        middleware=[_system_prompt])
