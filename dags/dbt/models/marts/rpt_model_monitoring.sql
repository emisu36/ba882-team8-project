{{ config(materialized='view') }}

-- Phase 2 monitoring: how each forecaster did on finished games the model had NOT seen
-- when it predicted. One row per forecaster per week, plus running (cumulative) totals.
-- Lower Brier / log loss = better.
with g as (
    select * from {{ ref('fct_model_predictions') }}
    where team_won is not null
),

long as (
    select game_date, team_won, 'Our model' as forecaster, p_model as p from g
    union all
    select game_date, team_won, 'Sportsbooks', book_mid from g
    union all
    select game_date, team_won, 'Polymarket', poly_mid from g
),

wk as (
    select
        forecaster,
        date_trunc(game_date, isoweek) as week_start,
        count(*) as n_games,
        sum(pow(p - team_won, 2)) as sq_err,
        sum(-(team_won * ln(least(greatest(p, 1e-6), 1 - 1e-6))
              + (1 - team_won) * ln(1 - least(greatest(p, 1e-6), 1 - 1e-6)))) as ll_sum,
        avg(p) as avg_predicted,
        avg(team_won) as home_win_rate
    from long
    group by 1, 2
)

select
    forecaster,
    week_start,
    n_games,
    sq_err / n_games as brier,
    ll_sum / n_games as log_loss,
    avg_predicted,
    home_win_rate,
    sum(n_games) over w as cum_games,
    sum(sq_err) over w / sum(n_games) over w as cum_brier
from wk
window w as (
    partition by forecaster order by week_start
    rows between unbounded preceding and current row
)
