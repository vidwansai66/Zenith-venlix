CREATE TABLE IF NOT EXISTS sync_server_meta (
    meta_key TEXT PRIMARY KEY,
    meta_value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS synced_operations (
    operation_id TEXT PRIMARY KEY,
    operation_type TEXT NOT NULL,
    entity_key TEXT NOT NULL,
    asha_id TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    result_status TEXT NOT NULL,
    server_ack_id TEXT,
    detail TEXT,
    received_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS synced_visit_completions (
    visit_key TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL,
    member_id TEXT NOT NULL,
    due_item TEXT NOT NULL,
    asha_id TEXT NOT NULL,
    completed_at TEXT NOT NULL,
    notes TEXT,
    recorded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS synced_alert_acknowledgements (
    alert_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL,
    asha_id TEXT NOT NULL,
    member_id TEXT,
    household_id TEXT,
    status TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS synced_followup_notes (
    note_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL,
    asha_id TEXT NOT NULL,
    household_id TEXT NOT NULL,
    member_id TEXT,
    note_text TEXT NOT NULL,
    note_language TEXT NOT NULL,
    created_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS synced_followup_tasks (
    task_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL,
    asha_id TEXT NOT NULL,
    household_id TEXT NOT NULL,
    member_id TEXT,
    source_record_id TEXT,
    title TEXT NOT NULL,
    due_date TEXT NOT NULL,
    status TEXT NOT NULL,
    reason TEXT NOT NULL,
    rescheduled_date TEXT,
    reschedule_reason TEXT,
    completed_at TEXT,
    actor_id TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS synced_care_events (
    event_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL,
    asha_id TEXT NOT NULL,
    household_id TEXT NOT NULL,
    member_id TEXT,
    event_type TEXT NOT NULL,
    event_payload TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    source_reference TEXT,
    recorded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS synced_verified_observations (
    observation_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    household_id TEXT NOT NULL,
    member_id TEXT,
    asha_id TEXT NOT NULL,
    image_sha256 TEXT,
    field_key TEXT NOT NULL,
    field_label TEXT NOT NULL,
    extracted_raw_value TEXT,
    verified_value TEXT NOT NULL,
    unit TEXT,
    verification_status TEXT NOT NULL CHECK (verification_status IN ('CONFIRMED', 'CORRECTED')),
    ocr_confidence REAL,
    source_line_ref TEXT,
    verified_by TEXT NOT NULL,
    verified_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS synced_household_locations (
    household_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL,
    asha_id TEXT NOT NULL,
    latitude REAL,
    longitude REAL,
    accuracy_m REAL,
    captured_at TEXT,
    capture_source TEXT,
    verification_status TEXT NOT NULL CHECK (
        verification_status IN ('LOCATION_MISSING', 'UNVERIFIED', 'VERIFIED')
    ),
    captured_by TEXT,
    verified_by TEXT,
    verified_at TEXT,
    device_ref TEXT,
    correction_reason TEXT,
    version INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS synced_geo_groups (
    group_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL,
    asha_id TEXT NOT NULL,
    name TEXT NOT NULL,
    radius_km REAL NOT NULL,
    is_manual INTEGER NOT NULL DEFAULT 0,
    member_household_ids_json TEXT NOT NULL,
    centroid_lat REAL,
    centroid_lng REAL,
    version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS synced_route_plans (
    route_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL,
    asha_id TEXT NOT NULL,
    plan_date TEXT NOT NULL,
    name TEXT NOT NULL,
    total_straight_line_km REAL NOT NULL DEFAULT 0,
    clinical_tier_enforced INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL,
    stops_json TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
