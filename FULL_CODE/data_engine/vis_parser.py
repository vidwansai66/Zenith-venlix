"""Machine-readable parser and strict validator for 09_VIS_daily_visit_list_rules.md.

Extracts all VIS sections, tables, item codes, date offsets, thresholds, priority tiers,
exceptions, and source citations directly from the protocol Markdown without inventing
or simplifying rules.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from config import TODAY_ISO, VIS_PROTOCOL_PATH

GROUP_RE = re.compile(r"^##\s+(VIS-\d+)\s+(.+?)\s*$")
LEAF_RE = re.compile(r"^###\s+(VIS-\d+\.\d+)\s+(.+?)\s*$")
SOURCES_RE = re.compile(r"^##\s+Sources\s*$", re.IGNORECASE)
ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")

REQUIRED_SECTIONS = (
    "VIS-1.1",
    "VIS-1.2",
    "VIS-1.3",
    "VIS-1.4",
    "VIS-2.1",
    "VIS-2.2",
    "VIS-2.3",
    "VIS-3.1",
    "VIS-4.1",
    "VIS-5.1",
    "VIS-5.2",
    "VIS-5.3",
    "VIS-6.1",
    "VIS-6.2",
)

EXPECTED_COUNTING_PARAMS = (
    "upcoming_horizon_days",
    "grace_days",
    "followup_interval_days",
    "td2_gap_days",
    "vaccine_list_age_to_days",
    "hbnc_age_to_days",
    "muac_age_from_days",
    "muac_age_to_days",
)

EXPECTED_HIGH_RISK_THRESHOLDS = (
    "pregnancy_hb_below_gdl",
    "systolic_at_or_above",
    "diastolic_at_or_above",
    "muac_below_cm",
    "newborn_age_max_days",
)


class VISParseError(ValueError):
    """Raised when VIS protocol parsing or strict validation fails."""


@dataclass(frozen=True)
class ParserIssue:
    """Single structural or semantic validation finding from parsing the VIS Markdown."""

    severity: str  # "ERROR" | "WARNING"
    section_id: str
    code: str
    message: str
    line_number: Optional[int] = None


@dataclass(frozen=True)
class MarkdownTable:
    """Raw Markdown table anchored to a VIS section and line range."""

    section_id: str
    headers: List[str]
    rows: List[List[str]]
    start_line: int
    end_line: int


@dataclass(frozen=True)
class VISSection:
    """Parsed VIS leaf section with original identifier, metadata, text, and raw tables."""

    section_id: str
    group_id: str
    group_title: str
    title: str
    is_block_rule: bool
    start_line: int
    end_line: int
    raw_text: str
    tables: List[MarkdownTable] = field(default_factory=list)


@dataclass(frozen=True)
class ANCRule:
    """Single ANC check-up window parsed from VIS-2.1."""

    rule_id: str
    item: str
    sequence_number: int
    opens_days_since_lmp: int
    closes_days_since_lmp: int
    status_within_window: str
    overdue_condition: str
    source_section: str
    clinical_source: str


@dataclass(frozen=True)
class VaccineRule:
    """Single vaccine schedule row parsed from VIS-3.1."""

    rule_id: str
    item: str
    due_from_age_days: int
    not_after_age_days: Optional[int]
    not_after_age_raw: str
    previous_dose: Optional[str]
    min_gap_days: Optional[int]
    source_section: str
    clinical_source: str


@dataclass(frozen=True)
class HBNCSchedule:
    """HBNC newborn visit days schedule parsed from VIS-4.1."""

    rule_id: str
    place_of_delivery: str
    visit_days: List[int]
    item_code_template: str
    max_items_per_baby: int
    source_section: str
    clinical_source: str


@dataclass(frozen=True)
class PriorityTier:
    """Priority tier definition parsed from VIS-6.1."""

    priority: int
    applies_to_statuses: List[str]
    requires_high_risk: Optional[bool]
    description: str
    source_section: str


@dataclass
class VISProtocolSpec:
    """Complete structured representation of 09_VIS_daily_visit_list_rules.md."""

    source_file: str
    document_title: str
    reference_date: str
    due_this_week_start: Optional[str]
    due_this_week_end: Optional[str]
    counting_conventions: Dict[str, int]
    anc_rules: List[ANCRule]
    td_rules: Dict[str, Any]
    hrp_rule: Dict[str, Any]
    vaccine_rules: List[VaccineRule]
    vaccine_exceptions: Dict[str, Any]
    hbnc_schedules: Dict[str, HBNCSchedule]
    high_risk_thresholds: Dict[str, float]
    high_risk_criteria: List[Dict[str, Any]]
    muac_rule: Dict[str, Any]
    ncd_rules: Dict[str, Any]
    priority_tiers: List[PriorityTier]
    output_schema: Dict[str, Any]
    sources: List[str]
    sections: Dict[str, VISSection]
    issues: List[ParserIssue] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return not any(i.severity == "ERROR" for i in self.issues)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_file": self.source_file,
            "document_title": self.document_title,
            "reference_date": self.reference_date,
            "due_this_week_start": self.due_this_week_start,
            "due_this_week_end": self.due_this_week_end,
            "counting_conventions": self.counting_conventions,
            "anc_rules": [asdict(r) for r in self.anc_rules],
            "td_rules": self.td_rules,
            "hrp_rule": self.hrp_rule,
            "vaccine_rules": [asdict(r) for r in self.vaccine_rules],
            "vaccine_exceptions": self.vaccine_exceptions,
            "hbnc_schedules": {k: asdict(v) for k, v in self.hbnc_schedules.items()},
            "high_risk_thresholds": self.high_risk_thresholds,
            "high_risk_criteria": self.high_risk_criteria,
            "muac_rule": self.muac_rule,
            "ncd_rules": self.ncd_rules,
            "priority_tiers": [asdict(p) for p in self.priority_tiers],
            "output_schema": self.output_schema,
            "sources": self.sources,
            "section_index": [
                {
                    "section_id": s.section_id,
                    "group_id": s.group_id,
                    "group_title": s.group_title,
                    "title": s.title,
                    "is_block_rule": s.is_block_rule,
                    "line_range": [s.start_line, s.end_line],
                    "table_count": len(s.tables),
                }
                for s in self.sections.values()
            ],
            "validation": {
                "is_valid": self.is_valid,
                "error_count": sum(1 for i in self.issues if i.severity == "ERROR"),
                "warning_count": sum(1 for i in self.issues if i.severity == "WARNING"),
                "issues": [asdict(i) for i in self.issues],
            },
        }


def _extract_tables_from_lines(section_id: str, lines_with_nums: List[Tuple[int, str]]) -> List[MarkdownTable]:
    """Extract all GitHub-flavored Markdown tables inside a section."""
    tables: List[MarkdownTable] = []
    i = 0
    while i < len(lines_with_nums):
        ln, text = lines_with_nums[i]
        stripped = text.strip()
        if stripped.startswith("|") and stripped.endswith("|"):
            block: List[Tuple[int, str]] = []
            while i < len(lines_with_nums) and lines_with_nums[i][1].strip().startswith("|"):
                block.append(lines_with_nums[i])
                i += 1
            if len(block) >= 2:
                header_cells = [c.strip() for c in block[0][1].strip().strip("|").split("|")]
                sep_cells = [c.strip() for c in block[1][1].strip().strip("|").split("|")]
                is_sep = all(c and set(c) <= set("-: ") for c in sep_cells)
                start_row_idx = 2 if is_sep else 1
                data_rows = []
                for _, row_text in block[start_row_idx:]:
                    cells = [c.strip() for c in row_text.strip().strip("|").split("|")]
                    data_rows.append(cells)
                tables.append(
                    MarkdownTable(
                        section_id=section_id,
                        headers=header_cells,
                        rows=data_rows,
                        start_line=block[0][0],
                        end_line=block[-1][0],
                    )
                )
            continue
        i += 1
    return tables


def _parse_int(val: str, section_id: str, field_name: str, issues: List[ParserIssue], line_no: int) -> Optional[int]:
    try:
        return int(val.strip())
    except ValueError:
        issues.append(
            ParserIssue(
                "ERROR",
                section_id,
                "INVALID_INTEGER",
                f"Field {field_name!r} is not an integer: {val!r}",
                line_no,
            )
        )
        return None


def _parse_float_or_int(
    val: str, section_id: str, field_name: str, issues: List[ParserIssue], line_no: int
) -> Optional[float]:
    try:
        num = float(val.strip())
        return int(num) if num.is_integer() and "." not in val else num
    except ValueError:
        issues.append(
            ParserIssue(
                "ERROR",
                section_id,
                "INVALID_NUMBER",
                f"Field {field_name!r} is not numeric: {val!r}",
                line_no,
            )
        )
        return None


def _validate_iso_date(
    val: str,
    section_id: str,
    field_name: str,
    issues: List[ParserIssue],
    line_no: Optional[int] = None,
) -> Optional[str]:
    try:
        date.fromisoformat(val)
        return val
    except ValueError:
        issues.append(
            ParserIssue(
                "ERROR",
                section_id,
                "INVALID_DATE",
                f"Invalid ISO date for {field_name!r}: {val!r}",
                line_no,
            )
        )
        return None


def _extract_doc_title(lines: List[str], issues: List[ParserIssue]) -> str:
    """Extract top-level '# ...' document title or record MISSING_TITLE."""
    for line in lines:
        if line.startswith("# "):
            return line[2:].strip()
    issues.append(ParserIssue("ERROR", "DOCUMENT", "MISSING_TITLE", "Missing top-level '# ...' document title", 1))
    return ""


def _split_vis_sections(
    lines: List[str],
    issues: List[ParserIssue],
) -> Tuple[Dict[str, VISSection], List[str]]:
    """Split VIS markdown lines into numbered leaf sections and '## Sources' entries."""
    sections: Dict[str, VISSection] = {}
    sources: List[str] = []
    group_id, group_title = "", ""
    cur_meta: Optional[Dict[str, Any]] = None
    cur_lines: List[Tuple[int, str]] = []
    in_sources = False

    def flush_current() -> None:
        nonlocal cur_meta, cur_lines
        if cur_meta is None:
            return
        sid = cur_meta["section_id"]
        if sid in sections:
            issues.append(
                ParserIssue(
                    "ERROR", sid, "DUPLICATE_SECTION_ID", f"Duplicate leaf section ID {sid!r}", cur_meta["start_line"]
                )
            )
            cur_meta, cur_lines = None, []
            return
        end_line = cur_lines[-1][0] if cur_lines else cur_meta["start_line"]
        sections[sid] = VISSection(
            section_id=sid,
            group_id=cur_meta["group_id"],
            group_title=cur_meta["group_title"],
            title=cur_meta["title"],
            is_block_rule="[block rule]" in cur_meta["title"].lower(),
            start_line=cur_meta["start_line"],
            end_line=end_line,
            raw_text="\n".join(t for _, t in cur_lines).strip(),
            tables=_extract_tables_from_lines(sid, cur_lines),
        )
        cur_meta, cur_lines = None, []

    for idx, line in enumerate(lines, 1):
        if SOURCES_RE.match(line):
            flush_current()
            in_sources = True
        elif gm := GROUP_RE.match(line):
            in_sources = False
            flush_current()
            group_id, group_title = gm.group(1), gm.group(2).strip()
        elif lm := LEAF_RE.match(line):
            in_sources = False
            flush_current()
            cur_meta = {
                "section_id": lm.group(1),
                "group_id": group_id,
                "group_title": group_title,
                "title": lm.group(2).strip(),
                "start_line": idx,
            }
        elif in_sources:
            if line.strip().startswith("-"):
                sources.append(line.strip().lstrip("-").strip())
        elif cur_meta is not None:
            cur_lines.append((idx, line))
    flush_current()

    for req_sid in REQUIRED_SECTIONS:
        if req_sid not in sections:
            issues.append(ParserIssue("ERROR", req_sid, "MISSING_SECTION", f"Required section {req_sid!r} not found"))
    if not sources:
        issues.append(ParserIssue("WARNING", "Sources", "MISSING_SOURCES", "No '## Sources' entries found"))
    return sections, sources


def _parse_reference_and_week_dates(
    sections: Dict[str, VISSection],
    issues: List[ParserIssue],
) -> Tuple[str, Optional[str], Optional[str]]:
    """Parse VIS-1.1 reference date and VIS-1.2 due-this-week date range."""
    ref_date = ""
    if "VIS-1.1" in sections:
        m_dates = ISO_DATE_RE.findall(sections["VIS-1.1"].raw_text)
        if not m_dates:
            issues.append(ParserIssue("ERROR", "VIS-1.1", "MISSING_REFERENCE_DATE", "No YYYY-MM-DD date in VIS-1.1"))
        else:
            valid_dt = _validate_iso_date(
                m_dates[0], "VIS-1.1", "reference_date", issues, sections["VIS-1.1"].start_line
            )
            if valid_dt:
                ref_date = valid_dt
                if ref_date != TODAY_ISO:
                    issues.append(
                        ParserIssue(
                            "ERROR",
                            "VIS-1.1",
                            "REFERENCE_DATE_MISMATCH",
                            f"VIS-1.1 reference date {ref_date!r} != fixed TODAY {TODAY_ISO!r}",
                            sections["VIS-1.1"].start_line,
                        )
                    )

    week_start, week_end = None, None
    if "VIS-1.2" in sections:
        w_dates = ISO_DATE_RE.findall(sections["VIS-1.2"].raw_text)
        if len(w_dates) >= 2:
            week_start = _validate_iso_date(
                w_dates[0], "VIS-1.2", "due_this_week_start", issues, sections["VIS-1.2"].start_line
            )
            week_end = _validate_iso_date(
                w_dates[1], "VIS-1.2", "due_this_week_end", issues, sections["VIS-1.2"].start_line
            )
        else:
            issues.append(
                ParserIssue("WARNING", "VIS-1.2", "MISSING_WEEK_RANGE", "Expected 2 dates in VIS-1.2 due_this_week")
            )
    return ref_date, week_start, week_end


def _parse_counting_conventions(
    sections: Dict[str, VISSection],
    issues: List[ParserIssue],
) -> Dict[str, int]:
    """Parse VIS-1.3 counting conventions table."""
    counting_conventions: Dict[str, int] = {}
    if "VIS-1.3" not in sections:
        return counting_conventions
    sec = sections["VIS-1.3"]
    if not sec.tables:
        issues.append(ParserIssue("ERROR", "VIS-1.3", "MISSING_TABLE", "Expected Parameter | Value table in VIS-1.3"))
        return counting_conventions
    tbl = sec.tables[0]
    if tbl.headers != ["Parameter", "Value"]:
        issues.append(
            ParserIssue("ERROR", "VIS-1.3", "UNEXPECTED_HEADERS", f"Unexpected headers {tbl.headers}", tbl.start_line)
        )
    for row_idx, row in enumerate(tbl.rows):
        line_no = tbl.start_line + 2 + row_idx
        if len(row) != 2 or not row[0] or not row[1]:
            issues.append(ParserIssue("ERROR", "VIS-1.3", "MISSING_CELL", f"Incomplete row {row}", line_no))
            continue
        param, raw_val = row
        if param in counting_conventions:
            issues.append(
                ParserIssue("ERROR", "VIS-1.3", "DUPLICATE_RULE_ID", f"Duplicate parameter {param!r}", line_no)
            )
            continue
        if param not in EXPECTED_COUNTING_PARAMS:
            issues.append(
                ParserIssue("ERROR", "VIS-1.3", "UNSUPPORTED_PARAMETER", f"Unsupported parameter {param!r}", line_no)
            )
            continue
        iv = _parse_int(raw_val, "VIS-1.3", param, issues, line_no)
        if iv is not None:
            if iv < 0:
                issues.append(
                    ParserIssue("ERROR", "VIS-1.3", "NEGATIVE_VALUE", f"{param} cannot be negative: {iv}", line_no)
                )
            else:
                counting_conventions[param] = iv
    for exp_p in EXPECTED_COUNTING_PARAMS:
        if exp_p not in counting_conventions:
            issues.append(
                ParserIssue("ERROR", "VIS-1.3", "MISSING_PARAMETER", f"Missing parameter {exp_p!r}", tbl.start_line)
            )
    return counting_conventions


def _parse_anc_rules(sections: Dict[str, VISSection], issues: List[ParserIssue]) -> List[ANCRule]:
    """Parse VIS-2.1 ANC check-ups table."""
    anc_rules: List[ANCRule] = []
    if "VIS-2.1" not in sections:
        return anc_rules
    sec = sections["VIS-2.1"]
    if not sec.tables:
        issues.append(ParserIssue("ERROR", "VIS-2.1", "MISSING_TABLE", "Expected ANC windows table in VIS-2.1"))
        return anc_rules
    tbl = sec.tables[0]
    if tbl.headers != ["Item", "Opens (days since LMP)", "Closes (days since LMP)"]:
        issues.append(
            ParserIssue("ERROR", "VIS-2.1", "UNEXPECTED_HEADERS", f"Unexpected headers {tbl.headers}", tbl.start_line)
        )
    seen_anc: set[str] = set()
    for row_idx, row in enumerate(tbl.rows):
        line_no = tbl.start_line + 2 + row_idx
        if len(row) != 3 or any(not c for c in row):
            issues.append(ParserIssue("ERROR", "VIS-2.1", "MISSING_CELL", f"Incomplete row {row}", line_no))
            continue
        item, opens_raw, closes_raw = row
        if item in seen_anc:
            issues.append(ParserIssue("ERROR", "VIS-2.1", "DUPLICATE_RULE_ID", f"Duplicate ANC item {item!r}", line_no))
            continue
        m_seq = re.match(r"^ANC-(\d+)$", item)
        if not m_seq:
            issues.append(
                ParserIssue("ERROR", "VIS-2.1", "UNSUPPORTED_ITEM_CODE", f"Unsupported ANC code {item!r}", line_no)
            )
            continue
        seen_anc.add(item)
        opens_d = _parse_int(opens_raw, "VIS-2.1", f"{item}.opens", issues, line_no)
        closes_d = _parse_int(closes_raw, "VIS-2.1", f"{item}.closes", issues, line_no)
        if opens_d is None or closes_d is None:
            continue
        if opens_d < 0 or closes_d < opens_d:
            issues.append(
                ParserIssue(
                    "ERROR", "VIS-2.1", "INVALID_WINDOW", f"{item}: opens={opens_d}, closes={closes_d}", line_no
                )
            )
            continue
        anc_rules.append(
            ANCRule(
                rule_id=f"VIS-2.1:{item}",
                item=item,
                sequence_number=int(m_seq.group(1)),
                opens_days_since_lmp=opens_d,
                closes_days_since_lmp=closes_d,
                status_within_window="due_today",
                overdue_condition="today > lmp_date + closes_days_since_lmp",
                source_section="VIS-2.1",
                clinical_source="ANC-1.2",
            )
        )
    return anc_rules


def _parse_vaccine_row(
    row: List[str],
    line_no: int,
    default_max_age: int,
    seen_vax: set[str],
    issues: List[ParserIssue],
) -> Optional[VaccineRule]:
    """Parse a single row from the VIS-3.1 vaccine schedule table."""
    if len(row) != 5 or any(not c for c in row):
        issues.append(ParserIssue("ERROR", "VIS-3.1", "MISSING_CELL", f"Incomplete vaccine row {row}", line_no))
        return None
    item, due_raw, not_after_raw, prev_raw, gap_raw = row
    if item in seen_vax:
        issues.append(ParserIssue("ERROR", "VIS-3.1", "DUPLICATE_RULE_ID", f"Duplicate vaccine item {item!r}", line_no))
        return None
    seen_vax.add(item)
    due_d = _parse_int(due_raw, "VIS-3.1", f"{item}.due_from_age", issues, line_no)
    not_after_d: Optional[int] = (
        default_max_age
        if not_after_raw == "-"
        else _parse_int(not_after_raw, "VIS-3.1", f"{item}.not_after_age", issues, line_no)
    )
    prev_dose = None if prev_raw == "-" else prev_raw
    min_gap = None if gap_raw == "-" else _parse_int(gap_raw, "VIS-3.1", f"{item}.min_gap", issues, line_no)
    if due_d is not None and due_d < 0:
        issues.append(ParserIssue("ERROR", "VIS-3.1", "NEGATIVE_VALUE", f"{item} due_from_age < 0", line_no))
    if due_d is not None and not_after_d is not None and not_after_d < due_d:
        issues.append(
            ParserIssue(
                "ERROR",
                "VIS-3.1",
                "INVALID_AGE_RANGE",
                f"{item}: not_after ({not_after_d}) < due_from ({due_d})",
                line_no,
            )
        )
    if min_gap is not None and min_gap < 0:
        issues.append(ParserIssue("ERROR", "VIS-3.1", "NEGATIVE_VALUE", f"{item} min_gap < 0", line_no))
    if due_d is None or (not_after_d is None and not_after_raw != "-"):
        return None
    return VaccineRule(
        rule_id=f"VIS-3.1:{item}",
        item=item,
        due_from_age_days=due_d,
        not_after_age_days=not_after_d,
        not_after_age_raw=not_after_raw,
        previous_dose=prev_dose,
        min_gap_days=min_gap,
        source_section="VIS-3.1",
        clinical_source="IMM-2",
    )


def _parse_vaccine_rules(
    sections: Dict[str, VISSection],
    counting_conventions: Dict[str, int],
    issues: List[ParserIssue],
) -> List[VaccineRule]:
    """Parse VIS-3.1 vaccine schedule table and validate previous-dose links."""
    vaccine_rules: List[VaccineRule] = []
    if "VIS-3.1" not in sections:
        return vaccine_rules
    sec = sections["VIS-3.1"]
    if not sec.tables:
        issues.append(ParserIssue("ERROR", "VIS-3.1", "MISSING_TABLE", "Expected Vaccine schedule table in VIS-3.1"))
        return vaccine_rules
    tbl = sec.tables[0]
    expected_hdr = [
        "Item",
        "Due from age (days)",
        "Not after age (days)",
        "Previous dose needed",
        "Minimum gap after previous dose (days)",
    ]
    if tbl.headers != expected_hdr:
        issues.append(
            ParserIssue("ERROR", "VIS-3.1", "UNEXPECTED_HEADERS", f"Unexpected headers {tbl.headers}", tbl.start_line)
        )
    seen_vax: set[str] = set()
    default_max_age = counting_conventions.get("vaccine_list_age_to_days", 2554)
    for row_idx, row in enumerate(tbl.rows):
        parsed = _parse_vaccine_row(row, tbl.start_line + 2 + row_idx, default_max_age, seen_vax, issues)
        if parsed is not None:
            vaccine_rules.append(parsed)
    defined_vax = {v.item for v in vaccine_rules}
    for v in vaccine_rules:
        if v.previous_dose and v.previous_dose not in defined_vax:
            issues.append(
                ParserIssue(
                    "ERROR",
                    "VIS-3.1",
                    "DANGLING_PREVIOUS_DOSE",
                    f"{v.item} requires unknown previous dose {v.previous_dose!r}",
                    tbl.start_line,
                )
            )
    return vaccine_rules


def _parse_hbnc_schedules(sections: Dict[str, VISSection], issues: List[ParserIssue]) -> Dict[str, HBNCSchedule]:
    """Parse VIS-4.1 HBNC visit-days table."""
    hbnc_schedules: Dict[str, HBNCSchedule] = {}
    if "VIS-4.1" not in sections:
        return hbnc_schedules
    sec = sections["VIS-4.1"]
    if not sec.tables:
        issues.append(ParserIssue("ERROR", "VIS-4.1", "MISSING_TABLE", "Expected HBNC schedule table in VIS-4.1"))
        return hbnc_schedules
    tbl = sec.tables[0]
    if tbl.headers != ["Place of delivery", "Visit days"]:
        issues.append(
            ParserIssue("ERROR", "VIS-4.1", "UNEXPECTED_HEADERS", f"Unexpected headers {tbl.headers}", tbl.start_line)
        )
    for row_idx, row in enumerate(tbl.rows):
        line_no = tbl.start_line + 2 + row_idx
        if len(row) != 2 or not row[0] or not row[1]:
            issues.append(ParserIssue("ERROR", "VIS-4.1", "MISSING_CELL", f"Incomplete HBNC row {row}", line_no))
            continue
        pod = row[0].strip().lower()
        if pod not in {"institution", "home"}:
            issues.append(
                ParserIssue(
                    "ERROR", "VIS-4.1", "UNSUPPORTED_VALUE", f"Unsupported place_of_delivery {row[0]!r}", line_no
                )
            )
            continue
        if pod in hbnc_schedules:
            issues.append(
                ParserIssue("ERROR", "VIS-4.1", "DUPLICATE_RULE_ID", f"Duplicate HBNC place {pod!r}", line_no)
            )
            continue
        days: List[int] = []
        bad_day = False
        for tok in row[1].split(","):
            d_int = _parse_int(tok, "VIS-4.1", f"{pod}.visit_days", issues, line_no)
            if d_int is None or d_int <= 0:
                bad_day = True
                if d_int is not None and d_int <= 0:
                    issues.append(
                        ParserIssue("ERROR", "VIS-4.1", "INVALID_DAY", f"HBNC day must be >= 1: {d_int}", line_no)
                    )
            else:
                days.append(d_int)
        if not bad_day:
            if days != sorted(set(days)):
                issues.append(
                    ParserIssue("ERROR", "VIS-4.1", "UNSORTED_OR_DUP_DAYS", f"HBNC days invalid: {days}", line_no)
                )
            else:
                hbnc_schedules[pod] = HBNCSchedule(
                    rule_id=f"VIS-4.1:{pod}",
                    place_of_delivery=pod,
                    visit_days=days,
                    item_code_template="HBNC-D{day}",
                    max_items_per_baby=1,
                    source_section="VIS-4.1",
                    clinical_source="HBNC-1.1",
                )
    return hbnc_schedules


def _parse_high_risk_thresholds(sections: Dict[str, VISSection], issues: List[ParserIssue]) -> Dict[str, float]:
    """Parse VIS-5.1 high-risk thresholds table."""
    thresholds: Dict[str, float] = {}
    if "VIS-5.1" not in sections:
        return thresholds
    sec = sections["VIS-5.1"]
    if not sec.tables:
        issues.append(ParserIssue("ERROR", "VIS-5.1", "MISSING_TABLE", "Expected Threshold | Value table in VIS-5.1"))
        return thresholds
    tbl = sec.tables[0]
    if tbl.headers != ["Threshold", "Value"]:
        issues.append(
            ParserIssue("ERROR", "VIS-5.1", "UNEXPECTED_HEADERS", f"Unexpected headers {tbl.headers}", tbl.start_line)
        )
    for row_idx, row in enumerate(tbl.rows):
        line_no = tbl.start_line + 2 + row_idx
        if len(row) != 2 or not row[0] or not row[1]:
            issues.append(ParserIssue("ERROR", "VIS-5.1", "MISSING_CELL", f"Incomplete row {row}", line_no))
            continue
        k, raw_v = row
        if k in thresholds:
            issues.append(ParserIssue("ERROR", "VIS-5.1", "DUPLICATE_RULE_ID", f"Duplicate threshold {k!r}", line_no))
            continue
        if k not in EXPECTED_HIGH_RISK_THRESHOLDS:
            issues.append(
                ParserIssue("ERROR", "VIS-5.1", "UNSUPPORTED_THRESHOLD", f"Unsupported threshold {k!r}", line_no)
            )
            continue
        num_v = _parse_float_or_int(raw_v, "VIS-5.1", k, issues, line_no)
        if num_v is not None:
            if num_v <= 0:
                issues.append(ParserIssue("ERROR", "VIS-5.1", "NON_POSITIVE_THRESHOLD", f"{k} must be > 0", line_no))
            else:
                thresholds[k] = num_v
    for exp_t in EXPECTED_HIGH_RISK_THRESHOLDS:
        if exp_t not in thresholds:
            issues.append(
                ParserIssue("ERROR", "VIS-5.1", "MISSING_THRESHOLD", f"Missing threshold {exp_t!r}", tbl.start_line)
            )
    return thresholds


def _build_clinical_rule_specs(
    counting_conventions: Dict[str, int],
    high_risk_thresholds: Dict[str, float],
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]:
    """Build declarative VIS Td, HRP, vaccine exception, and high-risk specs."""
    td_rules = {
        "rule_id": "VIS-2.2",
        "source_section": "VIS-2.2",
        "clinical_source": "IMM-4.1",
        "booster_eligible_flag": "Y",
        "booster_item": "Td-BST",
        "non_booster_items": ["Td-1", "Td-2"],
        "td1_or_bst_due_anchor": "first_recorded_anc_visit_date",
        "suppress_if_no_anc_visit": True,
        "td2_due_offset_days": counting_conventions.get("td2_gap_days", 28),
        "td2_requires": "Td-1",
        "grace_days": counting_conventions.get("grace_days", 28),
        "only_while_pregnant": True,
    }
    hrp_rule = {
        "rule_id": "VIS-2.3",
        "source_section": "VIS-2.3",
        "clinical_sources": ["ESC-2.3", "ESC-2.5", "ANC-3.2", "ANC-4.1"],
        "is_block_rule": True,
        "item": "HRP-followup",
        "status": "due_today",
        "priority": 1,
        "conditions": {
            "pregnant": "Y",
            "hb_below_gdl": high_risk_thresholds.get("pregnancy_hb_below_gdl"),
            "bp_systolic_at_or_above": high_risk_thresholds.get("systolic_at_or_above"),
            "bp_diastolic_at_or_above": high_risk_thresholds.get("diastolic_at_or_above"),
        },
    }
    vaccine_exceptions = {
        "source_section": "VIS-3.1",
        "vaccine_list_age_to_days": counting_conventions.get("vaccine_list_age_to_days", 2554),
        "grace_days": counting_conventions.get("grace_days", 28),
        "overdue_rule": "min(due_date + grace_days, dob + not_after_age_days)",
        "exclude_if_due_date_after_not_after_age": True,
        "exclude_if_age_gt_not_after_age": True,
        "not_listed_vaccines": ["JE", "Vitamin A", "Td (10/16 years)", "HPV"],
        "hepb0_note": "HepB-0 not_after_age_days=0; never listed when register is filled up to yesterday",
        "dpt_booster_dependency": "Child without Penta-3 before age 1 (365d) never gets DPT-B1/DPT-B2 on list",
    }
    high_risk_criteria = [
        {
            "rule_id": "VIS-5.1:pregnant_severe_anaemia_or_htn",
            "source_section": "VIS-5.1",
            "clinical_sources": ["ANC-3.2", "ANC-4.1"],
            "condition": "pregnant == 'Y' and (last_hb_gdl < pregnancy_hb_below_gdl or last_anc_bp >= 140/90)",
        },
        {
            "rule_id": "VIS-5.1:newborn",
            "source_section": "VIS-5.1",
            "clinical_sources": ["HBNC-1.1"],
            "condition": "age_days <= newborn_age_max_days (42)",
        },
        {
            "rule_id": "VIS-5.1:child_sam_or_oedema",
            "source_section": "VIS-5.1",
            "clinical_sources": ["NUT-1.2"],
            "condition": (
                "age_days in [muac_age_from_days..muac_age_to_days] and "
                "(last_muac_cm < muac_below_cm or bilateral_pitting_oedema == 'Y')"
            ),
        },
        {
            "rule_id": "VIS-5.1:ncd_high_bp",
            "source_section": "VIS-5.1",
            "clinical_sources": ["NCD-2.1"],
            "condition": "ncd_condition in {'HTN', 'DM', 'HTN+DM'} and last_bp_reading >= 140/90",
        },
    ]
    return td_rules, hrp_rule, vaccine_exceptions, high_risk_criteria


def _build_followup_and_schema_specs(
    counting_conventions: Dict[str, int],
) -> Tuple[Dict[str, Any], Dict[str, Any], List[PriorityTier], Dict[str, Any]]:
    """Build declarative VIS MUAC, NCD, priority tier, and output schema specs."""
    muac_rule = {
        "rule_id": "VIS-5.2",
        "source_section": "VIS-5.2",
        "clinical_source": "NUT-1.1",
        "is_block_rule": True,
        "item": "MUAC-check",
        "followup_interval_days": counting_conventions.get("followup_interval_days", 30),
        "age_from_days": counting_conventions.get("muac_age_from_days", 184),
        "lookahead_age_from_days": (
            counting_conventions.get("muac_age_from_days", 184) - counting_conventions.get("upcoming_horizon_days", 6)
        ),
        "age_to_days": counting_conventions.get("muac_age_to_days", 1824),
        "never_measured_due_anchor": "dob + muac_age_from_days",
        "grace_days": counting_conventions.get("grace_days", 28),
    }
    ncd_rules = {
        "rule_id": "VIS-5.3",
        "source_section": "VIS-5.3",
        "clinical_source": "NCD-2.1",
        "condition_map": {
            "HTN": ["BP-followup"],
            "DM": ["Sugar-followup"],
            "HTN+DM": ["BP-followup", "Sugar-followup"],
        },
        "followup_interval_days": counting_conventions.get("followup_interval_days", 30),
        "grace_days": counting_conventions.get("grace_days", 28),
        "missing_check_date_status": "overdue",
    }
    priority_tiers = [
        PriorityTier(1, ["overdue", "due_today"], True, "High-risk member with overdue or due_today item", "VIS-6.1"),
        PriorityTier(2, ["overdue", "due_today"], False, "All other overdue or due_today items", "VIS-6.1"),
        PriorityTier(3, ["due_this_week"], None, "Upcoming items due within next 6 days, for everyone", "VIS-6.1"),
    ]
    output_schema = {
        "source_section": "VIS-6.2",
        "required_columns": ["member_id", "due_item", "priority"],
        "allowed_priorities": [1, 2, 3],
        "omit_members_with_nothing_due": True,
        "danger_signs_excluded_note": "ESC-1.1: refer immediately; never leave danger signs for the visit list",
    }
    return muac_rule, ncd_rules, priority_tiers, output_schema


def parse_vis_markdown(text: str, source_name: str = str(VIS_PROTOCOL_PATH), strict: bool = True) -> VISProtocolSpec:
    """Parse VIS protocol Markdown text into a validated VISProtocolSpec."""
    issues: List[ParserIssue] = []
    lines = text.splitlines()
    doc_title = _extract_doc_title(lines, issues)
    sections, sources = _split_vis_sections(lines, issues)
    ref_date, week_start, week_end = _parse_reference_and_week_dates(sections, issues)
    counting_conventions = _parse_counting_conventions(sections, issues)
    anc_rules = _parse_anc_rules(sections, issues)
    vaccine_rules = _parse_vaccine_rules(sections, counting_conventions, issues)
    hbnc_schedules = _parse_hbnc_schedules(sections, issues)
    high_risk_thresholds = _parse_high_risk_thresholds(sections, issues)
    td_rules, hrp_rule, vaccine_exceptions, high_risk_criteria = _build_clinical_rule_specs(
        counting_conventions,
        high_risk_thresholds,
    )
    muac_rule, ncd_rules, priority_tiers, output_schema = _build_followup_and_schema_specs(counting_conventions)

    spec = VISProtocolSpec(
        source_file=source_name,
        document_title=doc_title,
        reference_date=ref_date,
        due_this_week_start=week_start,
        due_this_week_end=week_end,
        counting_conventions=counting_conventions,
        anc_rules=anc_rules,
        td_rules=td_rules,
        hrp_rule=hrp_rule,
        vaccine_rules=vaccine_rules,
        vaccine_exceptions=vaccine_exceptions,
        hbnc_schedules=hbnc_schedules,
        high_risk_thresholds=high_risk_thresholds,
        high_risk_criteria=high_risk_criteria,
        muac_rule=muac_rule,
        ncd_rules=ncd_rules,
        priority_tiers=priority_tiers,
        output_schema=output_schema,
        sources=sources,
        sections=sections,
        issues=issues,
    )

    if strict and not spec.is_valid:
        errs = "; ".join(f"[{i.section_id}:{i.code}] {i.message}" for i in spec.issues if i.severity == "ERROR")
        raise VISParseError(f"VIS protocol validation failed: {errs}")

    return spec


def parse_vis_protocol(path: Path = VIS_PROTOCOL_PATH, strict: bool = True) -> VISProtocolSpec:
    """Read and parse the VIS protocol Markdown file from disk without modifying it."""
    if not path.is_file():
        raise VISParseError(f"VIS protocol file not found: {path}")
    text = path.read_text(encoding="utf-8")
    return parse_vis_markdown(text, source_name=str(path), strict=strict)


def format_parser_audit_markdown(spec: VISProtocolSpec) -> str:
    """Render a concise human-readable parser validation & audit report."""
    lines = [
        "# VIS Protocol Parser Audit Report",
        "",
        f"- **Source:** `{spec.source_file}`",
        f"- **Document Title:** {spec.document_title}",
        f"- **Reference Date (`VIS-1.1`):** `{spec.reference_date}`",
        f"- **Due This Week (`VIS-1.2`):** `{spec.due_this_week_start}` to `{spec.due_this_week_end}`",
        f"- **Validation Status:** `{'PASS' if spec.is_valid else 'FAIL'}` "
        f"({sum(1 for i in spec.issues if i.severity == 'ERROR')} errors, "
        f"{sum(1 for i in spec.issues if i.severity == 'WARNING')} warnings)",
        "",
        "## Extracted Counts",
        f"- Leaf sections parsed: {len(spec.sections)} (expected {len(REQUIRED_SECTIONS)})",
        f"- Counting parameters (`VIS-1.3`): {len(spec.counting_conventions)}",
        f"- ANC windows (`VIS-2.1`): {len(spec.anc_rules)}",
        f"- Vaccine rules (`VIS-3.1`): {len(spec.vaccine_rules)}",
        f"- HBNC schedules (`VIS-4.1`): {len(spec.hbnc_schedules)}",
        f"- High-risk thresholds (`VIS-5.1`): {len(spec.high_risk_thresholds)}",
        f"- Priority tiers (`VIS-6.1`): {len(spec.priority_tiers)}",
        f"- Sources cited (`## Sources`): {len(spec.sources)}",
        "",
    ]
    if spec.issues:
        lines.append("## Validation Issues")
        for issue in spec.issues:
            lines.append(f"- [{issue.severity}] `{issue.section_id}` ({issue.code}): {issue.message}")
    else:
        lines.append("## Validation Issues")
        lines.append("- None. All required sections, tables, fields, dates, and cross-references validated cleanly.")
    return "\n".join(lines) + "\n"


def save_structured_vis_outputs(spec: VISProtocolSpec, out_dir: Path) -> Tuple[Path, Path]:
    """Write structured JSON rules and readable Markdown audit report to out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "vis_rules_structured.json"
    report_path = out_dir / "phase3_vis_parser_audit.md"
    json_path.write_text(json.dumps(spec.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    report_path.write_text(format_parser_audit_markdown(spec), encoding="utf-8")
    return json_path, report_path
