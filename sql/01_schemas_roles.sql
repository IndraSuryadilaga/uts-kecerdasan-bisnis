-- =====================================================================
-- Market-to-Cart Data Warehouse - PT Batagor Banua Sejahtera
-- Tahap 1: schema, role, hak akses, dan tabel audit (sesuai bab 5 - Storage)
-- Password di bawah hanya untuk lingkungan kuliah/dev. Ganti jika dipakai sungguhan.
-- =====================================================================

-- ---------- 1. Schema ----------
CREATE SCHEMA IF NOT EXISTS stg_raw;    -- data mentah hasil ekstraksi
CREATE SCHEMA IF NOT EXISTS stg_clean;  -- data bersih siap dimuat
CREATE SCHEMA IF NOT EXISTS dw;         -- star schema: 6 dimensi + 4 fakta
CREATE SCHEMA IF NOT EXISTS mart;       -- 4 data mart (view / materialized view)
CREATE SCHEMA IF NOT EXISTS audit;      -- etl_log, rejected_records, data_quality_log

-- ---------- 2. Role ----------
CREATE ROLE etl_role      LOGIN PASSWORD 'etl_pass';
CREATE ROLE analyst_role  LOGIN PASSWORD 'analyst_pass';
CREATE ROLE admin_role    LOGIN PASSWORD 'admin_pass' CREATEROLE;
CREATE ROLE auditor_role  LOGIN PASSWORD 'auditor_pass';

GRANT CONNECT ON DATABASE batagor_dw TO etl_role, analyst_role, admin_role, auditor_role;

-- ---------- 3. Tabel audit ----------
CREATE TABLE IF NOT EXISTS audit.etl_log (
    log_id          BIGSERIAL PRIMARY KEY,
    run_id          TEXT        NOT NULL,
    source_name     TEXT        NOT NULL,
    target_table    TEXT,
    start_time      TIMESTAMPTZ NOT NULL DEFAULT now(),
    end_time        TIMESTAMPTZ,
    rows_extracted  INTEGER,
    rows_loaded     INTEGER,
    status          TEXT        NOT NULL CHECK (status IN ('RUNNING','SUCCESS','FAILED','SKIPPED')),
    error_message   TEXT
);
CREATE INDEX IF NOT EXISTS ix_etl_log_run    ON audit.etl_log (run_id);
CREATE INDEX IF NOT EXISTS ix_etl_log_start  ON audit.etl_log (start_time DESC);

CREATE TABLE IF NOT EXISTS audit.rejected_records (
    reject_id        BIGSERIAL PRIMARY KEY,
    run_id           TEXT        NOT NULL,
    source_name      TEXT        NOT NULL,
    target_table     TEXT        NOT NULL,
    source_record_id TEXT,
    rule_id          TEXT        NOT NULL,   -- contoh: CLN-03, VAL-03, VAL-04
    reason           TEXT        NOT NULL,
    raw_payload      JSONB,
    rejected_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved         BOOLEAN     NOT NULL DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS ix_rejected_rule ON audit.rejected_records (rule_id);

CREATE TABLE IF NOT EXISTS audit.data_quality_log (
    dq_id            BIGSERIAL PRIMARY KEY,
    run_id           TEXT        NOT NULL,
    rule_id          TEXT        NOT NULL,   -- contoh: VAL-05
    table_name       TEXT        NOT NULL,
    source_record_id TEXT,
    message          TEXT        NOT NULL,
    logged_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_dq_logged ON audit.data_quality_log (logged_at DESC);

-- ---------- 4. Hak akses ----------
-- Semua objek dibuat oleh 'postgres' (superuser init), jadi default privileges
-- didefinisikan untuk objek yang dibuat oleh postgres.

-- 4a. etl_role: tulis ke staging + dw + audit, boleh membuat objek di mart (refresh view)
GRANT USAGE, CREATE ON SCHEMA stg_raw, stg_clean, mart TO etl_role;
GRANT USAGE ON SCHEMA dw, audit TO etl_role;

ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA stg_raw, stg_clean
    GRANT ALL ON TABLES TO etl_role;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA stg_raw, stg_clean, dw, audit
    GRANT USAGE, SELECT ON SEQUENCES TO etl_role;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA dw
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO etl_role;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA audit
    GRANT SELECT, INSERT, UPDATE ON TABLES TO etl_role;

GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA audit TO etl_role;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA audit TO etl_role;

-- 4b. analyst_role: hanya baca mart (+ audit untuk halaman Pipeline di dashboard)
GRANT USAGE ON SCHEMA mart, audit TO analyst_role;
GRANT SELECT ON ALL TABLES IN SCHEMA audit TO analyst_role;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA mart, audit
    GRANT SELECT ON TABLES TO analyst_role;
-- view mart nanti dibuat oleh etl_role, jadi beri default privilege untuk etl_role juga
ALTER DEFAULT PRIVILEGES FOR ROLE etl_role IN SCHEMA mart
    GRANT SELECT ON TABLES TO analyst_role;

-- 4c. auditor_role: hanya baca log
GRANT USAGE ON SCHEMA audit TO auditor_role;
GRANT SELECT ON ALL TABLES IN SCHEMA audit TO auditor_role;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA audit
    GRANT SELECT ON TABLES TO auditor_role;

-- 4d. admin_role: kelola semua schema
GRANT ALL ON SCHEMA stg_raw, stg_clean, dw, mart, audit TO admin_role;
GRANT ALL ON ALL TABLES    IN SCHEMA stg_raw, stg_clean, dw, mart, audit TO admin_role;
GRANT ALL ON ALL SEQUENCES IN SCHEMA stg_raw, stg_clean, dw, mart, audit TO admin_role;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA stg_raw, stg_clean, dw, mart, audit
    GRANT ALL ON TABLES TO admin_role;

-- Pastikan role lain tidak bisa membuat objek sembarangan di schema public
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
