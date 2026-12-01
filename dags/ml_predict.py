"""
## Team 8 Phase 2: batch inference DAG

ml_predict: after each price snapshot (12pm / 6pm ET, dbt finishes ~5 min later),
score the upcoming games with the production model and log the predictions.

get_production -> score_and_log
  - get_production: newest status='production' row in mlops.model_version
  - score_and_log:  calls the ml-train-model Cloud Function in predict mode
                    (it scores ai_datasets.ml_scoring_set = upcoming games, latest snapshot),
                    then appends the rows to mlops.predictions.
                    Skips if this snapshot was already scored by this model version.

dbt builds mart.fct_model_predictions (final pre-game prediction per game + result) and
mart.rpt_model_monitoring (weekly Brier: model vs books vs Polymarket) on top of the log.
"""
import os
from datetime import timedelta

import pendulum
import requests
from airflow.providers.google.cloud.hooks.bigquery import BigQueryHook
from airflow.sdk import Asset, BaseHook, dag, task
from google.auth.transport.requests import Request
from google.oauth2 import service_account
from google.cloud import bigquery

PROJECT = os.environ.get("GCP_PROJECT", "")
ML_TRAIN_URL = os.environ.get("ML_TRAIN_URL", "")
MODEL_ID = "model-game-outcome"
SCORING_TABLE = "ai_datasets.ml_scoring_set"

LOG_SCHEMA = [
    bigquery.SchemaField("league", "STRING"),
    bigquery.SchemaField("game_date", "DATE"),
    bigquery.SchemaField("matchup_code", "STRING"),
    bigquery.SchemaField("team_code", "STRING"),
    bigquery.SchemaField("snapshot_hour", "TIMESTAMP"),
    bigquery.SchemaField("commence_ts", "TIMESTAMP"),
    bigquery.SchemaField("book_mid", "FLOAT64"),
    bigquery.SchemaField("poly_mid", "FLOAT64"),
    bigquery.SchemaField("p_model", "FLOAT64"),
    bigquery.SchemaField("model_version_id", "STRING"),
    bigquery.SchemaField("dag_run_id", "STRING"),
    bigquery.SchemaField("predicted_at", "TIMESTAMP"),
]


def _id_token(url):
    """Signed ID token from the Airflow GCP connection; the function only allows our service account."""
    import json
    extra = BaseHook.get_connection("google_cloud_default").extra_dejson
    info = extra.get("keyfile_dict") or extra.get("extra__google_cloud_platform__keyfile_dict")
    info = json.loads(info) if isinstance(info, str) else info
    creds = service_account.IDTokenCredentials.from_service_account_info(info, target_audience=url)
    creds.refresh(Request())
    return creds.token


def bq():
    return BigQueryHook(use_legacy_sql=False).get_client(project_id=PROJECT)


@dag(dag_id="ml_predict",
     schedule="20 12,18 * * *",   # 20 min after each snapshot (dbt done ~:13; inside wake window), once dbt has rebuilt the tables
     start_date=pendulum.datetime(2026, 12, 1, tz="America/New_York"),
     catchup=False, max_active_runs=1,
     default_args={"retries": 2, "retry_delay": timedelta(minutes=5)},
     tags=["mlops", "inference", "phase2"])
def ml_predict():

    @task
    def get_production():
        rows = list(bq().query(f"""
            SELECT model_version_id, artifact_path
            FROM `{PROJECT}.mlops.model_version`
            WHERE model_id = '{MODEL_ID}' AND status = 'production'
            ORDER BY created_at DESC LIMIT 1""").result())
        if not rows:
            raise ValueError("no production model yet: run ml_game_outcome first")
        print("production model:", rows[0].model_version_id, rows[0].artifact_path)
        return {"model_version_id": rows[0].model_version_id, "artifact": rows[0].artifact_path}

    @task(outlets=[Asset("model_predictions")])
    def score_and_log(prod: dict, **ctx):
        resp = requests.post(ML_TRAIN_URL, timeout=300,
                             headers={"Authorization": f"Bearer {_id_token(ML_TRAIN_URL)}"},
                             json={
            "mode": "predict", "gcp_project": PROJECT,
            "artifact": prod["artifact"], "table": SCORING_TABLE})
        if resp.status_code != 200:
            raise RuntimeError(f"predict failed: {resp.status_code} {resp.text}")
        preds = resp.json()["predictions"]
        if not preds:
            print("no upcoming games in the scoring table")
            return 0

        client = bq()
        snaps = sorted({p["snapshot_hour"] for p in preds})
        done = list(client.query(
            f"""SELECT COUNT(*) AS n FROM `{PROJECT}.mlops.predictions`
                WHERE model_version_id = @mv
                  AND FORMAT_TIMESTAMP('%Y-%m-%dT%H:%M:%SZ', snapshot_hour) IN UNNEST(@snaps)""",
            job_config=bigquery.QueryJobConfig(query_parameters=[
                bigquery.ScalarQueryParameter("mv", "STRING", prod["model_version_id"]),
                bigquery.ArrayQueryParameter("snaps", "STRING", snaps)])).result())[0].n
        if done:
            print(f"snapshot {snaps} already scored by {prod['model_version_id']}, skipping")
            return 0

        now = pendulum.now("UTC").to_iso8601_string()
        rows = [{**p, "model_version_id": prod["model_version_id"],
                 "dag_run_id": ctx["dag_run"].run_id, "predicted_at": now} for p in preds]
        client.load_table_from_json(
            rows, f"{PROJECT}.mlops.predictions",
            job_config=bigquery.LoadJobConfig(schema=LOG_SCHEMA,
                                              write_disposition="WRITE_APPEND")).result()
        print(f"saved {len(rows)} predictions for snapshot {snaps}")
        for r in rows[:10]:
            print(f'{r["league"]} {r["matchup_code"]} home={r["team_code"]}: '
                  f'model {r["p_model"]:.3f}  books {r["book_mid"]:.3f}  poly {r["poly_mid"]:.3f}')
        return len(rows)

    score_and_log(get_production())


ml_predict()
