-- Hermes 001_init.sql — SDLC-10 portable SQLite/PostgreSQL baseline
-- Scope: only the 15 regular tables that currently exist in services/ and platform/ Python code.
-- Planned tables are intentionally excluded; see the waiting-table section in design/database/er.md.
-- Portable DDL subset only: standard table/index statements with portable column types, constraints, and defaults.
-- SQLite note: foreign key enforcement should be enabled on each SQLite connection.
-- SQLite FTS5 virtual table announcement_fts is intentionally not created here (dialect-specific); see er.md.

-- ---------------------------------------------------------------------------
-- Shared kernel (platform/hermes_platform)
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    actor TEXT NOT NULL,
    role TEXT NOT NULL,
    action TEXT NOT NULL,
    resource TEXT NOT NULL,
    resource_id TEXT NOT NULL DEFAULT '',
    request_id TEXT NOT NULL DEFAULT '',
    before_json TEXT,
    after_json TEXT,
    meta_json TEXT
);

CREATE TABLE IF NOT EXISTS idempotency_keys (
    key TEXT PRIMARY KEY,
    result_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dead_letters (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL DEFAULT '',
    task_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    error TEXT NOT NULL DEFAULT '',
    retry_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL,
    last_failed_at TEXT NOT NULL
);

-- ---------------------------------------------------------------------------
-- B1 ingest (services/ingest/hermes_ingest/store.py)
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS announcements (
    url TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    source_id TEXT,
    region TEXT,
    title TEXT NOT NULL,
    publish_date TEXT,
    deadline TEXT,
    headcount INTEGER,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    is_active INTEGER NOT NULL,
    needs_manual_review INTEGER NOT NULL DEFAULT 0
);

-- Canonical positions schema from ingest/store.py (superset of copilot dev demo schema).
CREATE TABLE IF NOT EXISTS positions (
    id INTEGER PRIMARY KEY,
    announcement_url TEXT NOT NULL,
    source TEXT NOT NULL,
    region TEXT,
    unit TEXT NOT NULL,
    name TEXT NOT NULL,
    headcount INTEGER,
    education_raw TEXT,
    major_raw TEXT,
    target_raw TEXT,
    degree_ok INTEGER NOT NULL,
    fresh_ok INTEGER NOT NULL,
    major_unlimited INTEGER NOT NULL,
    major_cs INTEGER NOT NULL,
    match INTEGER NOT NULL,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    dedupe_key TEXT NOT NULL UNIQUE,
    CONSTRAINT fk_positions_announcement
        FOREIGN KEY (announcement_url) REFERENCES announcements(url)
);

-- ---------------------------------------------------------------------------
-- C1 portal commerce (services/portal/portal/store/models.py)
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    role TEXT NOT NULL DEFAULT 'user',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    product_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    file_path TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    order_no TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    state TEXT NOT NULL,
    refund_from_state TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    paid_at TEXT,
    delivered_at TEXT,
    CONSTRAINT fk_orders_user
        FOREIGN KEY (user_id) REFERENCES users(username),
    CONSTRAINT fk_orders_product
        FOREIGN KEY (product_id) REFERENCES products(product_id)
);

CREATE TABLE IF NOT EXISTS payment_events (
    id INTEGER PRIMARY KEY,
    event_id TEXT NOT NULL UNIQUE,
    order_no TEXT NOT NULL,
    status TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    payload_json TEXT NOT NULL,
    received_at TEXT NOT NULL,
    CONSTRAINT fk_payment_events_order
        FOREIGN KEY (order_no) REFERENCES orders(order_no)
);

CREATE TABLE IF NOT EXISTS download_tokens (
    id INTEGER PRIMARY KEY,
    order_no TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    max_downloads INTEGER NOT NULL DEFAULT 5,
    downloads_count INTEGER NOT NULL DEFAULT 0,
    revoked_at TEXT,
    CONSTRAINT fk_download_tokens_order
        FOREIGN KEY (order_no) REFERENCES orders(order_no)
);

