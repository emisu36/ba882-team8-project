from ui import metric_card
"""Forecasting performance dashboard."""

import os
import logging

import altair as alt
import pandas as pd
import streamlit as st
from google.cloud import bigquery
from ui import setup_page

setup_page("Dashboard", show_header=False)

PROJECT = os.environ.get("GCP_PROJECT", "ba882-team8-fall26")
BACKTEST = f"`{PROJECT}.mlops.backtest_predictions`"

COLORS = {
    "Our model": "#059669",
    "Polymarket": "#F59E0B",
    "Sportsbooks": "#2563EB",
}

ORDER = ["Our model", "Polymarket", "Sportsbooks"]

st.html("""
<style>
.dashboard-label {
    color: #2563EB;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 2px;
    margin-top: 18px;
    margin-bottom: 8px;
}

.dashboard-hero {
    background: linear-gradient(135deg, #EDF2FA, #E7EDF5);
    border: 1px solid #D5E1F0;
    border-radius: 18px;
    padding: 30px;
    margin-bottom: 20px;
}

.dashboard-hero h1 {
    color: #14243C;
    font-size: 36px;
    margin: 0 0 12px 0;
}

.dashboard-hero p {
    color: #475569;
    font-size: 16px;
    line-height: 1.6;
    margin: 0;
}

[data-testid="stMetric"] {
    background: #FFFFFF;
    border: 1px solid #DCE4EF;
    border-radius: 14px;
    padding: 20px;
}

[data-testid="stMetricValue"] {
    color: #14243C;
    font-weight: 700;
}

.dashboard-insight {
    background: #EDF2FA;
    border-left: 3px solid #2563EB;
    border-radius: 6px;
    padding: 15px 18px;
    color: #334155;
    font-size: 14px;
    line-height: 1.6;
    margin: 12px 0;
}
</style>
""")

st.caption("MARKET INTELLIGENCE PLATFORM / PERFORMANCE")

st.html("""
<div class="dashboard-hero">
    <div class="dashboard-label">
        MODEL EVALUATION
    </div>
    <h1>Forecasting Performance Dashboard</h1>
    <p>
        Compare predictive accuracy across traditional
        sportsbooks, Polymarket, and our machine learning model.
    </p>
</div>
""")

with st.expander("How to interpret the metrics"):
    st.markdown("""
    **Brier Score** measures the average squared error
    of predicted win probabilities.

    - 0.00 = Perfect prediction
    - 0.25 = Always predicting a 50% probability
    - Lower scores indicate better probabilistic forecasts.

    **Log Loss** also evaluates probability predictions,
    but penalizes confident incorrect predictions more heavily.

    Lower is better for both metrics.
    """)

if st.button("🔄 Refresh data", key="refresh_dashboard"):
    st.cache_data.clear()
    st.rerun()


@st.cache_data(ttl=600)
def query(sql: str):
    return bigquery.Client(project=PROJECT).query(sql).to_dataframe()


def safe(section_name, fn):
    try:
        fn()
    except Exception:
        logging.exception("Dashboard section failed: %s", section_name)
        st.error(f"Couldn't load {section_name}. Please try again later.")


def section_label(number, label):
    st.html(
        f'<div class="dashboard-label">{number} / {label}</div>'
    )


def insight(message):
    st.html(
        f'<div class="dashboard-insight">'
        f'<strong>Key insight:</strong> {message}</div>'
    )


def color_encoding(field="forecaster"):
    return alt.Color(
        f"{field}:N",
        title=None,
        scale=alt.Scale(
            domain=ORDER,
            range=[COLORS[x] for x in ORDER],
        ),
        legend=alt.Legend(
            orient="bottom",
            direction="horizontal",
        ),
    )


def style_chart(chart):
    return (
        chart
        .configure_view(stroke=None)
        .configure_axis(
            labelColor="#64748B",
            titleColor="#475569",
            gridColor="#E2E8F0",
            labelFontSize=12,
            titleFontSize=13,
            domain=False,
        )
        .configure_legend(
            labelColor="#475569",
            labelFontSize=12,
        )
    )


