"""Read-only backend query service over the validated Phase 1-4 visit-list pipeline."""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional

import pandas as pd

from config import DATA_DIR, TODAY, TODAY_ISO, VIS_PROTOCOL_PATH
from data_engine.prioritization_explain import (
    build_visit_explanation,
    extract_member_data_quality_flags,
)
from data_engine.visit_list import VisitPipelineResult, run_visit_pipeline

VALID_PRIORITIES = {1, 2, 3}
VALID_STATUSES = {"overdue", "due_today", "due_this_week"}


class ResourceNotFoundError(LookupError):
    """Raised when an ASHA, household, or member ID does not exist in the register."""


class InvalidFilterError(ValueError):
    """Raised when query filter parameters violate contract constraints."""


class AuthenticationError(PermissionError):
    """Raised when ASHA credentials do not match the loaded ASHA register."""


def _iso_or_none(val: Optional[date]) -> Optional[str]:
    return val.isoformat() if val is not None else None


class VisitDataService:
    """Thread-safe read-only query interface for ASHA daily visits, households, and members."""

    def __init__(self, pipeline_result: Optional[VisitPipelineResult] = None) -> None:
        self._res = pipeline_result or run_visit_pipeline(DATA_DIR, VIS_PROTOCOL_PATH, TODAY)
        self._reg: pd.DataFrame = self._res.enriched_register
        self._dbg: pd.DataFrame = self._res.debug_df

        # Build fast lookup maps from validated data
        self._ashas: Dict[str, Dict[str, Any]] = {}
        for aid, grp in self._reg.groupby("asha_id"):
            asha_name = str(grp["asha_name"].iloc[0])
            villages = sorted({str(v) for v in grp["village"]})
            self._ashas[str(aid)] = {
                "asha_id": str(aid),
                "asha_name": asha_name,
                "villages": villages,
                "households_count": int(grp["household_id"].nunique()),
                "members_count": int(len(grp)),
            }

        self._households: Dict[str, Dict[str, Any]] = {}
        for hid, grp in self._reg.groupby("household_id"):
            first = grp.iloc[0]
            self._households[str(hid)] = {
                "household_id": str(hid),
                "house_no": str(first["house_no"]),
                "village": str(first["village"]),
                "asha_id": str(first["asha_id"]),
                "asha_name": str(first["asha_name"]),
                "head_member_id": str(first["head_member_id"]),
                "head_name": str(first["head_name"]),
                "members_count": int(len(grp)),
            }

        self._member_rows: Dict[str, pd.Series] = {str(row["member_id"]): row for _, row in self._reg.iterrows()}

        self._audit_by_member: Dict[str, List[Dict[str, Any]]] = {}
        cleaning_audit = getattr(self._res, "cleaning_audit", None)
        if cleaning_audit is not None:
            for ev in getattr(cleaning_audit, "events", []):
                self._audit_by_member.setdefault(ev.member_id, []).append(
                    {
                        "member_id": ev.member_id,
                        "column": ev.column,
                        "category": ev.category,
                        "action": ev.action,
                        "raw_value": ev.raw_value,
                        "cleaned_value": ev.cleaned_value,
                        "details": ev.details,
                    }
                )

        self._member_quality_flags: Dict[str, List[Dict[str, Any]]] = {
            mid: extract_member_data_quality_flags(
                row,
                self._audit_by_member.get(mid, []),
                TODAY_ISO,
            )
            for mid, row in self._member_rows.items()
        }

        self._items_by_member: Dict[str, List[Dict[str, Any]]] = {}
        for item in self._res.visit_items:
            row = self._member_rows[item.member_id]
            rec = {
                "member_id": item.member_id,
                "member_name": str(row["name"]),
                "household_id": item.household_id,
                "house_no": str(row["house_no"]),
                "village": item.village,
                "asha_id": item.asha_id,
                "due_item": item.due_item,
                "priority": int(item.priority),
                "status": item.status,
                "due_date": _iso_or_none(item.due_date),
                "is_high_risk": bool(item.is_high_risk),
                "source_section": item.source_section,
                "rule_id": item.rule_id,
                "explanation": build_visit_explanation(item, row, TODAY_ISO),
            }
            self._items_by_member.setdefault(item.member_id, []).append(rec)

    def health(self) -> Dict[str, Any]:
        """Return operational metadata for the data/visit-list service without internal paths."""
        return {
            "status": "ok",
            "service": "swasthya-saathi-data-engine",
            "reference_date": TODAY_ISO,
            "offline": True,
            "synthetic_data_only": True,
            "counts": {
                "ashas": len(self._ashas),
                "households": len(self._households),
                "members": len(self._member_rows),
                "visit_list_items": len(self._res.visit_items),
            },
        }

    def list_ashas(self) -> List[Dict[str, Any]]:
        """List all ASHAs with their assigned villages and counts."""
        return [self._ashas[k] for k in sorted(self._ashas)]

    def authenticate_asha(self, asha_id: str, asha_name: str) -> Dict[str, Any]:
        """Authenticate an ASHA worker strictly against the loaded ashas.csv records."""
        aid_norm = (asha_id or "").strip().casefold()
        name_norm = " ".join((asha_name or "").strip().split()).casefold()
        if not aid_norm or not name_norm:
            raise AuthenticationError("ASHA ID and ASHA Name are required.")

        matched = next(
            (info for aid, info in self._ashas.items() if aid.casefold() == aid_norm),
            None,
        )
        if matched is None:
            raise AuthenticationError("Invalid ASHA ID or ASHA Name.")

        expected_name = " ".join(str(matched["asha_name"]).split()).casefold()
        if expected_name != name_norm:
            raise AuthenticationError("Invalid ASHA ID or ASHA Name.")

        return {
            "reference_date": TODAY_ISO,
            "user": {
                "id": matched["asha_id"],
                "identifier": matched["asha_id"],
                "display_name": matched["asha_name"],
                "role": "ASHA_WORKER",
                "asha_id": matched["asha_id"],
                "assigned_villages": list(matched["villages"]),
                "households_count": matched["households_count"],
                "members_count": matched["members_count"],
            },
        }

    def get_visit_list_for_asha(
        self,
        asha_id: str,
        priority: Optional[int] = None,
        status: Optional[str] = None,
        village: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Return prioritized daily visit list for an ASHA, optionally filtered."""
        aid = (asha_id or "").strip()
        if aid not in self._ashas:
            raise ResourceNotFoundError(f"Unknown asha_id: {asha_id!r}")
        if priority is not None and priority not in VALID_PRIORITIES:
            raise InvalidFilterError(f"priority must be one of {sorted(VALID_PRIORITIES)}, got {priority!r}")
        if status is not None and status not in VALID_STATUSES:
            raise InvalidFilterError(f"status must be one of {sorted(VALID_STATUSES)}, got {status!r}")

        asha_info = self._ashas[aid]
        if village is not None:
            v_clean = village.strip()
            if v_clean and v_clean not in asha_info["villages"]:
                raise InvalidFilterError(f"Village {v_clean!r} is not assigned to ASHA {aid}")
        else:
            v_clean = None

        matched_items: List[Dict[str, Any]] = []
        for items in self._items_by_member.values():
            for rec in items:
                if rec["asha_id"] != aid:
                    continue
                if priority is not None and rec["priority"] != priority:
                    continue
                if status is not None and rec["status"] != status:
                    continue
                if v_clean and rec["village"] != v_clean:
                    continue
                matched_items.append(rec)

        matched_items.sort(
            key=lambda r: (
                r["priority"],
                r["village"],
                r["house_no"],
                r["member_id"],
                r["due_item"],
            )
        )

        by_priority = {str(p): sum(1 for r in matched_items if r["priority"] == p) for p in (1, 2, 3)}
        by_status = {
            s: sum(1 for r in matched_items if r["status"] == s) for s in ("overdue", "due_today", "due_this_week")
        }

        return {
            "reference_date": TODAY_ISO,
            "asha": asha_info,
            "filters": {"priority": priority, "status": status, "village": v_clean},
            "total_items": len(matched_items),
            "unique_members_due": len({r["member_id"] for r in matched_items}),
            "summary_by_priority": by_priority,
            "summary_by_status": by_status,
            "items": matched_items,
        }

    def list_households(
        self,
        asha_id: Optional[str] = None,
        village: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """List households optionally filtered by ASHA or village."""
        aid = asha_id.strip() if asha_id is not None else None
        if aid is not None:
            if aid not in self._ashas:
                raise ResourceNotFoundError(f"Unknown asha_id: {asha_id!r}")
        v_clean = village.strip() if village is not None else None

        rows = []
        for hid in sorted(self._households):
            hh = self._households[hid]
            if aid is not None and hh["asha_id"] != aid:
                continue
            if v_clean and hh["village"] != v_clean:
                continue
            hh_items = [
                rec
                for mid in self._reg[self._reg["household_id"] == hid]["member_id"]
                for rec in self._items_by_member.get(str(mid), [])
            ]
            rows.append(
                {
                    **hh,
                    "due_items_count": len(hh_items),
                    "highest_priority": min((r["priority"] for r in hh_items), default=None),
                }
            )
        return rows

    def get_household(self, household_id: str) -> Dict[str, Any]:
        """Return household profile, its member summaries, and applicable due items."""
        hid = (household_id or "").strip()
        if hid not in self._households:
            raise ResourceNotFoundError(f"Unknown household_id: {household_id!r}")

        hh_info = self._households[hid]
        hh_members_df = self._reg[self._reg["household_id"] == hid]

        members: List[Dict[str, Any]] = []
        due_items: List[Dict[str, Any]] = []
        for _, row in hh_members_df.iterrows():
            mid = str(row["member_id"])
            m_items = self._items_by_member.get(mid, [])
            due_items.extend(m_items)
            members.append(
                {
                    "member_id": mid,
                    "name": str(row["name"]),
                    "relation": str(row["relation"]),
                    "sex": str(row["sex"]),
                    "dob": _iso_or_none(row["dob_date"]),
                    "pregnant": row["pregnant_clean"] or None,
                    "ncd_condition": row["ncd_condition_clean"] or None,
                    "due_items_count": len(m_items),
                    "highest_priority": min((r["priority"] for r in m_items), default=None),
                }
            )

        due_items.sort(key=lambda r: (r["priority"], r["member_id"], r["due_item"]))
        return {
            "reference_date": TODAY_ISO,
            "household": hh_info,
            "members": members,
            "due_items": due_items,
        }

    def get_member(self, member_id: str) -> Dict[str, Any]:
        """Return cleaned member context (preserving missing values as null) and due items."""
        mid = (member_id or "").strip()
        if mid not in self._member_rows:
            raise ResourceNotFoundError(f"Unknown member_id: {member_id!r}")

        row = self._member_rows[mid]
        dob = row["dob_date"]
        age_days = (TODAY - dob).days if dob is not None else None
        due_items = sorted(
            self._items_by_member.get(mid, []),
            key=lambda r: (r["priority"], r["due_item"]),
        )

        anc_bp = row["last_anc_bp_parsed"]
        ncd_bp = row["last_bp_reading_parsed"]

        return {
            "reference_date": TODAY_ISO,
            "member": {
                "member_id": mid,
                "name": str(row["name"]),
                "relation": str(row["relation"]),
                "sex": str(row["sex"]),
                "dob": _iso_or_none(dob),
                "age_days": age_days,
                "household_id": str(row["household_id"]),
                "house_no": str(row["house_no"]),
                "village": str(row["village"]),
                "asha_id": str(row["asha_id"]),
                "asha_name": str(row["asha_name"]),
                "pregnant": row["pregnant_clean"] or None,
                "lmp_date": _iso_or_none(row["lmp_date_parsed"]),
                "edd": _iso_or_none(row["edd_date_parsed"]),
                "anc_visits_count": len(row["anc_visit_dates_clean"]),
                "last_anc_bp": anc_bp.normalized_str if anc_bp is not None else None,
                "last_hb_gdl": row["last_hb_gdl_clean"],
                "td_booster_eligible": row["td_booster_eligible_clean"] or None,
                "td_doses": {k: _iso_or_none(v) for k, v in row["td_doses_clean"].items()},
                "place_of_delivery": row["place_of_delivery_clean"] or None,
                "birth_weight_kg": row["birth_weight_kg_clean"],
                "hbnc_visits_done": list(row["hbnc_visits_done_clean"]),
                "child_vaccines": {k: _iso_or_none(v) for k, v in row["child_vaccines_clean"].items()},
                "last_muac_cm": row["last_muac_cm_clean"],
                "last_muac_date": _iso_or_none(row["last_muac_date_parsed"]),
                "bilateral_pitting_oedema": row["bilateral_pitting_oedema_clean"] or None,
                "ncd_condition": row["ncd_condition_clean"] or None,
                "last_bp_check_date": _iso_or_none(row["last_bp_check_date_parsed"]),
                "last_bp_reading": ncd_bp.normalized_str if ncd_bp is not None else None,
                "last_sugar_check_date": _iso_or_none(row["last_sugar_check_date_parsed"]),
                "last_rbs_mg_dl": row["last_rbs_mg_dl_clean"],
                "data_quality_flags": list(self._member_quality_flags.get(mid, [])),
            },
            "due_items_count": len(due_items),
            "due_items": due_items,
        }
