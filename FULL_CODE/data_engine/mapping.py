"""Household-to-member, household-to-ASHA, and ASHA-to-village mapping validation."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Dict, List, Set

import pandas as pd


@dataclass(frozen=True)
class MappingIssue:
    """Single referential or consistency mismatch across register, households, and ashas."""

    category: str
    entity_id: str
    details: str


@dataclass
class MappingValidationResult:
    """Summary and detailed issues from validating household/ASHA/village relationships."""

    total_members: int
    total_households: int
    total_ashas: int
    issues: List[MappingIssue] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return len(self.issues) == 0

    def to_dict(self) -> Dict[str, object]:
        counts: Dict[str, int] = {}
        for issue in self.issues:
            counts[issue.category] = counts.get(issue.category, 0) + 1
        return {
            "is_valid": self.is_valid,
            "total_members": self.total_members,
            "total_households": self.total_households,
            "total_ashas": self.total_ashas,
            "issue_count": len(self.issues),
            "issues_by_category": counts,
            "issues": [asdict(i) for i in self.issues],
        }


def validate_mappings(
    register_df: pd.DataFrame,
    households_df: pd.DataFrame,
    ashas_df: pd.DataFrame,
) -> MappingValidationResult:
    """Validate member <-> household <-> ASHA <-> village integrity without mutating source data."""
    result = MappingValidationResult(
        total_members=len(register_df),
        total_households=len(households_df),
        total_ashas=len(ashas_df),
    )

    # 1. Build ASHA -> villages map
    asha_villages: Dict[str, Set[str]] = {}
    for _, row in ashas_df.iterrows():
        aid = str(row["asha_id"]).strip()
        vlist = (
            row["village_list"]
            if "village_list" in row
            else [v.strip() for v in str(row["villages"]).split(";") if v.strip()]
        )
        if aid in asha_villages:
            result.issues.append(MappingIssue("duplicate_asha_id", aid, "Duplicate asha_id in ashas.csv"))
        asha_villages[aid] = set(vlist)

    # 2. Index households and validate household -> ASHA & village
    hh_lookup: Dict[str, Dict[str, str]] = {}
    for _, row in households_df.iterrows():
        hid = str(row["household_id"]).strip()
        aid = str(row["asha_id"]).strip()
        village = str(row["village"]).strip()
        if hid in hh_lookup:
            result.issues.append(
                MappingIssue(
                    "duplicate_household_id",
                    hid,
                    "Duplicate household_id in households.csv",
                )
            )
        hh_lookup[hid] = {
            "village": village,
            "asha_id": aid,
            "head_member_id": str(row["head_member_id"]).strip(),
            "head_name": str(row["head_name"]).strip(),
            "members_count": str(row["members_count"]).strip(),
        }
        if aid not in asha_villages:
            result.issues.append(
                MappingIssue(
                    "unknown_asha_in_household",
                    hid,
                    f"asha_id {aid!r} not in ashas.csv",
                )
            )
        elif village not in asha_villages[aid]:
            result.issues.append(
                MappingIssue(
                    "household_village_not_covered_by_asha",
                    hid,
                    f"Village {village!r} not covered by {aid} ({sorted(asha_villages[aid])})",
                )
            )

    # 3. Validate member -> household, village, asha_id, and head_member_id
    reg_by_id: Dict[str, Dict[str, str]] = {}
    members_per_hh: Dict[str, int] = {}
    for _, row in register_df.iterrows():
        mid = str(row["member_id"]).strip()
        hid = str(row["household_id"]).strip()
        village = str(row["village"]).strip()
        aid = str(row["asha_id"]).strip()
        reg_by_id[mid] = {"household_id": hid, "name": str(row["name"]).strip()}
        members_per_hh[hid] = members_per_hh.get(hid, 0) + 1

        if hid not in hh_lookup:
            result.issues.append(
                MappingIssue(
                    "unknown_household_in_member",
                    mid,
                    f"household_id {hid!r} missing from households.csv",
                )
            )
            continue
        hh = hh_lookup[hid]
        if village != hh["village"]:
            result.issues.append(
                MappingIssue(
                    "member_household_village_mismatch",
                    mid,
                    f"member village {village!r} != household {hh['village']!r}",
                )
            )
        if aid != hh["asha_id"]:
            result.issues.append(
                MappingIssue(
                    "member_household_asha_mismatch",
                    mid,
                    f"member asha_id {aid!r} != household {hh['asha_id']!r}",
                )
            )
        if aid not in asha_villages:
            result.issues.append(MappingIssue("unknown_asha_in_member", mid, f"asha_id {aid!r} not in ashas.csv"))
        elif village not in asha_villages[aid]:
            result.issues.append(
                MappingIssue(
                    "member_village_not_covered_by_asha",
                    mid,
                    f"Village {village!r} not covered by {aid}",
                )
            )

    # 4. Validate household members_count and head_member_id
    for hid, hh in hh_lookup.items():
        actual_cnt = members_per_hh.get(hid, 0)
        try:
            declared_cnt = int(hh["members_count"])
        except ValueError:
            declared_cnt = -1
        if actual_cnt != declared_cnt:
            result.issues.append(
                MappingIssue(
                    "household_members_count_mismatch",
                    hid,
                    f"Declared members_count={hh['members_count']!r}, actual={actual_cnt}",
                )
            )
        head_id = hh["head_member_id"]
        if head_id not in reg_by_id:
            result.issues.append(
                MappingIssue(
                    "missing_household_head_member",
                    hid,
                    f"head_member_id {head_id!r} not in register",
                )
            )
        else:
            head_rec = reg_by_id[head_id]
            if head_rec["household_id"] != hid:
                result.issues.append(
                    MappingIssue(
                        "household_head_wrong_household",
                        hid,
                        f"head_member_id {head_id} belongs to {head_rec['household_id']}",
                    )
                )
            if head_rec["name"] != hh["head_name"]:
                result.issues.append(
                    MappingIssue(
                        "household_head_name_mismatch",
                        hid,
                        f"head_name {hh['head_name']!r} != member name {head_rec['name']!r}",
                    )
                )

    return result


def enrich_with_mappings(
    cleaned_register_df: pd.DataFrame,
    households_df: pd.DataFrame,
    ashas_df: pd.DataFrame,
) -> pd.DataFrame:
    """Attach canonical household (house_no, head_name) and ASHA (asha_name) attributes to members."""
    hh_cols = households_df[["household_id", "house_no", "head_member_id", "head_name", "members_count"]].rename(
        columns={"members_count": "household_members_count"}
    )
    asha_cols = ashas_df[["asha_id", "asha_name"]]
    out = cleaned_register_df.merge(hh_cols, on="household_id", how="left")
    out = out.merge(asha_cols, on="asha_id", how="left")
    return out
