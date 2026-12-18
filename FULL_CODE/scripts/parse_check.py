"""Show what the protocol parser found. Usage (from FULL_CODE/): python -m scripts.parse_check"""

from collections import Counter

from ai.kb import parse_protocols
from config import DATA

secs = parse_protocols()
print(f"{len(secs)} leaf sections parsed")
for doc, n in sorted(Counter(s["doc"] for s in secs).items()):
    print(f"  {doc}: {n} leaves")
for path in sorted((DATA / "protocols").glob("*.md")):
    lines = path.read_text(encoding="utf-8").splitlines()
    leaves = sum(1 for line in lines if line.startswith("### "))
    groups = sum(1 for line in lines if line.startswith("## ") and "source" not in line.lower())
    print(f"  file {path.name}: {groups} '## ' groups, {leaves} '### ' headings")
print("IDs:", [s["id"] for s in secs])
print("Local terms:", {s["id"]: s["local_terms"] for s in secs if s["local_terms"]})
