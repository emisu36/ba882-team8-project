{{ config(materialized='incremental', unique_key='rules_hash', schema='ai_datasets') }}

-- Phase 3 RAG: Polymarket game rules are a few templates per league with team names and dates
-- swapped in. Normalise each market's text (first-mentioned team -> Team A, other -> Team B,
-- kickoff and deadline dates -> placeholders), then embed each distinct template once.
-- Incremental: only new templates, or ones whose embedding failed, go to the embedding model.
with mk as (
    select
        market_id,
        any_value(league)       as league,
        any_value(market_title) as market_title,
        any_value(rules_text)   as rules_text,
        array_agg(distinct team_name ignore nulls order by team_name) as teams
    from {{ ref('stg_polymarket_markets') }}
    where rules_text is not null and length(rules_text) > 20
    group by market_id
),

ord as (
    select
        league, market_title, rules_text, t0, t1,
        case when t1 is null then t0
             when strpos(rules_text, t1) = 0 then t0
             when strpos(rules_text, t0) = 0 then t1
             when strpos(rules_text, t0) <= strpos(rules_text, t1) then t0
             else t1 end as first_team
    from (select *, teams[safe_offset(0)] as t0, teams[safe_offset(1)] as t1 from mk)
),

norm as (
    select
        league,
        market_title,
        rules_text,
        regexp_replace(regexp_replace(
            replace(
                replace(rules_text, ifnull(first_team, ''), 'Team A'),
                ifnull(if(first_team = t0, t1, t0), ''), 'Team B'),
            r'scheduled for [^\n]*? ET', 'scheduled for [date and time] ET'),
            r'does not start by [^\n]*? ET', 'does not start by [deadline] ET') as template
    from ord
),

rules as (
    select
        to_hex(md5(template))       as rules_hash,
        any_value(league)           as league,
        count(*)                    as n_markets,
        any_value(market_title)     as example_market,
        any_value(rules_text)       as example_text,
        template                    as content
    from norm
    group by template
)

select
    rules_hash,
    league,
    n_markets,
    example_market,
    example_text,
    content,
    ml_generate_embedding_result    as embedding,
    ml_generate_embedding_status    as embed_status,
    current_timestamp()             as embedded_at
from ML.GENERATE_EMBEDDING(
    MODEL `{{ target.project }}.staging.embed_model`,
    (
        select * from rules
        {% if is_incremental() %}
        where rules_hash not in (select rules_hash from {{ this }} where embed_status = '')
        {% endif %}
    ),
    STRUCT(TRUE AS flatten_json_output, 'RETRIEVAL_DOCUMENT' AS task_type)
)
