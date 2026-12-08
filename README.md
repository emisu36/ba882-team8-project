# BA882 Team 8: Sportsbooks vs. Prediction Markets

Fall 2026 team project for BA882.

We compare how **traditional sportsbooks** (DraftKings, FanDuel, etc., via [The Odds API](https://the-odds-api.com)) and the **Polymarket** prediction market price the same **NBA, NHL and NFL** games. An automated pipeline snapshots both venues twice a day, lines them up game by game, and loads them into BigQuery. From there we can measure how far apart the two venues are, how the gap changes as a game approaches, and which venue turns out to be more accurate.

---

## Architecture

```mermaid
flowchart LR
    A[The Odds API<br/>sportsbook odds] --> D
    B[Polymarket Gamma API<br/>moneyline markets] --> D
    C[The Odds API<br/>game scores] --> E
    D[raw_market_snapshots DAG<br/>12:00 and 18:00 ET] --> F[(GCS<br/>raw NDJSON)]
    E[raw_game_scores DAG<br/>06:00 ET] --> F
    F --> G[(BigQuery<br/>raw)]
    G --> H[dbt_build DAG<br/>staging, intermediate, marts]
    H --> I[(BigQuery<br/>mart)]
    I --> J[EDA / dashboards / ML]
```

- **Orchestration:** Apache Airflow 3.3 on Astronomer (Astro Runtime)
- **Storage:** Google Cloud Storage (raw files) and BigQuery (warehouse)
- **Transformation:** dbt (BigQuery adapter), run from Airflow with Astronomer Cosmos
- **CI:** GitHub Actions on every pull request to `main`

---

## Data sources

| Source | What we pull | Endpoint | Auth |
|---|---|---|---|
| The Odds API | Head-to-head (moneyline) odds from US sportsbooks, decimal format | `/v4/sports/{sport}/odds` | API key |
| The Odds API | Final scores for the past day | `/v4/sports/{sport}/scores` | API key |
| Polymarket | Open moneyline markets for each league | `gamma-api.polymarket.com/events` | None |

**Leagues:** NBA (`basketball_nba`), NHL (`icehockey_nhl`), NFL (`americanfootball_nfl`)

### Odds API request budget

The free tier allows **500 requests per month**. The current schedule uses about 12 requests per day (around 370 per month):

- `raw_market_snapshots`: 2 runs x 3 leagues x 1 request = 6 per day
- `raw_game_scores`: 1 run x 3 leagues x 2 requests = 6 per day

**Please do not trigger the DAGs manually unless you need to.** Every manual run uses up part of the monthly budget. The remaining quota is printed in the task logs (`requests remaining=...`).

---

## Repository structure

```
.
├── dags/                         # Airflow DAGs
│   ├── raw_market_snapshots.py   # odds + Polymarket snapshots -> GCS -> raw.market_snapshots
│   ├── raw_game_scores.py        # daily scores -> GCS -> raw.game_scores
│   ├── dbt_build.py              # runs dbt after each snapshot run (Cosmos)
│   └── dbt/                      # dbt project (see "dbt models" below)
├── include/
│   └── ingest/                   # API clients used by the DAGs
│       ├── http.py               # shared GET with retry/backoff on HTTP 429
│       ├── odds_api.py           # fetch_odds, fetch_scores
│       └── markets.py            # fetch_polymarket (moneyline markets only)
├── app/                          # GenAI layer (see "How to run the agent, the app and the evals")
│   ├── agent.py, tools.py        # data agent and its five tools
│   ├── ask.py                    # ask the agent one question from the terminal
│   ├── Home.py, pages/, ui.py    # Streamlit app: chat, rules, daily briefing, dashboard
│   ├── run_evals.py              # runs the eval questions and scores the answers
│   └── evals/                    # questions.json and results/ (CSV per run + summary)
├── functions/ml-train-model/     # Cloud Function that trains and scores the model
├── scripts/run_backtest.py       # walk-forward backtest
├── tests/dags/                   # pytest DAG checks (imports, tags, retries)
├── .github/workflows/ci.yml      # CI: dbt parse + pytest on every PR
├── Dockerfile                    # Astro Runtime + separate venv for dbt
├── requirements.txt              # Airflow Python dependencies
├── .env.example                  # template for local environment variables
└── docs/  reporting/  setup/     # empty, kept from the course template
```

---

## Pipeline

### Airflow DAGs

| DAG | Schedule (ET) | What it does |
|---|---|---|
| `raw_market_snapshots` | 12:00 and 18:00 daily | For each venue x league (6 tasks), fetches current prices, writes gzipped NDJSON to `gs://$GCS_BUCKET/raw/venue=.../league=.../dt=.../`, and appends to `raw.market_snapshots`. When done, emits the `raw_market_snapshots` Airflow Asset. |
| `raw_game_scores` | 06:00 daily | Fetches the previous day's scores for each league, writes to `gs://$GCS_BUCKET/raw/scores/...`, and appends to `raw.game_scores`. |
| `dbt_build` | Triggered by the `raw_market_snapshots` Asset | Runs `dbt build` (seeds, models, tests) through Cosmos. |

All DAGs use `catchup=False`, `max_active_runs=1`, and 2 retries with a 5-minute delay. Raw tables store each API record as a JSON string in a `payload` column, and all parsing happens in dbt.

### dbt models

Staging and intermediate models are views in the `staging` dataset. Marts are tables in the `mart` dataset.

| Layer | Model | Description |
|---|---|---|
| staging | `stg_oddsapi_book_prices` | One row per snapshot x game x bookmaker x team, with decimal odds and implied probability (1 / odds) |
| staging | `stg_polymarket_markets` | One row per snapshot x market x team, with bid, ask and last price |
| staging | `stg_oddsapi_results` | Latest completed score for each game (home and away score) |
| intermediate | `int_oddsapi_consensus` | Removes each book's margin (devig) so both sides sum to 1, then aggregates across books into one sportsbook consensus price per team (min, max, mean, number of books) |
| intermediate | `int_team_prices` | Unions sportsbook consensus and Polymarket, maps teams to canonical codes, builds a shared `matchup_code` (for example `BOS-NYK`), and computes mid and spread |
| mart | `fct_price_snapshot` | Full price history for both venues (incremental, partitioned by `game_date`) |
| mart | `fct_cross_venue_gap` | **Main analysis table.** Sportsbook vs. Polymarket mid price per game, team and hour, with `gap` and `abs_gap` (incremental) |
| mart | `dim_game` | One row per game, with which venues listed it and when it was first and last seen |
| mart | `fct_game_result` | Final result and winning team per game (incremental) |
| seed | `team_code_map` | Maps each venue's team identifier to one canonical team code per league |

Data tests live in `dags/dbt/models/marts/schema.yml` (not-null, accepted values, uniqueness of the gap table).

**Joining the venues:** games are matched on `league + game_date + matchup_code`. `matchup_code` is the two canonical team codes sorted alphabetically, so it is the same on both venues. If a team name changes or is missing from `team_code_map.csv`, the `not_null` test on `int_oddsapi_consensus.team_code` will fail. See `dags/dbt/seeds/README.md` for the verification notes and the list of unverified NHL names.

---

## Getting started

### Prerequisites

- [Astro CLI](https://www.astronomer.io/docs/astro/cli/install-cli) and Docker
- Access to the team GCP project and a service account key with GCS and BigQuery permissions
- An Odds API key

### One-time GCP setup

1. Create a GCS bucket for raw files.
2. Create a BigQuery dataset named `raw` (location `US`). The `raw.market_snapshots` and `raw.game_scores` tables are created automatically on the first load. dbt creates the `staging` and `mart` datasets.

### Local setup

```bash
git clone https://github.com/emisu36/ba882-team8-project.git
cd ba882-team8-project

cp .env.example .env
# edit .env: GCP_PROJECT, GCS_BUCKET, ODDS_API_KEY, GOOGLE_APPLICATION_CREDENTIALS
# put your service account key at the project root as sa-key.json (it is gitignored)

astro dev start        # Airflow UI at http://localhost:8080
```

### Environment variables

| Variable | Description |
|---|---|
| `GCP_PROJECT` | GCP project ID |
| `GCS_BUCKET` | Bucket for raw NDJSON files |
| `ODDS_API_KEY` | The Odds API key |
| `GOOGLE_APPLICATION_CREDENTIALS` | Full path to the service account key |
| `DBT_EXECUTABLE_PATH` | Optional. Path to the dbt executable (defaults to the venv built in the Dockerfile) |

On Astronomer these are set in the deployment's environment variables instead of `.env`. Never commit `.env` or `sa-key.json`.

### Running dbt by hand

dbt-bigquery and the Airflow Google provider need different versions of `google-cloud-storage`, so dbt runs in its own virtual environment:

```bash
python -m venv .venv-dbt
.venv-dbt/bin/pip install dbt-bigquery==1.12.1

cd dags/dbt
../../.venv-dbt/bin/dbt deps  --profiles-dir .
../../.venv-dbt/bin/dbt build --profiles-dir .
```

To rebuild the incremental models from scratch inside Airflow, set the Airflow Variable `DBT_FULL_REFRESH=true` before the next `dbt_build` run, then set it back to `false`.

---

## How to run the agent, the app and the evals

The GenAI layer lives in `app/`. It reads BigQuery with your own Google login, so no key file is needed. The commands below work in Cloud Shell and on a laptop with the gcloud CLI.

### Setup (once per terminal session)

```bash
gcloud auth application-default login

python3 -m venv ~/agent-venv && source ~/agent-venv/bin/activate
pip install -r app/requirements.txt

export GCP_PROJECT=ba882-team8-fall26 GOOGLE_CLOUD_PROJECT=ba882-team8-fall26
export ML_TRAIN_URL=$(gcloud functions describe ml-train-model --region us-central1 --format='value(serviceConfig.uri)')
cd app
```

Cloud Shell's home disk is small. If `pip` stops with "No space left on device", build the environment in `/tmp` instead: `python3 -m venv /tmp/agent-venv`, then `pip install --no-cache-dir -r app/requirements.txt`.

| Variable | Description |
|---|---|
| `GCP_PROJECT` | Project the agent queries. Required by `run_evals.py` |
| `ML_TRAIN_URL` | URL of the `ml-train-model` function, used when the agent is asked for a live forecast |
| `AGENT_MODEL` | Optional. Gemini model for the agent (default `gemini-3.8-flash`) |
| `JUDGE_MODEL` | Optional. Gemini model that grades the evals (default `gemini-3.8-flash`) |

### Ask the agent one question

```bash
python ask.py "Which game today has the biggest gap between Polymarket and the books?"
```

It prints every tool call, then the answer and the tables it used. The agent reads the table and column descriptions that dbt writes into BigQuery (`persist_docs`), so the mart tables need to have been built from `main`.

### Streamlit app

```bash
streamlit run Home.py
```

Four pages: Chat (the data agent), Ask the rules (Polymarket settlement rules with citations), Daily briefing, and Dashboard. In Cloud Shell, start it with `streamlit run Home.py --server.port 8080` and open it through Web Preview.

### Evals

```bash
python run_evals.py --label my_run              # all 16 questions, about 8 minutes
python run_evals.py --only sql --label my_run   # the 11 SQL questions only
```

Questions and reference answers are in `evals/questions.json` (11 SQL, 5 rules). Each run writes `evals/results/<label>.csv` with the answer, the judge's verdict, and the tool calls and SQL of every question. The judge is a second model call, not ground truth: read the PARTIAL and INCORRECT rows yourself. Results so far and what they showed are in [`app/evals/results/README.md`](app/evals/results/README.md).

---

## Development workflow

1. Create a branch from `main` (for example `yourname/short-description`).
2. Open a pull request to `main`. CI runs `dbt parse --warn-error` and `pytest tests/`.
3. Get a review from a teammate, then merge.

DAG rules enforced by the tests: every DAG needs at least one tag and `retries >= 2`.

---
##Team
Li-Hsin Chang, Anton Falk, Yun-Hsuan Ku, Emily Su, Trong Khoi Thai
