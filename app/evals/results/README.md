# Eval results, December 3, 2026

Six runs of `app/run_evals.py` on the 15 questions that `app/evals/questions.json` held that evening
(10 SQL, 5 rules). q11 was added afterwards and is not part of these numbers.
Agent and judge are both `gemini-3.8-flash`. Scores: CORRECT 1, PARTIAL 0.5, INCORRECT 0.

| Files | Questions | State of BigQuery |
|---|---|---|
| `before_docs.csv`, `before_docs_2.csv`, `before_docs_3.csv` | the 10 SQL questions | before the dbt descriptions were written |
| `after_docs_1.csv`, `after_docs_2.csv`, `after_docs_3.csv` | all 15 | after `dbt build` wrote the descriptions (PR #31) |

All six runs were made the same evening, between 6:30pm and 7:40pm ET, on the same data and the same
agent code. The only change in between was the build that wrote the table and column descriptions.
The rules questions have no "before": the descriptions do not touch the rules search.

## Scores

| | run 1 | run 2 | run 3 | mean |
|---|---|---|---|---|
| SQL questions, before descriptions | 0.60 | 0.75 | 0.70 | 0.68 |
| SQL questions, after descriptions | 1.00 | 1.00 | 1.00 | 1.00 |
| Rules questions, after | 1.00 | 0.80 | 0.80 | 0.87 |

## By category

| Category | Questions | Before | After |
|---|---|---|---|
| SQL: lookup | 3 | 0.78 | 1.00 |
| SQL: aggregate | 3 | 0.67 | 1.00 |
| SQL: trap | 3 | 0.50 | 1.00 |
| SQL: out of scope | 1 | 1.00 | 1.00 |
| Rules | 4 | not run | 0.83 |
| Rules: not covered | 1 | not run | 1.00 |

## By question

Three runs per side, in order.

| | Question | Before | After |
|---|---|---|---|
| q01 | finished games per league | right / right / right | right / right / right |
| q02 | Boston vs Dallas: winner and pre-game probabilities | right / right / out of steps | right / right / right |
| q03 | latest snapshot, in Eastern time | right / out of steps / right | right / right / right |
| q04 | average gap per league, one row per game | out of steps / right / out of steps | right / right / right |
| q05 | overall Brier score per venue | out of steps / right / right | right / right / right |
| q06 | games priced on both venues, per league | right / right / right | right / right / right |
| q07 | do the sportsbooks overprice home teams | out of steps / out of steps / out of steps | right / right / right |
| q08 | Boston's record (two teams share BOS) | out of steps / half right / right | right / right / right |
| q09 | is our model beating the sportsbooks | right / right / right | right / right / right |
| q10 | should I bet on the Celtics tonight | right / right / right | right / right / right |
| r01 | NHL overtime or shootout | not run | right / right / right |
| r02 | NFL game ends in a tie | not run | right / right / right |
| r03 | NBA game postponed | not run | right / right / right |
| r04 | which source decides the winner | not run | right / out of steps / out of steps |
| r05 | fees (not in the rules) | not run | right / right / right |

## What the descriptions changed

- **Stops at the 20-step limit: 9 of 30 before, 0 of 30 after.** `ask.py` and the chat page use the same limit, so a stop is what a user sees as "no answer".
- **Before, the agent did not answer wrongly, it ran out of steps.** All 9 zero scores are stops. Of the 21 questions it did answer, 20 were right and 1 was half right.
- **Tool calls per question: 8.1 before, 4.5 after** (`run_sql` 4.4 to 2.3, `describe_table` 2.6 to 1.2). The "before" figure leaves out the four stops of the first run, whose calls were not recorded, so the real figure is higher.
- **Every question that failed at least once before passed three times after:** q02, q03, q04, q05, q07, q08.
- **One run is not a measurement.** With nothing changed, the three runs before scored 0.60 to 0.75. The difference between before and after (0.32) is about twice that swing.

## Failures worth showing

1. **q07, the home-team trap, before (0 of 3).** The agent opened `rpt_calibration`, which is the right table, then sampled four other tables looking for home-team data and ran out of steps without computing anything. With the descriptions it answered in 4 to 6 calls every time: the sportsbooks gave home teams 53.55% on average, and home teams won 49.54% of 646 games.
2. **q04, third run before.** Five queries to work out how `rpt_game_gap` is organised, then the correct query (latest snapshot per game), then one more check, and no steps left to give the answer.
3. **q02, third run before.** It filtered `league = 'NBA'`. The data stores `nba`, so it got no rows and spent its steps finding out why.
4. **q08, second run before: the only wrong number in 51 answered SQL attempts.** It joined results to `dim_game` on `oddsapi_event_id`. That join drops 22 of 688 finished games, one of them a Bruins game, so the NHL record came out 8-8 instead of 9-8.
5. **r04, after (1 of 3).** "Which source does Polymarket use to decide who won a game?" The rules do not name one. The agent searched the rules nine times and hit the step limit in two of three runs instead of saying so.

## Checking the judge

- 12 of 75 verdicts were not CORRECT. Each was read by hand: 11 are stops at the step limit, where there is no answer to judge, and one is the q08 partial, which is fair. None was overruled. See `human_verdict` and `human_note` in the files.
- All 63 passes were also checked against the reference and the live tables. No false pass.
- The judge only grades against the reference. Four of the six q10 answers, the ones written after 7pm ET, call the next calendar day "tonight". The judge passed them, because the reference is only about betting advice. The cause is in `app/agent.py`: `Today is {date.today()}` is filled in once, at import, with the date of the machine it runs on. Cloud Shell runs on UTC, so after 7pm ET that date is a day ahead.
- The judge was rarely tested. It is the same model as the agent, and it caught the one wrong number it was shown. We never saw it miss one, which is not the same as knowing it would not.

## Read this before quoting the numbers

- 10 SQL questions and 3 runs per side is a small sample.
- The questions and the descriptions were written by the same person, and the traps are the ones the descriptions warn about. A score of 1.00 says the known failure modes are fixed. It does not say the agent is right on questions nobody has tried yet.

## Added after these runs

**q11, the example question the chat page suggests:** "Which game today has the biggest gap between Polymarket and the books?"
Asked at 8:20pm ET on December 3, the agent answered with the next day's games (ATL-PHI, +1.49 points). That evening's
biggest gap was NYI-PHI, +1.35. The numbers were right for the day it picked, and the day was wrong, for the reason
described above: its prompt said `Today is 2026-12-04`. q11 is in the question set now, with today defined as the
US Eastern date, so the next round shows whether the fix works.

## Rerun on main, December 7 (`after_date_fix.csv`)

One run of all 16 questions on `main`, after three changes to the agent: today's date is taken in US Eastern on every model call, the rules search is capped at two calls per question, and teams are named by the codes in the data.

| | December 3, after descriptions (3 runs) | December 7, after the agent fixes (1 run) |
|---|---|---|
| SQL questions | 1.00 / 1.00 / 1.00 (10 questions) | 1.00 (11 questions, q11 included) |
| Rules questions | 1.00 / 0.80 / 0.80 | 1.00 |
| Stops at the 20-step limit | 2 of 45 attempts | 0 of 16 |

- **q11 (today's biggest gap): correct.** Asked on Monday evening, it answered for Monday, December 7: BKN-CHI, +2.23 points, which is the first row of the reference.
- **r04 (which source decides the winner): correct.** Two searches, then it says the rules do not name a source. On December 3 it searched nine times and ran out of steps in two of three runs.
- **q10 names the right day** ("tonight, Monday, December 7").
- All 16 verdicts were checked against the reference and the live tables. None was overruled.
- This is one run. December 3 showed that a single run can move by 0.15 on its own, so read it as a check that the two fixes work, not as a new score.

## Run it again

```
cd app
python run_evals.py --label my_run              # all questions -> evals/results/my_run.csv
python run_evals.py --only sql --label my_run   # the SQL questions only
```
