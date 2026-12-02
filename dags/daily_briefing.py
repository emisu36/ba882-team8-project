"""
## Team 8 Phase 3: daily briefing (LLM summary after each prediction run)

Triggered by ml_predict (Asset "model_predictions"). Builds a compact fact sheet from the marts
and asks Gemini to write a short briefing, entirely in BigQuery (ML.GENERATE_TEXT through the
ba882-llms connection), so the Astro image needs no new packages.
One row per snapshot in mart.daily_briefing (skips if that snapshot already has one).
"""
import os
from datetime import timedelta

import pendulum
from airflow.providers.google.cloud.hooks.bigquery import BigQueryHook
from airflow.sdk import Asset, dag, task
from google.cloud import bigquery

PROJECT = os.environ.get("GCP_PROJECT", "")
TABLE = f"{PROJECT}.mart.daily_briefing"
LLM = f"{PROJECT}.staging.gemini_model"

PROMPT = """You are a sports-markets analyst writing a short briefing for a dashboard.
Using ONLY the facts below, write 4-6 bullet points (max 120 words):
- the biggest sportsbook vs Polymarket disagreements,
- where our model differs most from the books, and in which direction,
- one line on our model's track record so far.
Probabilities are home-team win chances unless a team is named. Differences under 2 points
are essentially agreement; say so. Do not invent games or numbers. No betting advice."""

SQL = f"""
insert into `{TABLE}` (snapshot_hour, generated_at, model_version_id, n_games, facts, briefing, llm_status)
with up as (
  select * from `{PROJECT}.mart.fct_model_predictions`
  where team_won is null and commence_ts > current_timestamp() and snapshot_hour = @snap
),
picks as (
  select count(*) as n, any_value(model_version_id) as mv,
    string_agg(format('%s %s (home %s, %s ET): books %.0f%%, Polymarket %.0f%%, our model %.0f%%',
        upper(league), matchup_code, home_team,
        format_timestamp('%a %I:%M %p', commence_ts, 'America/New_York'),
        100 * cast(book_mid as float64), 100 * cast(poly_mid as float64), 100 * cast(p_model as float64)),
      '\\n' order by abs(p_model - book_mid) desc limit 8) as txt
  from up
),
gaps as (
  select string_agg(format('%s %s, %s: books %.1f%% vs Polymarket %.1f%% (gap %+.1f pts)',
        upper(league), matchup_code, team,
        100 * cast(book_mid as float64), 100 * cast(poly_mid as float64), 100 * cast(gap as float64)),
      '\\n' order by abs_gap desc limit 5) as txt
  from `{PROJECT}.mart.rpt_game_gap` where snapshot_hour = @snap
),
perf as (
  select string_agg(format('%s: Brier %.3f over %d finished games', forecaster, cum_brier, cum_games), '; ') as txt
  from (
    select forecaster, cum_brier, cum_games
    from `{PROJECT}.mart.rpt_model_monitoring`
    where true
    qualify row_number() over (partition by forecaster order by week_start desc) = 1
  )
),
facts as (
  select picks.n, picks.mv,
    concat('BIGGEST BOOKS VS POLYMARKET GAPS:\\n', coalesce(gaps.txt, 'none'),
           '\\n\\nWHERE OUR MODEL DIFFERS MOST FROM THE BOOKS (home-team win probability):\\n',
           coalesce(picks.txt, 'no upcoming games'),
           '\\n\\nTRACK RECORD: ', coalesce(perf.txt, 'not enough finished games yet')) as facts
  from picks, gaps, perf
)
select @snap, current_timestamp(), mv, n, facts, ml_generate_text_llm_result, ml_generate_text_status
from ML.GENERATE_TEXT(MODEL `{LLM}`,
  (select f.n, f.mv, f.facts, concat(@prompt, '\\n\\nFACTS:\\n', f.facts) as prompt from facts as f),
  STRUCT(800 as max_output_tokens, true as flatten_json_output))
"""


def bq():
    return BigQueryHook(use_legacy_sql=False).get_client(project_id=PROJECT)


@dag(dag_id="daily_briefing",
     schedule=[Asset("model_predictions")],        # runs right after each ml_predict
     start_date=pendulum.datetime(2026, 11, 1, tz="America/New_York"),
     catchup=False, max_active_runs=1,
     default_args={"retries": 2, "retry_delay": timedelta(minutes=2)},
     tags=["llmops", "phase3"])
def daily_briefing():

    @task
    def ensure_table():
        bq().query(f"""create table if not exists `{TABLE}` (
            snapshot_hour timestamp, generated_at timestamp, model_version_id string,
            n_games int64, facts string, briefing string, llm_status string)""").result()

    @task
    def write_briefing():
        client = bq()
        snap = list(client.query(
            f"select max(snapshot_hour) as s from `{PROJECT}.mart.fct_model_predictions`").result())[0].s
        p = [bigquery.ScalarQueryParameter("snap", "TIMESTAMP", snap)]
        done = list(client.query(f"select count(*) as n from `{TABLE}` where snapshot_hour = @snap",
                                 job_config=bigquery.QueryJobConfig(query_parameters=p)).result())[0].n
        if done:
            print(f"briefing for {snap} already exists, skipping")
            return
        client.query(SQL, job_config=bigquery.QueryJobConfig(
            query_parameters=p + [bigquery.ScalarQueryParameter("prompt", "STRING", PROMPT)])).result()
        row = list(client.query(f"""select briefing, llm_status from `{TABLE}`
                                   order by generated_at desc limit 1""").result())[0]
        if row.llm_status:
            # drop the failed row so the retry regenerates instead of skipping
            client.query(f"delete from `{TABLE}` where snapshot_hour = @snap",
                         job_config=bigquery.QueryJobConfig(query_parameters=p)).result()
            raise RuntimeError(f"Gemini error: {row.llm_status}")
        print(row.briefing)

    ensure_table() >> write_briefing()


daily_briefing()
