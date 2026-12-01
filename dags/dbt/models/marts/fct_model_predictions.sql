{{ config(materialized='view') }}

-- Phase 2 inference results: one row per game.
-- Our model's FINAL pre-game prediction (latest snapshot before start), next to the
-- sportsbook and Polymarket prices from that same snapshot, plus the result.
-- team_won is null until the game is settled (= upcoming games).
-- View, so new rows in mlops.predictions show up right away.
with p as (
    select
        *,
        row_number() over (
            partition by league, game_date, matchup_code
            order by snapshot_hour desc, predicted_at desc
        ) as rn
    from {{ source('mlops', 'predictions') }}
    where snapshot_hour < commence_ts
)

select
    p.league,
    p.game_date,
    p.matchup_code,
    p.team_code as home_team,
    p.commence_ts,
    p.snapshot_hour,
    p.model_version_id,
    p.p_model,
    p.book_mid,
    p.poly_mid,
    r.winner_code,
    case
        when r.winner_code is null then null
        when r.winner_code = p.team_code then 1
        else 0
    end as team_won
from p
left join {{ ref('fct_game_result') }} as r
    using (league, game_date, matchup_code)
where p.rn = 1