def cumulative_brier_chart(df):
    df = df.copy()

    df["week_start"] = pd.to_datetime(df["week_start"])
    df["cum_brier"] = pd.to_numeric(
        df["cum_brier"], errors="coerce"
    )
    df["cum_games"] = pd.to_numeric(
        df["cum_games"], errors="coerce"
    )

    df = df.dropna(
        subset=["week_start", "cum_brier", "forecaster"]
    )

    if df.empty:
        st.info("No valid forecasting results yet.")
        return

    df = df.sort_values("week_start")

    last = (
        df.groupby("forecaster")
        .tail(1)
        .set_index("forecaster")
    )

    best_name = last["cum_brier"].idxmin()
    best_score = float(last.loc[best_name, "cum_brier"])

    cols = st.columns(3)

    for col, name in zip(cols, ORDER):
        with col:
            if name not in last.index:
                st.metric(name, "N/A")
                continue

            row = last.loc[name]
            score = float(row["cum_brier"])
            gap = score - best_score

            st.metric(
                name,
                f"{score:.4f}",
                delta=(
                    "Lowest Brier score"
                    if name == best_name
                    else f"+{gap:.4f} vs. best"
                ),
                delta_color=(
                    "normal"
                    if name == best_name
                    else "off"
                ),
                help=(
                    f"{int(row['cum_games'])} observations"
                    if pd.notna(row["cum_games"])
                    else None
                ),
            )

    st.caption("Brier score · Lower is better")

    with st.container(border=True):

        if df["week_start"].nunique() == 1:
            st.markdown("**Current forecasting performance**")

            latest = last.reset_index()

            base = alt.Chart(latest).encode(
                x=alt.X(
                    "forecaster:N",
                    title=None,
                    sort=ORDER,
                    axis=alt.Axis(labelAngle=0),
                ),
                y=alt.Y(
                    "cum_brier:Q",
                    title="Brier score",
                    scale=alt.Scale(
                        domain=[
                            0,
                            max(0.27, float(latest["cum_brier"].max()) + 0.03)
                        ]
                    ),
                ),
                color=color_encoding(),
                tooltip=[
                    alt.Tooltip("forecaster:N", title="Forecaster"),
                    alt.Tooltip("cum_brier:Q", title="Brier", format=".4f"),
                    alt.Tooltip("cum_games:Q", title="Observations"),
                ],
            )

            bars = base.mark_bar(
                size=65,
                cornerRadiusTopLeft=6,
                cornerRadiusTopRight=6,
            )

            labels = base.mark_text(
                dy=-10,
                fontSize=13,
                fontWeight="bold",
                color="#14243C",
            ).encode(
                text=alt.Text("cum_brier:Q", format=".4f")
            )

            chart = bars + labels

            st.caption(
                "One week of results is available. "
                "A trend line will appear as more data is collected."
            )

        else:
            st.markdown("**Cumulative forecasting error over time**")

            chart = alt.Chart(df).mark_line(
                point=True,
                strokeWidth=2.8,
            ).encode(
                x=alt.X(
                    "week_start:T",
                    title=None,
                    axis=alt.Axis(
                        format="%b %d",
                        labelAngle=0,
                        tickCount=7,
                    ),
                ),
                y=alt.Y(
                    "cum_brier:Q",
                    title="Cumulative Brier score",
                    scale=alt.Scale(zero=False),
                    axis=alt.Axis(format=".3f"),
                ),
                color=color_encoding(),
                tooltip=[
                    alt.Tooltip(
                        "week_start:T",
                        title="Week",
                        format="%b %d, %Y",
                    ),
                    alt.Tooltip("forecaster:N", title="Forecaster"),
                    alt.Tooltip("cum_brier:Q", title="Brier", format=".4f"),
                    alt.Tooltip("cum_games:Q", title="Observations"),
                ],
            )

        benchmark = alt.Chart(
            pd.DataFrame({"benchmark": [0.25]})
        ).mark_rule(
            color="#94A3B8",
            strokeDash=[6, 4],
        ).encode(
            y="benchmark:Q"
        )

        st.altair_chart(
            style_chart(
                (chart + benchmark).properties(height=320)
            ),
            use_container_width=True,
        )

        st.caption(
            "Dashed line = 0.25 benchmark "
            "(always predicting 50%)."
        )

    insight(
        f"{best_name} currently has the lowest observed "
        f"Brier score ({best_score:.4f}). "
        "Small differences do not necessarily establish "
        "statistical superiority."
    )


