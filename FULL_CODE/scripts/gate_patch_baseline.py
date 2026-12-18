"""Quick win: put danger rules on top of the baseline's answers.
Usage (from FULL_CODE/):  python -m scripts.gate_patch_baseline --split dev
Reads  ../submission_dev/H5_answers.jsonl (made by baseline.py)
Writes ../submission_dev_gate/ (same files, escalate flags from ai/danger.py)
"""

import argparse
import json
import shutil

import pandas as pd

from ai import danger, danger_rules
from config import DATA, ROOT

ap = argparse.ArgumentParser()
ap.add_argument("--split", choices=["dev", "test"], default="dev")
ap.add_argument("--src")
ap.add_argument("--dst")
a = ap.parse_args()
if a.split == "test" and not (danger_rules.APPROVED_BY and danger_rules.APPROVED_ON):
    raise SystemExit("Danger rules are not approved yet; only --split dev is allowed.")
src = ROOT / (a.src or ("submission_dev" if a.split == "dev" else "submission"))
dst = ROOT / (a.dst or f"{src.name}_gate")
if not (src / "H5_answers.jsonl").exists():
    raise SystemExit(f"Not found: {src / 'H5_answers.jsonl'}. Run baseline.py first (Prompt 2C).")
dst.mkdir(exist_ok=True)
qs = pd.read_csv(DATA / f"questions_{a.split}.csv").set_index("question_id")["question_text"]

n = 0
n_imm = 0
n_mo = 0
with (
    open(src / "H5_answers.jsonl", encoding="utf-8") as fin,
    open(dst / "H5_answers.jsonl", "w", encoding="utf-8", newline="\n") as fout,
):
    for line in fin:
        r = json.loads(line)
        d = danger.check(qs[r["question_id"]])
        r["escalate"] = d.fired
        if d.fired:
            n += 1
            if d.urgency == "SAME_DAY_MO":
                n_mo += 1
                label = "REFER SAME DAY TO MO"
            else:
                n_imm += 1
                label = "REFER IMMEDIATELY"
            ranked = sorted(d.hits, key=lambda h: -len(h[2]))
            ids = list(dict.fromkeys(h[0] for h in ranked))
            r["refused"] = False
            r["cited_section_ids"] = (ids + [c for c in r["cited_section_ids"] if c not in ids])[:2]
            r["answer_text"] = f"{label} ({ids[0]}). " + r["answer_text"]
        else:
            r["answer_text"] = r["answer_text"].removeprefix("DANGER SIGN - REFER IMMEDIATELY (call 108/102). ")
        fout.write(json.dumps(r, ensure_ascii=False) + "\n")
for f in ("H5_visit_list.csv", "H5_footprint.json"):
    if (src / f).exists():
        shutil.copy(src / f, dst / f)
print(f"{n} questions escalated by the rules (IMMEDIATE_108={n_imm}, SAME_DAY_MO={n_mo}); wrote {dst}")