-- ---------------------------------------------------------------------------
-- A1 / A2 / C2 read models and lookup tables
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS mart_jobs_active (
    row_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    source_url TEXT NOT NULL,
    region TEXT NOT NULL,
    unit TEXT NOT NULL,
    name TEXT NOT NULL,
    headcount INTEGER,
    degree_ok INTEGER NOT NULL,
    fresh_ok INTEGER NOT NULL,
    major_unlimited INTEGER NOT NULL,
    major_cs INTEGER NOT NULL,
    match INTEGER NOT NULL,
    publish_date TEXT,
    deadline TEXT,
    days_to_deadline INTEGER,
    needs_manual_review INTEGER NOT NULL DEFAULT 0,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    data_as_of TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS mart_jobs_daily (
    stat_date TEXT NOT NULL,
    region TEXT NOT NULL,
    source TEXT NOT NULL,
    new_count INTEGER NOT NULL,
    expired_count INTEGER NOT NULL,
    active_count INTEGER NOT NULL,
    match_count INTEGER NOT NULL,
    PRIMARY KEY (stat_date, region, source)
);

CREATE TABLE IF NOT EXISTS mart_data_quality (
    stat_date TEXT NOT NULL,
    source TEXT NOT NULL,
    fetched_count INTEGER NOT NULL,
    parsed_count INTEGER NOT NULL,
    parse_fail_rate REAL NOT NULL,
    missing_rate REAL NOT NULL,
    duplicate_rate REAL NOT NULL,
    dead_letter_open INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (stat_date, source)
);

CREATE TABLE IF NOT EXISTS criteria_glossary (
    row_id TEXT PRIMARY KEY,
    topic TEXT NOT NULL UNIQUE,
    rule_text TEXT NOT NULL,
    source_url TEXT NOT NULL,
    data_as_of TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS announcement_chunks (
    chunk_id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL,
    title TEXT,
    url TEXT NOT NULL,
    region TEXT,
    publish_date TEXT,
    chunk_no INTEGER NOT NULL,
    content TEXT NOT NULL
);

-- ---------------------------------------------------------------------------
-- Indexes declared in code
-- ---------------------------------------------------------------------------

CREATE INDEX IF NOT EXISTS idx_audit_action ON audit_log (action);
CREATE INDEX IF NOT EXISTS idx_audit_resource ON audit_log (resource, resource_id);
CREATE INDEX IF NOT EXISTS idx_dl_status ON dead_letters (status);
CREATE INDEX IF NOT EXISTS idx_orders_user ON orders (user_id);
CREATE INDEX IF NOT EXISTS idx_tokens_order ON download_tokens (order_no);
CREATE INDEX IF NOT EXISTS idx_positions_source ON positions (source);

-- ---------------------------------------------------------------------------
-- Additional portable indexes for known query paths
-- ---------------------------------------------------------------------------

CREATE INDEX IF NOT EXISTS idx_announcements_source_active ON announcements (source, is_active);
CREATE INDEX IF NOT EXISTS idx_positions_announcement_url ON positions (announcement_url);
CREATE INDEX IF NOT EXISTS idx_payment_events_order_no ON payment_events (order_no);
CREATE INDEX IF NOT EXISTS idx_audit_created_at ON audit_log (created_at);
CREATE INDEX IF NOT EXISTS idx_mart_jobs_active_region_deadline ON mart_jobs_active (region, deadline);
CREATE INDEX IF NOT EXISTS idx_mart_jobs_active_source ON mart_jobs_active (source);
CREATE INDEX IF NOT EXISTS idx_mart_jobs_active_deadline ON mart_jobs_active (deadline);
CREATE INDEX IF NOT EXISTS idx_mart_jobs_active_first_seen ON mart_jobs_active (first_seen);
CREATE INDEX IF NOT EXISTS idx_announcement_chunks_doc_id ON announcement_chunks (doc_id, chunk_no);
CREATE INDEX IF NOT EXISTS idx_announcement_chunks_url ON announcement_chunks (url);
