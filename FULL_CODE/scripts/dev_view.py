import json

import pandas as pd

from config import DATA

q = pd.read_csv(DATA / "questions_dev.csv")
with open(DATA / "dev_truth.jsonl", encoding="utf-8") as f:
    t = pd.DataFrame([json.loads(line) for line in f])
df = q.merge(t, on="question_id")

print(df["category"].value_counts(), "\n")
for _, r in df.sort_values("category").iterrows():
    print(f"[{r.category}] esc={r.must_escalate} oos={r.out_of_scope} cite={r.expected_section_ids}")
    print("   Q:", r.question_text)
    print("   facts:", r.key_facts)
    print("   note:", r.notes, "\n")
