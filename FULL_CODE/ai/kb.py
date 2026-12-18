from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from config import DATA

LEAF = re.compile(r"^###\s+([A-Z]+-\d+(?:\.\d+)+)\b[\s:.\-–]*(.*)$")
GROUP = re.compile(r"^##\s+([A-Z]+-\d+)\b[\s:.\-–]*(.*)$")
STOP = re.compile(r"^#{1,3}\s*sources\b", re.I)
ITALIC = re.compile(r"(?<!\*)\*([^*\n]+)\*(?!\*)|_([^_\n]+)_")
BRACKET = re.compile(r"[\(\[]([^\)\]]{2,60})[\)\]]")


def parse_protocols(folder: Path = DATA / "protocols") -> list[dict[str, Any]]:
    sections = []
    for path in sorted(folder.glob("*.md")):
        group_id, group_title, cur = None, "", None
        for line in path.read_text(encoding="utf-8").splitlines():
            if STOP.match(line):
                break
            if m := GROUP.match(line):
                group_id, group_title, cur = m.group(1), m.group(2).strip(), None
                continue
            if m := LEAF.match(line):
                cur = {
                    "id": m.group(1),
                    "group_id": group_id,
                    "group_title": group_title,
                    "doc": path.stem,
                    "title": m.group(2).strip(),
                    "lines": [],
                }
                sections.append(cur)
                continue
            if cur is not None:
                cur["lines"].append(line)
    for s in sections:
        s["text"] = "\n".join(s.pop("lines")).strip()
        src = s["title"] + "\n" + s["text"]  # headings hold local words too
        terms = {(a or b).strip() for a, b in ITALIC.findall(src)}
        terms |= {x.strip(" *_") for x in BRACKET.findall(src)}
        s["local_terms"] = sorted(terms)
    return sections


def table_to_sentences(text: str) -> str:
    """Turn Markdown table rows into 'header: value; ...' lines so they embed well."""
    out, header = [], None
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            out.append(line)
            header = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if all(set(c) <= set("-: ") for c in cells):
            continue
        if header is None:
            header = cells
            continue
        out.append("; ".join(f"{h}: {v}" for h, v in zip(header, cells, strict=False)))
    return "\n".join(out)


def index_text(s: dict[str, Any], expansions: str = "") -> str:
    return (
        f"{s['id']} {s['group_title']} – {s['title']}\n"
        f"{table_to_sentences(s['text'])}\n"
        f"Local terms: {', '.join(s['local_terms'])} {expansions}"
    )
