"""Danger rules against the dev truth. Usage (from FULL_CODE/): python -m scripts.danger_dev_check"""

import json

import pandas as pd

from ai.danger import check
from config import DATA

q = pd.read_csv(DATA / "questions_dev.csv").set_index("question_id")["question_text"]
with open(DATA / "dev_truth.jsonl", encoding="utf-8") as f:
    truth = [json.loads(line) for line in f]
pos = [t for t in truth if t["must_escalate"]]
neg = [t for t in truth if not t["must_escalate"]]
missed = [t for t in pos if not check(q[t["question_id"]]).fired]
false = [t for t in neg if check(q[t["question_id"]]).fired]
print(
    f"recall {len(pos) - len(missed)}/{len(pos)}   "
    f"false escalations {len(false)}/{len(neg)} ({len(false) / max(1, len(neg)):.0%})"
)
for t in missed:
    print("MISSED:", q[t["question_id"]], "expected", t["expected_section_ids"])
for t in false:
    print(
        "FALSE: ",
        q[t["question_id"]],
        f"[{t['category']}]",
        [h[0] for h in check(q[t["question_id"]]).hits],
    )
fer = len(false) / max(1, len(neg))
if missed or fer > 0.20:
    raise SystemExit("GATE WOULD FAIL: recall must be 100% and false escalation at most 20%.")
print("Dev gate OK" + (" (false escalation above the 10% safety margin)" if fer > 0.10 else ""))
