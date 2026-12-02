"""Dashboard: who forecasts better, sportsbooks, Polymarket, or our model?

Data sources:
- mlops.backtest_predictions  walk-forward backtest (each week trained only on earlier games)
- mart.rpt_model_monitoring   live predictions since the model went into production
- mart.rpt_calibration        predicted vs actual win rate, by probability bucket
"""
import os

import streamlit as st
from google.cloud import bigquery

PROJECT = os.environ.get("GCP_PROJECT", "ba882-team8-fall26")
BACKTEST = f"`{PROJECT}.mlops.backtest_predictions`"

st.title("📊 Who forecasts better?")
st.caption("Brier score = average squared error of the win probability (0 = perfect, "
           "0.25 = coin flip). **Lower is better.**")


@st.cache_data(ttl=600)          # cache for 10 minutes to avoid re-querying BigQuery
def query(sql: str):
    return bigquery.Client(project=PROJECT).query(sql).to_dataframe()


def safe(section_name: str, fn):
    """Run one dashboard section; show a friendly error instead of a stack trace."""
    try:
        fn()
    except Exception:
        st.error(f"Couldn't load {section_name}. Please try again later.")


def cumulative_brier_chart(df):
    """Show one metric per forecaster (latest cumulative Brier) and a line chart over time."""
    df = df.sort_values("week_start")
    last = df.groupby("forecaster").tail(1)
    cols = st.columns(len(last))
    for col, (_, r) in zip(cols, last.iterrows()):
        col.metric(r.forecaster, f"{r.cum_brier:.4f}", help=f"{int(r.cum_games)} games")
    # Long format -> wide format: one column per forecaster, so line_chart draws three lines
    wide = df.pivot(index="week_start", columns="forecaster", values="cum_brier")
    st.line_chart(wide, x_label="Week", y_label="Cumulative Brier (lower = better)")


# ---- 1. Backtest: the main result ----
def backtest_section():
    st.header("1. Backtest on past games")
    st.caption("Walk-forward: for each week, the model is trained only on games before that week, "
               "so it never sees the results it predicts.")
    df = query(f"""
      with p as (
        select week_start, team_won, p_model, book_mid, poly_mid
        from {BACKTEST}
        where feature_set = 'book_only'                 -- the production model
      ),
      long as (
        select week_start, 'Our model' as forecaster, pow(p_model - team_won, 2) as se from p
        union all select week_start, 'Sportsbooks', pow(book_mid - team_won, 2) from p
        union all select week_start, 'Polymarket',  pow(poly_mid - team_won, 2) from p
      ),
      wk as (
        select forecaster, week_start, count(*) as n, sum(se) as sse
        from long group by 1, 2
      )
      select forecaster, week_start,
             sum(n) over w as cum_games,
             sum(sse) over w / sum(n) over w as cum_brier
      from wk
      window w as (partition by forecaster order by week_start)""")
    if df.empty:
        st.info("No backtest results yet.")
        return
    cumulative_brier_chart(df)


# ---- 2. Does adding Polymarket help? (research question) ----
def polymarket_value_section():
    st.header("2. Does adding Polymarket help the model?")
    st.caption("Same backtest, two models: sportsbook odds only vs sportsbook odds + Polymarket. "
               "If the second is not better, Polymarket adds no information beyond the books.")
    df = query(f"""
      select
        case feature_set when 'book_only' then 'Books only'
                         when 'book_poly' then 'Books + Polymarket' end as model,
        count(*) as games,
        round(avg(pow(p_model - team_won, 2)), 4) as brier,
        round(-avg(team_won * ln(least(greatest(p_model, 1e-6), 1 - 1e-6))
                   + (1 - team_won) * ln(1 - least(greatest(p_model, 1e-6), 1 - 1e-6))), 4) as log_loss
      from {BACKTEST}
      where feature_set in ('book_only', 'book_poly')
      group by 1
      order by 1 desc""")
    st.dataframe(df, hide_index=True, use_container_width=True)


# ---- 3. By league ----
def league_section():
    st.header("3. By league")
    df = query(f"""
      with p as (
        select upper(league) as league, team_won, p_model, book_mid, poly_mid
        from {BACKTEST} where feature_set = 'book_only'
      )
      select league, 'Our model' as forecaster, avg(pow(p_model - team_won, 2)) as brier, count(*) as games from p group by 1
      union all
      select league, 'Sportsbooks', avg(pow(book_mid - team_won, 2)), count(*) from p group by 1
      union all
      select league, 'Polymarket',  avg(pow(poly_mid - team_won, 2)), count(*) from p group by 1""")
    st.bar_chart(df, x="league", y="brier", color="forecaster", stack=False,
                 y_label="Brier (lower = better)")
    games = df.drop_duplicates("league").set_index("league")["games"]
    st.caption("Games per league: " + ", ".join(f"{lg} {int(n)}" for lg, n in games.items())
               + ". A Brier near 0.25 means close to a coin flip.")


# ---- 4. Live monitoring ----
def live_section():
    st.header("4. Live: since the model went into production")
    df = query(f"""select forecaster, week_start, cum_games, cum_brier
                   from `{PROJECT}.mart.rpt_model_monitoring`""")
    if df.empty:
        st.info("No finished games with live predictions yet.")
        return
    cumulative_brier_chart(df)
    st.caption("The live sample is still small, so differences here are too early to tell. "
               "See the backtest above for the larger sample.")


# ---- 5. Calibration ----
def calibration_section():
    st.header("5. Calibration: when a venue says 60%, does the team win 60% of the time?")
    df = query(f"""select venue, avg_predicted, actual_win_rate, n_games
                   from `{PROJECT}.mart.rpt_calibration`
                   order by venue, avg_predicted""")
    st.scatter_chart(df, x="avg_predicted", y="actual_win_rate", color="venue", size="n_games",
                     x_label="Predicted win probability", y_label="Actual win rate")
    st.caption("Perfect calibration = points on the diagonal (predicted = actual). "
               "Bigger dots = more games in that bucket.")


safe("the backtest", backtest_section)
st.divider()
safe("the Polymarket comparison", polymarket_value_section)
st.divider()
safe("the league breakdown", league_section)
st.divider()
safe("live monitoring", live_section)
st.divider()
safe("calibration", calibration_section)

if st.button("🔄 Refresh data"):
    query.clear()
    st.rerun()