# ==========================================
# 1. Historical Backtest
# ==========================================

def backtest_section():
    section_label("01", "HISTORICAL BACKTEST")

    st.header("Historical Backtest Performance")

    st.caption(
        "Walk-forward evaluation: each week, the model "
        "is trained only on games before that week."
    )

    df = query(f"""
      with p as (
        select week_start, team_won, p_model, book_mid, poly_mid
        from {BACKTEST}
        where feature_set = 'book_only'
      ),
      long as (
        select week_start, 'Our model' as forecaster,
               pow(p_model - team_won, 2) as se from p
        union all
        select week_start, 'Sportsbooks',
               pow(book_mid - team_won, 2) from p
        union all
        select week_start, 'Polymarket',
               pow(poly_mid - team_won, 2) from p
      ),
      wk as (
        select forecaster, week_start,
               count(*) as n, sum(se) as sse
        from long group by 1, 2
      )
      select forecaster, week_start,
             sum(n) over w as cum_games,
             sum(sse) over w / sum(n) over w as cum_brier
      from wk
      window w as (
        partition by forecaster order by week_start
      )
    """)

    if df.empty:
        st.info("No backtest results yet.")
        return

    cumulative_brier_chart(df)


# ==========================================
# 2. Incremental Polymarket Value
# ==========================================

def polymarket_value_section():
    section_label("03", "INCREMENTAL MARKET VALUE")

    st.header("Does Polymarket Improve Our Model?")

    st.caption(
        "Compare a model trained with sportsbook odds only "
        "against a model using both sportsbooks and Polymarket."
    )

    df = query(f"""
      select
        case feature_set
          when 'book_only' then 'Books only'
          when 'book_poly' then 'Books + Polymarket'
        end as model,
        count(*) as games,
        avg(pow(p_model - team_won, 2)) as brier,
        -avg(
          team_won * ln(least(greatest(p_model, 1e-6), 1 - 1e-6))
          + (1 - team_won) * ln(
            1 - least(greatest(p_model, 1e-6), 1 - 1e-6)
          )
        ) as log_loss
      from {BACKTEST}
      where feature_set in ('book_only', 'book_poly')
      group by 1
      order by 1 desc
    """)

    if df.empty:
        st.info("No model comparison results yet.")
        return

    df["brier"] = pd.to_numeric(df["brier"], errors="coerce")
    df["log_loss"] = pd.to_numeric(df["log_loss"], errors="coerce")

    comparison = df.set_index("model")

    if {"Books only", "Books + Polymarket"}.issubset(comparison.index):

        books = comparison.loc["Books only"]
        combined = comparison.loc["Books + Polymarket"]

        brier_gain = (
            (books["brier"] - combined["brier"])
            / books["brier"] * 100
            if books["brier"] > 0 else None
        )

        log_gain = (
            (books["log_loss"] - combined["log_loss"])
            / books["log_loss"] * 100
            if books["log_loss"] > 0 else None
        )

        c1, c2 = st.columns(2)

        with c1:
            st.metric(
                "Brier score improvement",
                f"{brier_gain:.2f}%" if brier_gain is not None else "N/A",
                delta=f"{books['brier']:.4f} → {combined['brier']:.4f}",
                delta_color="off",
            )

        with c2:
            st.metric(
                "Log loss improvement",
                f"{log_gain:.2f}%" if log_gain is not None else "N/A",
                delta=f"{books['log_loss']:.4f} → {combined['log_loss']:.4f}",
                delta_color="off",
            )

        if brier_gain is not None and log_gain is not None:
            if brier_gain > 0 and log_gain > 0:
                insight(
                    "No meaningful difference is evident after adding Polymarket data. "
                    "The observed reduction in forecasting error is minimal, "
                    "and statistical significance has not been established."
                )
            elif brier_gain <= 0 and log_gain <= 0:
                insight(
                    "Adding Polymarket does not improve the observed "
                    "metrics in this backtest."
                )
            else:
                insight(
                    "The two evaluation metrics show mixed results. "
                    "Additional testing is needed."
                )

    st.dataframe(
        df,
        hide_index=True,
        use_container_width=True,
        column_config={
            "model": st.column_config.TextColumn("Model"),
            "games": st.column_config.NumberColumn("Games", format="%d"),
            "brier": st.column_config.NumberColumn("Brier Score", format="%.4f"),
            "log_loss": st.column_config.NumberColumn("Log Loss", format="%.4f"),
        },
    )

    st.caption(
        "Positive improvement means lower forecasting error. "
        "Percentages are calculated from the rounded backtest scores."
    )


