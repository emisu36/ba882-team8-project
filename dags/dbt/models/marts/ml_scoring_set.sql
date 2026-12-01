{{ config(materialized='table', schema='ai_datasets') }}

-- Phase 2 batch inference: the games to score right now.
-- Home side, newest snapshot, game not started, no result yet.
-- Same columns as ml_training_set, so the saved model reads it directly.
select *
from {{ ref('ml_features') }}
where is_home
  and team_won is null
  and hours_to_start > 0
  and snapshot_hour = (select max(snapshot_hour) from {{ ref('ml_features') }})
