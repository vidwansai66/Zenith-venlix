"""VIS rule engine: evaluates cleaned household register members against parsed VIS protocol rules.

Consumes:
- Cleaned/enriched member rows from Phase 2 (cleaner.py / mapping.py)
- Structured VISProtocolSpec from Phase 3 (vis_parser.py)
- Fixed reference date TODAY (2026-10-26)

Every generated VisitItem preserves its rule_id and source_section for full traceability.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

import pandas as pd

from config import TODAY
from data_engine.cleaner import ParsedBP
from data_engine.vis_parser import VISProtocolSpec


@dataclass(frozen=True)
class VisitItem:
    """Single due visit/service item with internal debugging and traceability metadata."""

    member_id: str
    due_item: str
    priority: int
    status: str  # "overdue" | "due_today" | "due_this_week"
    due_date: Optional[date]
    rule_id: str
    source_section: str
    is_high_risk: bool
    household_id: str
    village: str
    asha_id: str

    def to_debug_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["due_date"] = self.due_date.isoformat() if self.due_date is not None else ""
        return d


def _classify_grace_status(
    due_date: date,
    today: date,
    grace_days: int,
    horizon_days: int,
) -> Optional[str]:
    """Classify standard 28-day grace items (Td, MUAC, NCD) per VIS-1.2 & VIS-1.3."""
    if today > due_date + timedelta(days=grace_days):
        return "overdue"
    if due_date <= today <= due_date + timedelta(days=grace_days):
        return "due_today"
    if today < due_date <= today + timedelta(days=horizon_days):
        return "due_this_week"
    return None


def _bp_is_high(bp: Optional[ParsedBP], sys_thresh: float, dia_thresh: float) -> bool:
    if bp is None:
        return False
    return bp.systolic >= sys_thresh or bp.diastolic >= dia_thresh


def is_member_high_risk(row: pd.Series, age_days: int, spec: VISProtocolSpec) -> bool:
    """Evaluate VIS-5.1 high-risk criteria for priority-1 assignment across all due_today/overdue items."""
    t = spec.high_risk_thresholds
    c = spec.counting_conventions

    # 1. Pregnant woman with Hb < 7 g/dL or last ANC BP >= 140/90
    if row["pregnant_clean"] == "Y":
        hb = row["last_hb_gdl_clean"]
        if hb is not None and hb < t["pregnancy_hb_below_gdl"]:
            return True
        if _bp_is_high(
            row["last_anc_bp_parsed"],
            t["systolic_at_or_above"],
            t["diastolic_at_or_above"],
        ):
            return True

    # 2. Newborn 42 days old or younger
    if 0 <= age_days <= int(t["newborn_age_max_days"]):
        return True

    # 3. Child aged 184-1824 days with MUAC < 11.5 cm or bilateral pitting oedema == Y
    if c["muac_age_from_days"] <= age_days <= c["muac_age_to_days"]:
        muac = row["last_muac_cm_clean"]
        if muac is not None and muac < t["muac_below_cm"]:
            return True
        if row["bilateral_pitting_oedema_clean"] == "Y":
            return True

    # 4. NCD patient (HTN, DM, or HTN+DM) whose last recorded BP >= 140/90
    if row["ncd_condition_clean"] in {"HTN", "DM", "HTN+DM"}:
        if _bp_is_high(
            row["last_bp_reading_parsed"],
            t["systolic_at_or_above"],
            t["diastolic_at_or_above"],
        ):
            return True

    return False


def assign_priority(status: str, high_risk: bool) -> int:
    """Assign VIS-6.1 priority tier (1, 2, or 3)."""
    if status == "due_this_week":
        return 3
    if status in {"overdue", "due_today"}:
        return 1 if high_risk else 2
    raise ValueError(f"Unsupported visit status {status!r}")


def _eval_anc(row: pd.Series, today: date, spec: VISProtocolSpec, high_risk: bool) -> List[VisitItem]:
    """VIS-2.1: ANC check-up windows for pregnant women."""
    if row["pregnant_clean"] != "Y":
        return []
    lmp: Optional[date] = row["lmp_date_parsed"]
    if lmp is None:
        return []

    done_count = len(row["anc_visit_dates_clean"])
    if done_count >= len(spec.anc_rules):
        return []

    next_seq = done_count + 1
    rule = next((r for r in spec.anc_rules if r.sequence_number == next_seq), None)
    if rule is None:
        return []

    opens = lmp + timedelta(days=rule.opens_days_since_lmp)
    closes = lmp + timedelta(days=rule.closes_days_since_lmp)
    edd: date = row["edd_date_parsed"] if row["edd_date_parsed"] is not None else (lmp + timedelta(days=280))
    horizon = spec.counting_conventions["upcoming_horizon_days"]

    if today > closes or today > edd:
        status = "overdue"
    elif opens <= today <= closes:
        status = "due_today"
    elif today < opens <= today + timedelta(days=horizon):
        status = "due_this_week"
    else:
        return []

    return [
        VisitItem(
            member_id=row["member_id"],
            due_item=rule.item,
            priority=assign_priority(status, high_risk),
            status=status,
            due_date=opens,
            rule_id=rule.rule_id,
            source_section=rule.source_section,
            is_high_risk=high_risk,
            household_id=row["household_id"],
            village=row["village"],
            asha_id=row["asha_id"],
        )
    ]


def _eval_td(row: pd.Series, today: date, spec: VISProtocolSpec, high_risk: bool) -> List[VisitItem]:
    """VIS-2.2: Td in pregnancy (Td-BST vs Td-1/Td-2)."""
    if row["pregnant_clean"] != "Y":
        return []
    anc_dates: List[date] = row["anc_visit_dates_clean"]
    if not anc_dates:
        # VIS-2.2: If she has no ANC check-up yet, Td is not listed separately (ANC-1 is listed instead).
        return []

    first_anc = anc_dates[0]
    td_doses: Dict[str, Optional[date]] = row["td_doses_clean"]
    grace = spec.counting_conventions["grace_days"]
    horizon = spec.counting_conventions["upcoming_horizon_days"]
    td2_gap = spec.counting_conventions["td2_gap_days"]

    if row["td_booster_eligible_clean"] == "Y":
        if "Td-BST" in td_doses:
            return []
        due_dt = first_anc
        status = _classify_grace_status(due_dt, today, grace, horizon)
        if not status:
            return []
        return [
            VisitItem(
                member_id=row["member_id"],
                due_item="Td-BST",
                priority=assign_priority(status, high_risk),
                status=status,
                due_date=due_dt,
                rule_id="VIS-2.2:Td-BST",
                source_section="VIS-2.2",
                is_high_risk=high_risk,
                household_id=row["household_id"],
                village=row["village"],
                asha_id=row["asha_id"],
            )
        ]

    # Non-booster path: needs Td-1 and Td-2
    if "Td-1" not in td_doses:
        due_dt = first_anc
        status = _classify_grace_status(due_dt, today, grace, horizon)
        if not status:
            return []
        return [
            VisitItem(
                member_id=row["member_id"],
                due_item="Td-1",
                priority=assign_priority(status, high_risk),
                status=status,
                due_date=due_dt,
                rule_id="VIS-2.2:Td-1",
                source_section="VIS-2.2",
                is_high_risk=high_risk,
                household_id=row["household_id"],
                village=row["village"],
                asha_id=row["asha_id"],
            )
        ]

    if "Td-2" not in td_doses:
        td1_date = td_doses["Td-1"]
        if td1_date is None:
            return []
        due_dt = td1_date + timedelta(days=td2_gap)
        status = _classify_grace_status(due_dt, today, grace, horizon)
        if not status:
            return []
        return [
            VisitItem(
                member_id=row["member_id"],
                due_item="Td-2",
                priority=assign_priority(status, high_risk),
                status=status,
                due_date=due_dt,
                rule_id="VIS-2.2:Td-2",
                source_section="VIS-2.2",
                is_high_risk=high_risk,
                household_id=row["household_id"],
                village=row["village"],
                asha_id=row["asha_id"],
            )
        ]

    return []


def _eval_hrp(row: pd.Series, today: date, spec: VISProtocolSpec, high_risk: bool) -> List[VisitItem]:
    """VIS-2.3: High-risk pregnancy follow-up [block rule]."""
    if row["pregnant_clean"] != "Y":
        return []
    t = spec.high_risk_thresholds
    hb = row["last_hb_gdl_clean"]
    bp = row["last_anc_bp_parsed"]
    is_hrp = (hb is not None and hb < t["pregnancy_hb_below_gdl"]) or _bp_is_high(
        bp, t["systolic_at_or_above"], t["diastolic_at_or_above"]
    )
    if not is_hrp:
        return []
    return [
        VisitItem(
            member_id=row["member_id"],
            due_item="HRP-followup",
            priority=1,
            status="due_today",
            due_date=today,
            rule_id="VIS-2.3:HRP-followup",
            source_section="VIS-2.3",
            is_high_risk=True,
            household_id=row["household_id"],
            village=row["village"],
            asha_id=row["asha_id"],
        )
    ]


def _eval_vaccines(
    row: pd.Series,
    age_days: int,
    dob: date,
    today: date,
    spec: VISProtocolSpec,
    high_risk: bool,
) -> List[VisitItem]:
    """VIS-3.1: Childhood vaccine due rules."""
    c = spec.counting_conventions
    if age_days < 0 or age_days > c["vaccine_list_age_to_days"]:
        return []

    got: Dict[str, Optional[date]] = row["child_vaccines_clean"]
    grace = c["grace_days"]
    horizon = c["upcoming_horizon_days"]
    items: List[VisitItem] = []

    for rule in spec.vaccine_rules:
        if rule.item in got:
            continue
        if rule.previous_dose is not None and rule.previous_dose not in got:
            continue

        not_after_days = (
            rule.not_after_age_days if rule.not_after_age_days is not None else c["vaccine_list_age_to_days"]
        )
        if age_days > not_after_days:
            continue

        due_dt = dob + timedelta(days=rule.due_from_age_days)
        if rule.previous_dose is not None and rule.min_gap_days is not None:
            prev_dt = got[rule.previous_dose]
            if prev_dt is None:
                continue
            due_dt = max(due_dt, prev_dt + timedelta(days=rule.min_gap_days))

        not_after_dt = dob + timedelta(days=not_after_days)
        if due_dt > not_after_dt:
            continue

        # VIS-3.1: Overdue 28 days after due date (i.e. today > due_dt + 28) OR on the day child reaches not_after age.
        if today > due_dt + timedelta(days=grace) or today >= not_after_dt:
            status = "overdue"
        elif due_dt <= today:
            status = "due_today"
        elif today < due_dt <= today + timedelta(days=horizon):
            status = "due_this_week"
        else:
            continue

        items.append(
            VisitItem(
                member_id=row["member_id"],
                due_item=rule.item,
                priority=assign_priority(status, high_risk),
                status=status,
                due_date=due_dt,
                rule_id=rule.rule_id,
                source_section=rule.source_section,
                is_high_risk=high_risk,
                household_id=row["household_id"],
                village=row["village"],
                asha_id=row["asha_id"],
            )
        )

    return items


def _eval_hbnc(
    row: pd.Series,
    age_days: int,
    dob: date,
    today: date,
    spec: VISProtocolSpec,
    high_risk: bool,
) -> List[VisitItem]:
    """VIS-4.1: Newborn HBNC home visits (at most 1 item per baby <= 42 days)."""
    c = spec.counting_conventions
    if age_days < 0 or age_days > c["hbnc_age_to_days"]:
        return []

    pod = row["place_of_delivery_clean"]
    if pod not in spec.hbnc_schedules:
        return []

    visit_days = spec.hbnc_schedules[pod].visit_days
    done_days = set(row["hbnc_visits_done_clean"])
    horizon = c["upcoming_horizon_days"]

    # Day of birth counts as day 1 -> scheduled date = dob + (d - 1) days
    scheduled = [(d, dob + timedelta(days=d - 1)) for d in visit_days]

    on_or_before = [(d, dt) for d, dt in scheduled if dt <= today]
    if on_or_before:
        latest_day, latest_dt = on_or_before[-1]
        if latest_day not in done_days:
            status = "overdue" if latest_dt < today else "due_today"
            return [
                VisitItem(
                    member_id=row["member_id"],
                    due_item=f"HBNC-D{latest_day}",
                    priority=assign_priority(status, high_risk),
                    status=status,
                    due_date=latest_dt,
                    rule_id=f"VIS-4.1:{pod}:D{latest_day}",
                    source_section="VIS-4.1",
                    is_high_risk=high_risk,
                    household_id=row["household_id"],
                    village=row["village"],
                    asha_id=row["asha_id"],
                )
            ]

    # Otherwise check the next scheduled visit after today within upcoming horizon
    after_today = [(d, dt) for d, dt in scheduled if dt > today]
    if after_today:
        next_day, next_dt = after_today[0]
        if next_dt <= today + timedelta(days=horizon) and next_day not in done_days:
            return [
                VisitItem(
                    member_id=row["member_id"],
                    due_item=f"HBNC-D{next_day}",
                    priority=assign_priority("due_this_week", high_risk),
                    status="due_this_week",
                    due_date=next_dt,
                    rule_id=f"VIS-4.1:{pod}:D{next_day}",
                    source_section="VIS-4.1",
                    is_high_risk=high_risk,
                    household_id=row["household_id"],
                    village=row["village"],
                    asha_id=row["asha_id"],
                )
            ]

    return []


def _eval_muac(
    row: pd.Series,
    age_days: int,
    dob: date,
    today: date,
    spec: VISProtocolSpec,
    high_risk: bool,
) -> List[VisitItem]:
    """VIS-5.2: MUAC check for children 6-59 months (consideration window 178-1824 days)."""
    c = spec.counting_conventions
    lookahead_from = c["muac_age_from_days"] - c["upcoming_horizon_days"]  # 184 - 6 = 178
    if age_days < lookahead_from or age_days > c["muac_age_to_days"]:
        return []

    last_muac_dt: Optional[date] = row["last_muac_date_parsed"]
    if last_muac_dt is not None:
        due_dt = last_muac_dt + timedelta(days=c["followup_interval_days"])
    else:
        due_dt = dob + timedelta(days=c["muac_age_from_days"])

    status = _classify_grace_status(due_dt, today, c["grace_days"], c["upcoming_horizon_days"])
    if not status:
        return []

    return [
        VisitItem(
            member_id=row["member_id"],
            due_item="MUAC-check",
            priority=assign_priority(status, high_risk),
            status=status,
            due_date=due_dt,
            rule_id="VIS-5.2:MUAC-check",
            source_section="VIS-5.2",
            is_high_risk=high_risk,
            household_id=row["household_id"],
            village=row["village"],
            asha_id=row["asha_id"],
        )
    ]


def _eval_ncd(row: pd.Series, today: date, spec: VISProtocolSpec, high_risk: bool) -> List[VisitItem]:
    """VIS-5.3: NCD BP-followup and Sugar-followup."""
    cond = row["ncd_condition_clean"]
    if cond not in {"HTN", "DM", "HTN+DM"}:
        return []

    c = spec.counting_conventions
    items: List[VisitItem] = []

    checks = []
    if "HTN" in cond:
        checks.append(("BP-followup", row["last_bp_check_date_parsed"], "VIS-5.3:BP-followup"))
    if "DM" in cond:
        checks.append(
            (
                "Sugar-followup",
                row["last_sugar_check_date_parsed"],
                "VIS-5.3:Sugar-followup",
            )
        )

    for due_item, last_dt, rule_id in checks:
        if last_dt is None:
            # VIS-5.3: If no check date is recorded, the follow-up is overdue.
            status = "overdue"
            due_dt = None
        else:
            due_dt = last_dt + timedelta(days=c["followup_interval_days"])
            status = _classify_grace_status(due_dt, today, c["grace_days"], c["upcoming_horizon_days"])
            if not status:
                continue

        items.append(
            VisitItem(
                member_id=row["member_id"],
                due_item=due_item,
                priority=assign_priority(status, high_risk),
                status=status,
                due_date=due_dt,
                rule_id=rule_id,
                source_section="VIS-5.3",
                is_high_risk=high_risk,
                household_id=row["household_id"],
                village=row["village"],
                asha_id=row["asha_id"],
            )
        )

    return items


def evaluate_member(row: pd.Series, spec: VISProtocolSpec, today: date = TODAY) -> List[VisitItem]:
    """Evaluate all applicable VIS rules for one cleaned member row."""
    dob: Optional[date] = row["dob_date"]
    if dob is None:
        return []

    age_days = (today - dob).days
    high_risk = is_member_high_risk(row, age_days, spec)

    items: List[VisitItem] = []
    items.extend(_eval_anc(row, today, spec, high_risk))
    items.extend(_eval_td(row, today, spec, high_risk))
    items.extend(_eval_hrp(row, today, spec, high_risk))
    items.extend(_eval_vaccines(row, age_days, dob, today, spec, high_risk))
    items.extend(_eval_hbnc(row, age_days, dob, today, spec, high_risk))
    items.extend(_eval_muac(row, age_days, dob, today, spec, high_risk))
    items.extend(_eval_ncd(row, today, spec, high_risk))
    return items


def evaluate_register(
    cleaned_df: pd.DataFrame,
    spec: VISProtocolSpec,
    today: date = TODAY,
) -> List[VisitItem]:
    """Run all VIS rules across every member in the cleaned register, preserving uniqueness."""
    all_items: List[VisitItem] = []
    seen_keys: set[tuple[str, str]] = set()

    for _, row in cleaned_df.iterrows():
        for item in evaluate_member(row, spec, today=today):
            key = (item.member_id, item.due_item)
            if key in seen_keys:
                raise ValueError(f"Duplicate visit item generated for {key} (rule {item.rule_id})")
            seen_keys.add(key)
            all_items.append(item)

    all_items.sort(key=lambda x: (x.priority, x.member_id, x.due_item))
    return all_items