# ==========================================
# 3. League Breakdown
# ==========================================

def league_section():
    section_label("02", "LEAGUE ANALYSIS")

    st.header("Forecasting Performance by League")

    st.caption(
        "Compare forecasting accuracy across NBA, NFL, and NHL."
    )

    df = query(f"""
      with p as (
        select upper(league) as league,
               team_won, p_model, book_mid, poly_mid
        from {BACKTEST}
        where feature_set = 'book_only'
      )
      select league, 'Our model' as forecaster,
             avg(pow(p_model - team_won, 2)) as brier,
             count(*) as games
      from p group by 1
      union all
      select league, 'Sportsbooks',
             avg(pow(book_mid - team_won, 2)), count(*)
      from p group by 1
      union all
      select league, 'Polymarket',
             avg(pow(poly_mid - team_won, 2)), count(*)
      from p group by 1
    """)

    if df.empty:
        st.info("No league results yet.")
        return

    df["brier"] = pd.to_numeric(df["brier"], errors="coerce")
    df = df.dropna(subset=["brier"])

    if df.empty:
        st.info("No valid league results yet.")
        return

    with st.container(border=True):

        base = alt.Chart(df).encode(
            x=alt.X(
                "league:N",
                title=None,
                sort=["NBA", "NFL", "NHL"],
                axis=alt.Axis(labelAngle=0),
            ),
            xOffset=alt.XOffset(
                "forecaster:N",
                sort=ORDER,
            ),
            y=alt.Y(
                "brier:Q",
                title="Brier score",
                scale=alt.Scale(
                    domain=[
                        0,
                        max(0.28, float(df["brier"].max()) + 0.03)
                    ]
                ),
            ),
            color=color_encoding(),
            tooltip=[
                alt.Tooltip("league:N", title="League"),
                alt.Tooltip("forecaster:N", title="Forecaster"),
                alt.Tooltip("brier:Q", title="Brier", format=".4f"),
                alt.Tooltip("games:Q", title="Games"),
            ],
        )

        bars = base.mark_bar(
            cornerRadiusTopLeft=5,
            cornerRadiusTopRight=5,
        )

        labels = base.mark_text(
            dy=-9,
            fontSize=11,
            color="#14243C",
        ).encode(
            text=alt.Text("brier:Q", format=".4f")
        )

        st.altair_chart(
            style_chart(
                (bars + labels).properties(height=320)
            ),
            use_container_width=True,
        )

    games = df.drop_duplicates("league").set_index("league")["games"]

    st.caption(
        "Games per league: "
        + " · ".join(f"{lg}: {int(n)}" for lg, n in games.items())
    )

    winners = []

    for league, group in df.groupby("league"):
        minimum = group["brier"].min()
        names = group.loc[
            group["brier"] == minimum, "forecaster"
        ].tolist()

        winners.append(f"{league}: {' / '.join(names)}")

    insight(
        "Lowest observed Brier score by league — "
        + "; ".join(winners)
        + "."
    )


