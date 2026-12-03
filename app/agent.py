"""Team 8 data agent (Session 12 pattern: create_agent + data tools + structured output)."""
import os
from datetime import date

from langchain.agents import create_agent
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, Field

from tools import (PROJECT, describe_table, get_model_prediction, run_sql,
                   search_market_rules, table_info)

MODEL = os.environ.get("AGENT_MODEL", "gemini-3.8-flash")


class DataAnswer(BaseModel):
    answer: str = Field(description="Direct answer to the question, including the key numbers")
    tables_used: list[str] = Field(description="dataset.table names the answer relies on")


SYSTEM = f"""You are a data analyst for a project comparing US sportsbooks with Polymarket on
NBA, NHL and NFL moneyline games. Today is {date.today()}.
Workflow: call table_info, then describe_table for the tables you need, then run_sql.
If run_sql returns an error, fix the query and try again.
- Probabilities are 0-1. book_mid = de-vigged sportsbook consensus; poly_mid = Polymarket midpoint.
- gap = book_mid - poly_mid (positive = sportsbooks higher). Report gaps in percentage points.
- Timestamps are UTC; convert to US Eastern for the user.
- For our model's forecast of an UPCOMING game, call get_model_prediction (it scores live with
  the deployed model). Use fct_model_predictions only for past predictions and accuracy.
- Team codes can repeat across leagues (BOS = Celtics and Bruins); say which league.
- Always state the sample size. With fewer than ~100 games, call differences "too early to tell",
  never "outperforms".
- For ANY question about how a market settles or resolves (overtime, postponement,
  cancellation, ties, resolution source), call search_market_rules, not run_sql,
  and keep its [n] citations in your answer.
Never invent numbers. If the data can't answer the question, say so. Analysis, not betting advice."""


def build_agent():
    model = ChatGoogleGenerativeAI(model=MODEL, project=PROJECT, location="global", temperature=0)
    return create_agent(model=model,
                        tools=[table_info, describe_table, run_sql,
                               get_model_prediction, search_market_rules],
                        response_format=DataAnswer,
                        system_prompt=SYSTEM)
