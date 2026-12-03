"""Agent tools for Team 8 (Session 12 data-agent pattern + our model and rules tools)."""
import os, re, subprocess
from functools import lru_cache

import requests
from google.cloud import bigquery
from langchain_core.tools import tool

PROJECT = os.environ.get("GCP_PROJECT", "ba882-team8-fall26")
ML_URL = os.environ.get("ML_TRAIN_URL", "")
TABLES = ["rpt_game_gap", "fct_model_predictions", "rpt_model_monitoring",
          "rpt_calibration", "fct_game_result", "dim_game"]
MAX_BYTES = 1_000_000_000          # 1 GB scan cap per query

bq = bigquery.Client(project=PROJECT)


@lru_cache(maxsize=None)
def _table(name: str):
    name = name.split(".")[-1]
    if name not in TABLES:
        raise ValueError(f"unknown table {name}; call table_info first")
    return bq.get_table(f"{PROJECT}.mart.{name}")


@tool
def table_info() -> str:
    """List every table you can query, with its description. Call this first to choose tables."""
    return "\n".join(f"{PROJECT}.mart.{t}: {_table(t).description or ''}" for t in TABLES)


@tool
def describe_table(table: str) -> str:
    """Describe one table's columns, types and descriptions, e.g. 'mart.rpt_game_gap'."""
    try:
        return "\n".join(f"{f.name} {f.field_type} -- {f.description or ''}" for f in _table(table).schema)
    except Exception as e:
        return f"Error: {e}"


def _safe_sql(sql: str) -> str:
    s = sql.strip().rstrip(";")
    if not re.match(r"(?is)^\s*(select|with)\b", s):
        raise ValueError("only SELECT queries are allowed")
    if re.search(r"(?i)\b(insert|update|delete|merge|drop|create|alter|truncate|grant)\b", s):
        raise ValueError("write statements are not allowed")
    if not re.search(r"(?i)\blimit\s+\d+\s*$", s):
        s += "\nLIMIT 50"
    return s


@tool
def run_sql(query: str) -> str:
    """Run a read-only BigQuery GoogleSQL SELECT and return the rows. Use fully qualified
    table names like `ba882-team8-fall26.mart.rpt_game_gap`. Returns the error text if it fails."""
    try:
        df = bq.query(_safe_sql(query),
                      job_config=bigquery.QueryJobConfig(maximum_bytes_billed=MAX_BYTES)).to_dataframe()
        return df.to_markdown(index=False) if len(df) else "(no rows)"
    except Exception as e:
        return f"Error: {e}"


def _id_token(audience: str) -> str:
    try:   # service account (deployed)
        import google.auth.transport.requests, google.oauth2.id_token
        return google.oauth2.id_token.fetch_id_token(google.auth.transport.requests.Request(), audience)
    except Exception:   # your user login in Cloud Shell
        return subprocess.check_output(["gcloud", "auth", "print-identity-token"], text=True).strip()


@tool
def get_model_prediction(team: str) -> str:
    """Get our production model's live win probability for upcoming games involving a team
    (team code, e.g. BOS, LAL, NYR), scored now by our ml-train-model Cloud Function.
    Also returns sportsbook and Polymarket probabilities. Probabilities are for the HOME team."""
    try:
        mv = list(bq.query(f"""select model_version_id, artifact_path from `{PROJECT}.mlops.model_version`
                              where status = 'production' order by created_at desc limit 1""").result())[0]
        r = requests.post(ML_URL, timeout=120, headers={"Authorization": f"Bearer {_id_token(ML_URL)}"},
                          json={"mode": "predict", "gcp_project": PROJECT, "artifact": mv.artifact_path,
                                "table": "ai_datasets.ml_scoring_set"})
        r.raise_for_status()
    except Exception as e:
        return f"Error calling the model: {e}"
    preds = [p for p in r.json()["predictions"] if team.upper() in p["matchup_code"].split("-")]
    if not preds:
        return f"No upcoming {team.upper()} game in the latest snapshot."
    return "\n".join(
        f'{p["league"]} {p["matchup_code"]} (home {p["team_code"]}, starts {p["commence_ts"]} UTC): '
        f'model {p["p_model"]:.3f}, books {p["book_mid"]:.3f}, polymarket {p["poly_mid"]:.3f} '
        f'[{mv.model_version_id}]' for p in preds)


RULES_SQL = f"""
select base.league, base.n_markets, base.example_market, base.content, distance
from VECTOR_SEARCH(
  (select * from `{PROJECT}.ai_datasets.market_rule_embeddings` where embed_status = ''),
  'embedding',
  (select ml_generate_embedding_result as embedding
   from ML.GENERATE_EMBEDDING(
     MODEL `{PROJECT}.staging.embed_model`,
     (select @q as content),
     STRUCT(TRUE AS flatten_json_output, 'RETRIEVAL_QUERY' AS task_type))),
  'embedding', top_k => 3, distance_type => 'COSINE')
order by distance
"""

RULES_PROMPT = """Answer the question using ONLY the Polymarket rules passages below.
Cite passages like [1]. If the passages don't answer it, say "The rules I found don't cover this."
Passages can be an older and a newer version of the same league's rules; if they differ on the
question, explain both and say which markets each applies to. Only use passages for the league asked about.
Do not give betting advice.

Question: {q}

Passages:
{ctx}"""


@lru_cache(maxsize=1)
def _rules_llm():
    from langchain_google_genai import ChatGoogleGenerativeAI
    return ChatGoogleGenerativeAI(model=os.environ.get("AGENT_MODEL", "gemini-3.8-flash"),
                                  project=PROJECT, location="global", temperature=0)


@tool
def search_market_rules(question: str) -> str:
    """Answer questions about how Polymarket sports markets settle (overtime, postponement,
    cancellation, ties, resolution source, when a market resolves) by searching the markets'
    official rules text. Use this for any rules question, not run_sql."""
    try:
        cfg = bigquery.QueryJobConfig(
            query_parameters=[bigquery.ScalarQueryParameter("q", "STRING", question)],
            maximum_bytes_billed=MAX_BYTES)
        hits = bq.query(RULES_SQL, job_config=cfg).to_dataframe()
    except Exception as e:
        return f"Error: rules search failed ({e})"
    if hits.empty:
        return "No rules found."
    ctx = "\n\n".join(f"[{i + 1}] ({r.league} rules, used by {r.n_markets} markets, "
                       f"e.g. {r.example_market}) {r.content[:1500]}"
                       for i, r in enumerate(hits.itertuples()))
    try:
        content = _rules_llm().invoke(RULES_PROMPT.format(q=question, ctx=ctx)).content
        answer = content if isinstance(content, str) else "".join(
            part.get("text", "") for part in content
            if isinstance(part, dict) and part.get("type") == "text")
    except Exception as e:
        return f"Error: answer generation failed ({e})\n\nRetrieved passages:\n{ctx}"
    sources = "\n".join(f"[{i + 1}] {r.league} rules template, {r.n_markets} markets, "
                         f"e.g. {r.example_market} (distance {r.distance:.3f})"
                         for i, r in enumerate(hits.itertuples()))
    return f"{answer}\n\nSources:\n{sources}"
