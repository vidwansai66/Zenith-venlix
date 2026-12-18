"""FastAPI router for Vidwan's Backend & Data Engineering endpoints (/v1/data/*).

Isolated cleanly under /v1/data so it never collides with Akhil's AI module endpoints
(/v1/ask, /v1/sections/{id}, /v1/health) and can be mounted into a combined app later.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Header, HTTPException, Query
from fastapi import Path as ApiPath
from pydantic import BaseModel, Field

from api.sync_store import ServerSyncStore, SyncAuthError
from data_engine.service import (
    AuthenticationError,
    InvalidFilterError,
    ResourceNotFoundError,
    VisitDataService,
)

router = APIRouter(prefix="/v1/data", tags=["Visit List & Household Data"])


class ErrorDetail(BaseModel):
    detail: str


class ServiceCounts(BaseModel):
    ashas: int
    households: int
    members: int
    visit_list_items: int


class DataHealthOut(BaseModel):
    status: str
    service: str
    reference_date: str
    offline: bool
    synthetic_data_only: bool
    counts: ServiceCounts


class AshaOut(BaseModel):
    asha_id: str
    asha_name: str
    villages: List[str]
    households_count: int
    members_count: int


class AshaListOut(BaseModel):
    reference_date: str
    total: int
    ashas: List[AshaOut]


class VisitItemOut(BaseModel):
    member_id: str
    member_name: str
    household_id: str
    house_no: str
    village: str
    asha_id: str
    due_item: str
    priority: int
    status: str
    due_date: Optional[str] = None
    is_high_risk: bool
    source_section: str
    rule_id: str
    explanation: Optional[Dict[str, Any]] = None


class VisitListOut(BaseModel):
    reference_date: str
    asha: AshaOut
    filters: Dict[str, Optional[object]]
    total_items: int
    unique_members_due: int
    summary_by_priority: Dict[str, int]
    summary_by_status: Dict[str, int]
    items: List[VisitItemOut]


class HouseholdSummaryOut(BaseModel):
    household_id: str
    house_no: str
    village: str
    asha_id: str
    asha_name: str
    head_member_id: str
    head_name: str
    members_count: int
    due_items_count: Optional[int] = None
    highest_priority: Optional[int] = None


class HouseholdListOut(BaseModel):
    reference_date: str
    total: int
    households: List[HouseholdSummaryOut]


class HouseholdMemberSummaryOut(BaseModel):
    member_id: str
    name: str
    relation: str
    sex: str
    dob: Optional[str] = None
    pregnant: Optional[str] = None
    ncd_condition: Optional[str] = None
    due_items_count: int
    highest_priority: Optional[int] = None


class HouseholdDetailOut(BaseModel):
    reference_date: str
    household: HouseholdSummaryOut
    members: List[HouseholdMemberSummaryOut]
    due_items: List[VisitItemOut]


class MemberProfileOut(BaseModel):
    member_id: str
    name: str
    relation: str
    sex: str
    dob: Optional[str] = None
    age_days: Optional[int] = None
    household_id: str
    house_no: str
    village: str
    asha_id: str
    asha_name: str
    pregnant: Optional[str] = None
    lmp_date: Optional[str] = None
    edd: Optional[str] = None
    anc_visits_count: int
    last_anc_bp: Optional[str] = None
    last_hb_gdl: Optional[float] = None
    td_booster_eligible: Optional[str] = None
    td_doses: Dict[str, Optional[str]]
    place_of_delivery: Optional[str] = None
    birth_weight_kg: Optional[float] = None
    hbnc_visits_done: List[int]
    child_vaccines: Dict[str, Optional[str]]
    last_muac_cm: Optional[float] = None
    last_muac_date: Optional[str] = None
    bilateral_pitting_oedema: Optional[str] = None
    ncd_condition: Optional[str] = None
    last_bp_check_date: Optional[str] = None
    last_bp_reading: Optional[str] = None
    last_sugar_check_date: Optional[str] = None
    last_rbs_mg_dl: Optional[float] = None
    data_quality_flags: Optional[List[Dict[str, Any]]] = None


class MemberDetailOut(BaseModel):
    reference_date: str
    member: MemberProfileOut
    due_items_count: int
    due_items: List[VisitItemOut]


class AshaLoginRequest(BaseModel):
    asha_id: str = Field(
        ...,
        min_length=2,
        max_length=32,
        description="ASHA ID from ashas.csv, e.g. ASHA-096P",
    )
    asha_name: str = Field(
        ...,
        min_length=2,
        max_length=100,
        description="ASHA Name from ashas.csv, e.g. Sunaina Devi",
    )


class AuthenticatedUserOut(BaseModel):
    id: str
    identifier: str
    display_name: str
    role: str
    asha_id: str
    assigned_villages: List[str]
    households_count: int
    members_count: int


class AshaLoginOut(BaseModel):
    reference_date: str
    user: AuthenticatedUserOut


@lru_cache(maxsize=1)
def get_service() -> VisitDataService:
    """Singleton lazy-loaded data service for FastAPI routes."""
    return VisitDataService()


@router.post(
    "/auth/login",
    response_model=AshaLoginOut,
    responses={401: {"model": ErrorDetail}},
)
def login_asha(payload: AshaLoginRequest) -> AshaLoginOut:
    svc = get_service()
    try:
        res = svc.authenticate_asha(asha_id=payload.asha_id, asha_name=payload.asha_name)
    except AuthenticationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    return AshaLoginOut(**res)


@router.get("/health", response_model=DataHealthOut)
def data_health() -> DataHealthOut:
    return DataHealthOut(**get_service().health())


@router.get("/ashas", response_model=AshaListOut)
def list_ashas() -> AshaListOut:
    svc = get_service()
    ashas = svc.list_ashas()
    return AshaListOut(reference_date=svc.health()["reference_date"], total=len(ashas), ashas=ashas)


@router.get(
    "/visit-list",
    response_model=VisitListOut,
    responses={400: {"model": ErrorDetail}, 404: {"model": ErrorDetail}},
)
def get_visit_list(
    asha_id: str = Query(..., min_length=2, max_length=32, description="ASHA worker ID, e.g. ASHA-096P"),
    priority: Optional[int] = Query(None, description="Optional priority filter: 1, 2, or 3"),
    status: Optional[str] = Query(None, description="Optional status filter: overdue, due_today, or due_this_week"),
    village: Optional[str] = Query(None, min_length=1, max_length=64, description="Optional village filter"),
) -> VisitListOut:
    svc = get_service()
    try:
        res = svc.get_visit_list_for_asha(asha_id=asha_id, priority=priority, status=status, village=village)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidFilterError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return VisitListOut(**res)


@router.get(
    "/households",
    response_model=HouseholdListOut,
    responses={404: {"model": ErrorDetail}},
)
def list_households(
    asha_id: Optional[str] = Query(None, min_length=2, max_length=32),
    village: Optional[str] = Query(None, min_length=1, max_length=64),
) -> HouseholdListOut:
    svc = get_service()
    try:
        rows = svc.list_households(asha_id=asha_id, village=village)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return HouseholdListOut(reference_date=svc.health()["reference_date"], total=len(rows), households=rows)


@router.get(
    "/households/{household_id}",
    response_model=HouseholdDetailOut,
    responses={404: {"model": ErrorDetail}},
)
def get_household(
    household_id: str = ApiPath(..., min_length=2, max_length=32),
) -> HouseholdDetailOut:
    svc = get_service()
    try:
        res = svc.get_household(household_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return HouseholdDetailOut(**res)


@router.get(
    "/members/{member_id}",
    response_model=MemberDetailOut,
    responses={404: {"model": ErrorDetail}},
)
def get_member(
    member_id: str = ApiPath(..., min_length=2, max_length=32),
) -> MemberDetailOut:
    svc = get_service()
    try:
        res = svc.get_member(member_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return MemberDetailOut(**res)


# ---- Stretch Goal Part 2: Idempotent Sync Queue API (/v1/data/sync/*) ----


class SyncTokenOut(BaseModel):
    access_token: str
    token_type: str
    expires_at: str
    asha_id: str


class SyncOperationIn(BaseModel):
    operation_id: str = Field(..., min_length=4, max_length=128)
    operation_type: Literal[
        "visit_completion",
        "alert_status_update",
        "followup_note",
        "followup_task_upsert",
        "care_event_record",
        "document_verification_audit",
        "household_location_upsert",
        "geo_group_upsert",
        "route_plan_upsert",
    ]
    entity_key: str = Field(..., min_length=2, max_length=160)
    asha_id: str = Field(..., min_length=2, max_length=32)
    created_at: Optional[str] = None
    payload: Dict[str, Any] = Field(default_factory=dict)


class SyncBatchIn(BaseModel):
    operations: List[SyncOperationIn] = Field(..., max_length=200)


class SyncReceiptOut(BaseModel):
    operation_id: str
    operation_type: str
    entity_key: str
    status: Literal["accepted", "duplicate", "conflict", "rejected"]
    server_ack_id: Optional[str] = None
    detail: Optional[str] = None
    server_state: Optional[Dict[str, Any]] = None


class SyncBatchOut(BaseModel):
    server_time: str
    asha_id: str
    total_received: int
    accepted_count: int
    duplicate_count: int
    conflict_count: int
    rejected_count: int
    receipts: List[SyncReceiptOut]


class SyncServerSummaryOut(BaseModel):
    asha_id: str
    operations_count: int
    visit_completions_count: int
    alert_acknowledgements_count: int
    followup_notes_count: int
    followup_tasks_count: int = 0
    care_events_count: int = 0


class FollowupTaskCreateIn(BaseModel):
    household_id: str = Field(..., min_length=2, max_length=32)
    member_id: Optional[str] = Field(None, min_length=2, max_length=32)
    source_record_id: Optional[str] = Field(None, max_length=128)
    title: Optional[str] = Field(None, min_length=2, max_length=200)
    due_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    reason: str = Field(..., min_length=2, max_length=500)


class FollowupTaskRescheduleIn(BaseModel):
    rescheduled_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    reason: Optional[str] = Field(None, max_length=500)


class FollowupTaskListOut(BaseModel):
    asha_id: str
    total: int
    tasks: List[Dict[str, Any]]


class TimelineOut(BaseModel):
    household_id: str
    member_id: Optional[str] = None
    total: int
    events: List[Dict[str, Any]]


@lru_cache(maxsize=1)
def get_sync_store() -> ServerSyncStore:
    """Singleton persistent SQLite sync store (kept separate from data/ CSVs)."""
    return ServerSyncStore()


@router.post(
    "/sync/token",
    response_model=SyncTokenOut,
    responses={401: {"model": ErrorDetail}},
)
def issue_sync_token(payload: AshaLoginRequest) -> SyncTokenOut:
    svc = get_service()
    try:
        auth_res = svc.authenticate_asha(asha_id=payload.asha_id, asha_name=payload.asha_name)
    except AuthenticationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    user = auth_res["user"]
    tok = get_sync_store().issue_sync_token(asha_id=user["asha_id"], asha_name=user["display_name"])
    return SyncTokenOut(**tok)


@router.post(
    "/sync",
    response_model=SyncBatchOut,
    responses={401: {"model": ErrorDetail}},
)
def sync_operations(
    payload: SyncBatchIn,
    authorization: Optional[str] = Header(None),
) -> SyncBatchOut:
    store = get_sync_store()
    try:
        claims = store.verify_sync_token(authorization)
    except SyncAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    svc = get_service()
    res = store.process_batch(
        svc=svc,
        token_asha_id=str(claims["sub"]),
        operations=[op.model_dump() for op in payload.operations],
    )
    return SyncBatchOut(**res)


@router.get(
    "/sync/status",
    response_model=SyncServerSummaryOut,
    responses={401: {"model": ErrorDetail}, 403: {"model": ErrorDetail}},
)
def get_sync_status(
    asha_id: str = Query(..., min_length=2, max_length=32),
    authorization: Optional[str] = Header(None),
) -> SyncServerSummaryOut:
    store = get_sync_store()
    try:
        claims = store.verify_sync_token(authorization)
    except SyncAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    if str(claims["sub"]) != asha_id.strip():
        raise HTTPException(
            status_code=403,
            detail="Authenticated ASHA cannot query another ASHA's sync state.",
        )
    return SyncServerSummaryOut(**store.get_asha_sync_summary(asha_id.strip()))


# ---- V2 Phase 1: Follow-up Tasks & Household/Member Timelines ----


def _require_sync_asha(authorization: Optional[str]) -> str:
    try:
        claims = get_sync_store().verify_sync_token(authorization)
    except SyncAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    return str(claims["sub"]).strip()


@router.get(
    "/followup-tasks",
    response_model=FollowupTaskListOut,
    responses={401: {"model": ErrorDetail}},
)
def get_followup_tasks(
    household_id: Optional[str] = Query(None, min_length=2, max_length=32),
    status: Optional[str] = Query(None),
    authorization: Optional[str] = Header(None),
) -> FollowupTaskListOut:
    asha_id = _require_sync_asha(authorization)
    tasks = get_sync_store().list_followup_tasks(
        asha_id=asha_id,
        household_id=household_id,
        status=status,
    )
    return FollowupTaskListOut(asha_id=asha_id, total=len(tasks), tasks=tasks)


@router.post(
    "/followup-tasks",
    responses={
        400: {"model": ErrorDetail},
        401: {"model": ErrorDetail},
        403: {"model": ErrorDetail},
        404: {"model": ErrorDetail},
    },
)
def create_followup_task(
    payload: FollowupTaskCreateIn,
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    asha_id = _require_sync_asha(authorization)
    try:
        return get_sync_store().create_followup_task(
            svc=get_service(),
            asha_id=asha_id,
            household_id=payload.household_id.strip(),
            due_date=payload.due_date.strip(),
            reason=payload.reason.strip(),
            title=payload.title,
            member_id=payload.member_id.strip() if payload.member_id else None,
            source_record_id=payload.source_record_id,
        )
    except SyncAuthError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post(
    "/followup-tasks/{task_id}/reschedule",
    responses={
        400: {"model": ErrorDetail},
        401: {"model": ErrorDetail},
        403: {"model": ErrorDetail},
        404: {"model": ErrorDetail},
    },
)
def reschedule_followup_task(
    payload: FollowupTaskRescheduleIn,
    task_id: str = ApiPath(..., min_length=3, max_length=128),
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    asha_id = _require_sync_asha(authorization)
    try:
        return get_sync_store().transition_followup_task(
            asha_id=asha_id,
            task_id=task_id.strip(),
            next_status="RESCHEDULED",
            rescheduled_date=payload.rescheduled_date.strip(),
            reason=payload.reason,
        )
    except SyncAuthError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post(
    "/followup-tasks/{task_id}/complete",
    responses={
        400: {"model": ErrorDetail},
        401: {"model": ErrorDetail},
        403: {"model": ErrorDetail},
        404: {"model": ErrorDetail},
    },
)
def complete_followup_task(
    task_id: str = ApiPath(..., min_length=3, max_length=128),
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    asha_id = _require_sync_asha(authorization)
    try:
        return get_sync_store().transition_followup_task(
            asha_id=asha_id,
            task_id=task_id.strip(),
            next_status="COMPLETED",
        )
    except SyncAuthError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get(
    "/households/{household_id}/timeline",
    response_model=TimelineOut,
    responses={
        401: {"model": ErrorDetail},
        403: {"model": ErrorDetail},
        404: {"model": ErrorDetail},
    },
)
def get_household_timeline(
    household_id: str = ApiPath(..., min_length=2, max_length=32),
    authorization: Optional[str] = Header(None),
) -> TimelineOut:
    asha_id = _require_sync_asha(authorization)
    try:
        events = get_sync_store().get_timeline(
            svc=get_service(),
            asha_id=asha_id,
            household_id=household_id.strip(),
        )
    except SyncAuthError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return TimelineOut(
        household_id=household_id.strip(),
        member_id=None,
        total=len(events),
        events=events,
    )


@router.get(
    "/members/{member_id}/timeline",
    response_model=TimelineOut,
    responses={
        400: {"model": ErrorDetail},
        401: {"model": ErrorDetail},
        403: {"model": ErrorDetail},
        404: {"model": ErrorDetail},
    },
)
def get_member_timeline(
    member_id: str = ApiPath(..., min_length=2, max_length=32),
    authorization: Optional[str] = Header(None),
) -> TimelineOut:
    asha_id = _require_sync_asha(authorization)
    svc = get_service()
    try:
        mem = svc.get_member(member_id.strip())
        hid = mem["member"]["household_id"]
        events = get_sync_store().get_timeline(
            svc=svc,
            asha_id=asha_id,
            household_id=hid,
            member_id=member_id.strip(),
        )
    except SyncAuthError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return TimelineOut(household_id=hid, member_id=member_id.strip(), total=len(events), events=events)


@router.get(
    "/households/{household_id}/verified-observations",
    responses={
        401: {"model": ErrorDetail},
        403: {"model": ErrorDetail},
        404: {"model": ErrorDetail},
    },
)
def list_household_verified_observations(
    household_id: str = ApiPath(..., min_length=2, max_length=32),
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    asha_id = _require_sync_asha(authorization)
    svc = get_service()
    try:
        hh = svc.get_household(household_id.strip())
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if hh["household"]["asha_id"] != asha_id:
        raise HTTPException(
            status_code=403,
            detail="Authenticated ASHA cannot query another ASHA's household.",
        )
    items = get_sync_store().list_verified_observations(asha_id=asha_id, household_id=household_id.strip())
    return {
        "household_id": household_id.strip(),
        "total": len(items),
        "observations": items,
    }


@router.get(
    "/geo/locations",
    responses={401: {"model": ErrorDetail}},
)
def list_synced_household_locations(
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    asha_id = _require_sync_asha(authorization)
    items = get_sync_store().list_household_locations(asha_id=asha_id)
    return {"asha_id": asha_id, "total": len(items), "locations": items}


@router.get(
    "/geo/routes",
    responses={401: {"model": ErrorDetail}},
)
def list_synced_route_plans(
    authorization: Optional[str] = Header(None),
) -> Dict[str, Any]:
    asha_id = _require_sync_asha(authorization)
    items = get_sync_store().list_route_plans(asha_id=asha_id)
    return {"asha_id": asha_id, "total": len(items), "routes": items}