# ==========================================
# 4. Live Monitoring
# ==========================================

def live_section():
    section_label("05", "LIVE MONITORING")

    st.header("Live Production Performance")

    st.caption(
        "Forecasting accuracy since the model went into production."
    )

    df = query(f"""
      select forecaster, week_start, cum_games, cum_brier
      from `{PROJECT}.mart.rpt_model_monitoring`
    """)

    if df.empty:
        st.info("No finished games with live predictions yet.")
        return

    n_games = int(pd.to_numeric(df["cum_games"], errors="coerce").max())
    st.markdown(f"**Based on {n_games} finished games** since the model went into production.")

    cumulative_brier_chart(df)

    st.caption(
        "This live sample is still small, so differences are too early to call. "
        "Use the historical backtest for a broader comparison."
    )


# ==========================================
# 5. Calibration
# ==========================================

def calibration_section():
    section_label("04", "PROBABILITY CALIBRATION")

    st.header("How Reliable Are Market Predictions?")

    st.caption(
        "When a market predicts a 60% chance of winning, "
        "does the team actually win approximately 60% of the time?"
    )

    df = query(f"""
      select venue, avg_predicted, actual_win_rate, n_games
      from `{PROJECT}.mart.rpt_calibration`
      order by venue, avg_predicted
    """)

    if df.empty:
        st.info("No calibration results yet.")
        return

    for column in ["avg_predicted", "actual_win_rate", "n_games"]:
        df[column] = pd.to_numeric(df[column], errors="coerce")

    df = df.dropna(
        subset=["avg_predicted", "actual_win_rate", "n_games"]
    )

    df["venue"] = df["venue"].replace({
        "polymarket": "Polymarket",
        "sportsbooks": "Sportsbooks",
    })

    if df.empty:
        st.info("No valid calibration results yet.")
        return

    diagonal = alt.Chart(
        pd.DataFrame({
            "predicted": [0, 1],
            "actual": [0, 1],
        })
    ).mark_line(
        strokeDash=[6, 5],
        color="#94A3B8",
        strokeWidth=2,
    ).encode(
        x=alt.X(
            "predicted:Q",
            scale=alt.Scale(domain=[0, 1]),
            axis=alt.Axis(format=".0%"),
            title="Predicted win probability",
        ),
        y=alt.Y(
            "actual:Q",
            scale=alt.Scale(domain=[0, 1]),
            axis=alt.Axis(format=".0%"),
            title="Actual win rate",
        ),
    )

    points = alt.Chart(df).mark_circle(
        opacity=0.8,
        stroke="white",
        strokeWidth=1,
    ).encode(
        x=alt.X(
            "avg_predicted:Q",
            title="Predicted win probability",
            scale=alt.Scale(domain=[0, 1]),
            axis=alt.Axis(format=".0%"),
        ),
        y=alt.Y(
            "actual_win_rate:Q",
            title="Actual win rate",
            scale=alt.Scale(domain=[0, 1]),
            axis=alt.Axis(format=".0%"),
        ),
        color=alt.Color(
            "venue:N",
            title=None,
            scale=alt.Scale(
                domain=["Polymarket", "Sportsbooks"],
                range=["#F59E0B", "#2563EB"],
            ),
            legend=alt.Legend(orient="bottom"),
        ),
        size=alt.Size(
            "n_games:Q",
            title="Games",
            scale=alt.Scale(range=[35, 650]),
            legend=alt.Legend(orient="bottom"),
        ),
        tooltip=[
            alt.Tooltip("venue:N", title="Market"),
            alt.Tooltip(
                "avg_predicted:Q",
                title="Predicted",
                format=".1%",
            ),
            alt.Tooltip(
                "actual_win_rate:Q",
                title="Actual",
                format=".1%",
            ),
            alt.Tooltip("n_games:Q", title="Games"),
        ],
    )

    with st.container(border=True):
        left, center, right = st.columns([1, 5, 1])

        with center:
            st.altair_chart(
                style_chart(
                    (diagonal + points).properties(height=400)
                ),
                use_container_width=True,
            )

        st.caption(
            "Dashed diagonal = perfect calibration. "
            "Larger circles represent more games."
        )

    c1, c2, c3 = st.columns(3)

    with c1:
        st.markdown("**Above the line**")
        st.caption(
            "Actual win rate is higher than predicted. "
            "The market underestimates the probability."
        )

    with c2:
        st.markdown("**On the line**")
        st.caption(
            "Predicted probabilities match observed outcomes."
        )

    with c3:
        st.markdown("**Below the line**")
        st.caption(
            "Actual win rate is lower than predicted. "
            "The market overestimates the probability."
        )


