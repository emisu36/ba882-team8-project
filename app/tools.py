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


@tool
def search_market_rules(question: str) -> str:
    """Search Polymarket's market rules to explain how a game market settles
    (overtime, postponement, ties, resolution source)."""
    return "Rules search is not available yet."   # TODO: Anton's VECTOR_SEARCH function
