import sys
from agent import build_agent

q = " ".join(sys.argv[1:]) or "Which 5 games in the latest snapshot have the biggest gap between the books and Polymarket?"
result = build_agent().invoke({"messages": [{"role": "user", "content": q}]}, config={"recursion_limit": 20})
for m in result["messages"]:
    m.pretty_print()
print("\nANSWER:", result["structured_response"].answer)
print("TABLES:", result["structured_response"].tables_used)