# ==========================================
# Render Dashboard
# ==========================================


def overview_section():
    st.header("Key Findings")
    st.caption("A snapshot of our historical forecasting results.")

    df = query(f"""
        select
            feature_set,
            count(*) as observations,
            avg(pow(p_model - team_won, 2)) as model_brier,
            avg(pow(book_mid - team_won, 2)) as book_brier,
            avg(pow(poly_mid - team_won, 2)) as poly_brier
        from {BACKTEST}
        where feature_set in ('book_only', 'book_poly')
        group by feature_set
    """)

    if df.empty:
        st.info("No historical results available yet.")
        return

    df = df.set_index("feature_set")

    if "book_only" not in df.index:
        st.info("No baseline model results available.")
        return

    baseline = df.loc["book_only"]

    scores = pd.Series({
        "Our model": baseline["model_brier"],
        "Polymarket": baseline["poly_brier"],
        "Sportsbooks": baseline["book_brier"],
    })

    scores = pd.to_numeric(
        scores, errors="coerce"
    ).dropna()

    if scores.empty:
        st.info("No valid forecasting scores available.")
        return

    best_name = scores.idxmin()
    best_score = float(scores.min())

    improvement = None

    if "book_poly" in df.index:
        old_score = float(baseline["model_brier"])
        new_score = float(
            df.loc["book_poly", "model_brier"]
        )

        if old_score > 0 and pd.notna(new_score):
            improvement = (
                (old_score - new_score)
                / old_score * 100
            )


    c1, c2, c3 = st.columns(3)

    with c1:
        metric_card(
            "Lowest Observed Brier",
            best_name,
            f"{best_score:.4f} · lead not statistically significant"
        )

    with c2:
        metric_card(
            "Historical Predictions",
            f"{int(baseline['observations']):,}",
            "NBA · NFL · NHL | Walk-forward backtest"
        )

    with c3:
        metric_card(
            "Brier Change with Polymarket",
            f"{improvement:.2f}%"
            if improvement is not None else "N/A",
            "No meaningful difference"
        )

    st.caption(
        "Results are based on historical observations. "
        "Small differences may not be statistically significant."
    )


safe("key findings", overview_section)
st.divider()

safe("the backtest", backtest_section)
st.divider()

safe("the league breakdown", league_section)
st.divider()

safe("the Polymarket comparison", polymarket_value_section)
st.divider()

safe("calibration", calibration_section)
st.divider()

safe("live monitoring", live_section)
st.divider()

st.caption("POWERED BY")

st.markdown(
    "**BigQuery** · **Vertex AI** · **dbt** · **Streamlit**"
)

st.caption("BA882 | Team 8 | Boston University")
