-- =====================================================================
-- Tahap 4: tabel Raw Staging (stg_raw) dan Clean Staging (stg_clean)
-- Jalankan sebagai superuser postgres. Aman dijalankan ulang.
--
-- stg_raw   : semua kolom TEXT agar nilai asli sumber tidak diubah (source preservation),
--             + 3 kolom metadata: source_name, extracted_at, run_id
-- stg_clean : sudah bersih, bertipe, dan siap dimuat ke dw. Dibangun ulang tiap transform.
-- =====================================================================

-- ---------------------------- RAW STAGING ----------------------------
CREATE TABLE IF NOT EXISTS stg_raw.raw_procurement (
    source_record_id TEXT, purchase_date TEXT, supplier_id TEXT, material_id TEXT,
    quantity TEXT, unit TEXT, unit_price TEXT, total_amount TEXT,
    source_name TEXT, extracted_at TIMESTAMPTZ, run_id TEXT
);
CREATE TABLE IF NOT EXISTS stg_raw.raw_sales (
    source_record_id TEXT, sales_date TEXT, endpoint_id TEXT, quantity_sold TEXT, revenue TEXT,
    sheet_name TEXT,
    source_name TEXT, extracted_at TIMESTAMPTZ, run_id TEXT
);
CREATE TABLE IF NOT EXISTS stg_raw.raw_distribution (
    source_record_id TEXT, delivery_date TEXT, endpoint_id TEXT, location_id TEXT,
    quantity_delivered TEXT, distance_km TEXT, delivery_cost TEXT,
    estimated_duration TEXT, actual_duration TEXT,
    source_name TEXT, extracted_at TIMESTAMPTZ, run_id TEXT
);
CREATE TABLE IF NOT EXISTS stg_raw.raw_production (
    production_batch_id TEXT, production_date TEXT, product_id TEXT,
    quantity_planned TEXT, quantity_produced TEXT, updated_at TEXT,
    source_name TEXT, extracted_at TIMESTAMPTZ, run_id TEXT
);
CREATE TABLE IF NOT EXISTS stg_raw.raw_production_usage (
    production_batch_id TEXT, material_id TEXT, quantity_used TEXT, updated_at TEXT,
    source_name TEXT, extracted_at TIMESTAMPTZ, run_id TEXT
);
-- raw_master: satu tabel untuk 5 sumber master (supplier, material, product, location, endpoint)
CREATE TABLE IF NOT EXISTS stg_raw.raw_master (
    entity TEXT, payload TEXT,
    source_name TEXT, extracted_at TIMESTAMPTZ, run_id TEXT
);
-- raw_external_data: respons API (food_price, weather, routing), satu baris per item JSON
CREATE TABLE IF NOT EXISTS stg_raw.raw_external_data (
    dataset TEXT, payload TEXT,
    source_name TEXT, extracted_at TIMESTAMPTZ, run_id TEXT
);

CREATE INDEX IF NOT EXISTS ix_raw_proc_run  ON stg_raw.raw_procurement (run_id);
CREATE INDEX IF NOT EXISTS ix_raw_sales_run ON stg_raw.raw_sales (run_id);
CREATE INDEX IF NOT EXISTS ix_raw_dist_run  ON stg_raw.raw_distribution (run_id);
CREATE INDEX IF NOT EXISTS ix_raw_prod_run  ON stg_raw.raw_production (run_id);

-- --------------------------- CLEAN STAGING ---------------------------
CREATE TABLE IF NOT EXISTS stg_clean.stg_master (
    entity       TEXT  NOT NULL,      -- supplier | material | product | location | endpoint
    business_key TEXT  NOT NULL,
    attrs        JSONB NOT NULL,
    run_id       TEXT,
    PRIMARY KEY (entity, business_key)
);
CREATE TABLE IF NOT EXISTS stg_clean.stg_procurement (
    source_record_id TEXT PRIMARY KEY,
    purchase_date    DATE          NOT NULL,
    supplier_id      TEXT          NOT NULL,
    material_id      TEXT          NOT NULL,
    quantity         NUMERIC(14,3) NOT NULL,   -- kg
    unit_price       NUMERIC(14,2) NOT NULL,   -- Rp per kg
    total_amount     NUMERIC(16,2) NOT NULL,
    market_price     NUMERIC(14,2),
    run_id           TEXT
);
CREATE TABLE IF NOT EXISTS stg_clean.stg_production (
    production_batch_id TEXT PRIMARY KEY,
    production_date     DATE          NOT NULL,
    product_id          TEXT          NOT NULL,
    quantity_planned    INTEGER       NOT NULL,
    quantity_produced   INTEGER       NOT NULL,
    quantity_used       NUMERIC(12,3) NOT NULL,   -- kg
    run_id              TEXT
);
CREATE TABLE IF NOT EXISTS stg_clean.stg_sales (
    source_record_id  TEXT PRIMARY KEY,
    sales_date        DATE          NOT NULL,
    endpoint_id       TEXT          NOT NULL,
    quantity_sold     INTEGER       NOT NULL,
    revenue           NUMERIC(16,2) NOT NULL,
    weather_condition TEXT,
    run_id            TEXT
);
CREATE TABLE IF NOT EXISTS stg_clean.stg_distribution (
    source_record_id   TEXT PRIMARY KEY,
    delivery_date      DATE          NOT NULL,
    endpoint_id        TEXT          NOT NULL,
    location_id        TEXT          NOT NULL,
    quantity_delivered INTEGER       NOT NULL,
    delivery_cost      NUMERIC(14,2) NOT NULL,
    distance_km        NUMERIC(8,2),
    estimated_duration INTEGER,
    actual_duration    INTEGER,
    run_id             TEXT
);
CREATE TABLE IF NOT EXISTS stg_clean.stg_external_data (
    dataset     TEXT  NOT NULL,           -- food_price | weather | routing
    natural_key TEXT  NOT NULL,
    attrs       JSONB NOT NULL,
    run_id      TEXT,
    PRIMARY KEY (dataset, natural_key)
);

-- Hak akses (tabel dibuat oleh postgres, jadi default privileges Tahap 1 sebenarnya sudah cukup;
-- ini jaring pengaman jika tabel dibuat sebelum default privileges berlaku)
GRANT ALL ON ALL TABLES IN SCHEMA stg_raw, stg_clean TO etl_role;
GRANT ALL ON ALL TABLES IN SCHEMA stg_raw, stg_clean TO admin_role;
