"""
Phase 2 walk-forward backtest (one-off, re-runnable).

For each week: train on all finished games BEFORE that week, predict that week's games.
Same model setup as production (logistic regression, C picked by time-series CV).
The model never sees the games it predicts, so these rows are as honest as live predictions.

Writes mlops.backtest_predictions (replaced on every run, so re-running never duplicates).
Run from Cloud Shell:
    ~/dbt-venv/bin/python scripts/run_backtest.py
"""
import json
import subprocess
import urllib.request
from datetime import datetime, timezone

from google.cloud import bigquery

PROJECT = "ba882-team8-fall26"
URL = "https://ml-train-model-wrgktqczga-uc.a.run.app"
TABLE = f"{PROJECT}.mlops.backtest_predictions"

# book_only = the production model (used on the dashboard)
# book_poly = Option B check: does adding Polymarket help, week by week?
CONFIGS = [
    {"feature_set": "book_only", "algorithm": "logistic_regression", "hyperparameters": {"C": "auto"}},
    {"feature_set": "book_poly", "algorithm": "logistic_regression", "hyperparameters": {"C": "auto"}},
]

SCHEMA = [bigquery.SchemaField(n, t) for n, t in [
    ("league", "STRING"), ("game_date", "DATE"), ("matchup_code", "STRING"),
    ("team_code", "STRING"), ("snapshot_hour", "TIMESTAMP"), ("commence_ts", "TIMESTAMP"),
    ("book_mid", "FLOAT64"), ("poly_mid", "FLOAT64"), ("p_model", "FLOAT64"),
    ("team_won", "INT64"), ("week_start", "DATE"), ("train_end", "DATE"),
    ("n_train", "INT64"), ("chosen_C", "FLOAT64"),
    ("feature_set", "STRING"), ("algorithm", "STRING"),
    ("backtest_run_id", "STRING"), ("created_at", "TIMESTAMP"),
]]


def call(body, token):
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), method="POST", headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(r.read())


def main():
    token = subprocess.check_output(["gcloud", "auth", "print-identity-token"], text=True).strip()
    now = datetime.now(timezone.utc)
    run_id = "bt-" + now.strftime("%Y%m%d-%H%M")
    rows = []
    for cfg in CONFIGS:
        out = call({"mode": "walk_forward", "gcp_project": PROJECT, "problem": "game_outcome",
                    "min_train": 100, **cfg}, token)
        print(f"\n{cfg['feature_set']} ({out['n']} games)")
        print(f"{'week':<12}{'train':>6}{'test':>6}{'C':>6}{'model':>8}{'books':>8}{'poly':>8}")
        for w in out["weeks"]:
            print(f"{w['week_start']:<12}{w['n_train']:>6}{w['n_test']:>6}{str(w['chosen_C']):>6}"
                  f"{w['brier_model']:>8}{w['brier_book']:>8}{w['brier_poly']:>8}")
        rows += [{**r, "feature_set": cfg["feature_set"], "algorithm": cfg["algorithm"],
                  "backtest_run_id": run_id, "created_at": now.isoformat()} for r in out["rows"]]

    bigquery.Client(project=PROJECT).load_table_from_json(
        rows, TABLE, job_config=bigquery.LoadJobConfig(
            schema=SCHEMA, write_disposition="WRITE_TRUNCATE")).result()
    print(f"\nsaved {len(rows)} rows to {TABLE} (run {run_id})")


if __name__ == "__main__":
    main()
