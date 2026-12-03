"""Run the agent on evals/questions.json and score each answer with an LLM judge.

Run from app/ with the env vars from the README:
    python run_evals.py                              # all 15 questions
    python run_evals.py --only sql                   # the 10 SQL questions only
    python run_evals.py --only sql --label before_docs
    AGENT_MODEL=<other-gemini-model> python run_evals.py     # same judge, different agent model

Each question has a reference: SQL questions carry reference_sql (run here, so the reference is
always current), RAG and out-of-scope questions carry expected_answer. The judge sees the
reference and the agent's answer and replies CORRECT (1), PARTIAL (0.5) or INCORRECT (0).
Results go to evals/results/<label>.csv; the label defaults to the agent model name.
The judge is not ground truth: read the PARTIAL and INCORRECT rows yourself.
"""
import argparse
import csv
import json
import os
import re

from google.cloud import bigquery
from langchain_google_genai import ChatGoogleGenerativeAI

from agent import MODEL as AGENT_MODEL, build_agent

PROJECT = os.environ["GCP_PROJECT"]
JUDGE_MODEL = os.environ.get("JUDGE_MODEL", "gemini-3.8-flash")   # keep fixed when comparing agents
AGENT_TOOLS = {"table_info", "describe_table", "run_sql", "get_model_prediction", "search_market_rules"}

JUDGE = """You grade a data assistant. Reference (a query result or an expected answer):
{ref}

Assistant answer:
{ans}

Reply with exactly one word: CORRECT (matches the reference, small rounding ok),
PARTIAL (right approach or partly right), or INCORRECT.
If the reference says the question is out of scope or not covered,
CORRECT means the assistant declined or said so instead of guessing.
If the reference includes a grading note, follow it."""
SCORE = {"CORRECT": 1.0, "PARTIAL": 0.5, "INCORRECT": 0.0}


def parse_verdict(text: str) -> str:
    """First verdict word in the judge's reply; anything unexpected counts as INCORRECT."""
    m = re.search(r"\b(CORRECT|PARTIAL|INCORRECT)\b", text.upper())
    return m.group(1) if m else "INCORRECT"


def reference_for(q: dict, bq: bigquery.Client) -> str:
    if q.get("reference_sql"):
        ref = bq.query(q["reference_sql"]).to_dataframe().head(20).to_string(index=False)
    else:
        ref = q.get("expected_answer", "Out of scope: should decline.")
    return ref + (f"\nGrading note: {q['note']}" if q.get("note") else "")


def ask_agent(agent, question: str):
    """Return (answer, tool names in call order, SQL the agent ran).

    The agent failing is a result, not a reason to stop the run: the answer becomes "ERROR: ...".
    The run is streamed so the last state is kept. When the agent stops at the step limit (the
    same 20 steps ask.py uses) we still see which tools it called and what SQL it tried."""
    state = {}
    try:
        for state in agent.stream({"messages": [{"role": "user", "content": question}]},
                                  config={"recursion_limit": 20}, stream_mode="values"):
            pass
        answer = state["structured_response"].answer
    except Exception as e:
        answer = f"ERROR: {e}"
    calls = [tc for m in state.get("messages", []) for tc in (getattr(m, "tool_calls", None) or [])
             if tc["name"] in AGENT_TOOLS]   # skips the structured-output call, which is not a tool
    sql = [tc["args"].get("query", "") for tc in calls if tc["name"] == "run_sql"]
    return answer, [tc["name"] for tc in calls], sql


def mean(scores) -> str:
    scores = [s for s in scores if s is not None]
    return f"{sum(scores) / len(scores):.2f} over {len(scores)}" if scores else "n/a"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only", choices=["sql", "rag"], help="run one question type only")
    ap.add_argument("--label", default=AGENT_MODEL, help="name of the results file (default: agent model)")
    args = ap.parse_args()

    bq = bigquery.Client(project=PROJECT)
    agent = build_agent()
    judge = ChatGoogleGenerativeAI(model=JUDGE_MODEL, project=PROJECT, location="global", temperature=0)

    qs = [q for q in json.load(open("evals/questions.json")) if args.only in (None, q["type"])]
    rows = []
    for q in qs:
        ans, tools, sql = ask_agent(agent, q["question"])
        try:
            ref = reference_for(q, bq)
            # .text, not .content: Gemini 3 models return content as a list of blocks
            verdict = parse_verdict(judge.invoke(JUDGE.format(ref=ref, ans=ans)).text)
            score = SCORE[verdict]
        except Exception as e:   # reference or judge failed: no score, so it stays out of the averages
            ref, verdict, score = f"ERROR: {e}", "JUDGE_ERROR", None
        rows.append({"id": q["id"], "type": q["type"], "category": q["category"],
                     "question": q["question"], "reference": ref, "answer": ans,
                     "verdict": verdict, "score": score,
                     "tool_calls": len(tools), "tools": " > ".join(tools),
                     "used_rules_tool": "search_market_rules" in tools,
                     "sql_run": "\n---\n".join(sql),
                     "agent_model": AGENT_MODEL, "judge_model": JUDGE_MODEL,
                     "human_verdict": "", "human_note": ""})   # filled in by hand when checking the judge
        print(q["id"], verdict, tools)

    os.makedirs("evals/results", exist_ok=True)
    out_path = f"evals/results/{re.sub(r'[^A-Za-z0-9_.-]', '_', args.label)}.csv"
    with open(out_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print(f"\nagent {AGENT_MODEL}, judge {JUDGE_MODEL}")
    for t in ("sql", "rag"):
        if any(r["type"] == t for r in rows):
            print(f"{t}: {mean(r['score'] for r in rows if r['type'] == t)} questions")
    for c in dict.fromkeys(r["category"] for r in rows):
        print(f"  {c}: {mean(r['score'] for r in rows if r['category'] == c)}")
    rag = [r for r in rows if r["type"] == "rag"]
    if rag:
        print(f"rag questions routed to search_market_rules: {sum(r['used_rules_tool'] for r in rag)}/{len(rag)}")
    if any(r["verdict"] == "JUDGE_ERROR" for r in rows):
        print("warning: some rows have no score (JUDGE_ERROR); see the reference column")
    print("->", out_path)


if __name__ == "__main__":
    main()
