-- =====================================================================
-- Tahap 2: Star schema (schema dw) - 6 dimensi terkonfirmasi + 4 tabel fakta
-- Mengikuti ERD bab 5 (Data Scheme Design).
-- SCD Type 2: effective_start_date, effective_end_date, is_current
-- Aman dijalankan ulang (IF NOT EXISTS).
-- =====================================================================
SET search_path = dw;

-- ---------------------------------------------------------------------
-- DIMENSI
-- ---------------------------------------------------------------------

-- dim_date: tidak berubah, pre-populated 2024-2030 (lihat 03_seed_dim_date.sql)
CREATE TABLE IF NOT EXISTS dim_date (
    date_key    INTEGER  PRIMARY KEY,          -- format YYYYMMDD, contoh 20260105
    full_date   DATE     NOT NULL UNIQUE,
    day         SMALLINT NOT NULL,
    day_name    TEXT     NOT NULL,
    month       SMALLINT NOT NULL,
    month_name  TEXT     NOT NULL,
    quarter     SMALLINT NOT NULL,
    year        SMALLINT NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_material (
    material_key         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    material_id          TEXT    NOT NULL,                 -- business key
    material_name        TEXT    NOT NULL,
    material_category    TEXT,
    unit                 TEXT    NOT NULL DEFAULT 'kg',
    commodity_name       TEXT,                             -- pemetaan ke harga acuan publik
    effective_start_date DATE    NOT NULL,
    effective_end_date   DATE    NOT NULL DEFAULT DATE '9999-12-31',
    is_current           BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (material_id, effective_start_date)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_dim_material_current
    ON dim_material (material_id) WHERE is_current;

CREATE TABLE IF NOT EXISTS dim_product (
    product_key                    BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id                     TEXT    NOT NULL,
    product_name                   TEXT    NOT NULL,
    product_category               TEXT,
    standard_material_kg_per_portion NUMERIC(8,4),         -- takaran standar BOM per porsi
    effective_start_date           DATE    NOT NULL,
    effective_end_date             DATE    NOT NULL DEFAULT DATE '9999-12-31',
    is_current                     BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (product_id, effective_start_date)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_dim_product_current
    ON dim_product (product_id) WHERE is_current;

CREATE TABLE IF NOT EXISTS dim_supplier (
    supplier_key         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    supplier_id          TEXT    NOT NULL,
    supplier_name        TEXT    NOT NULL,
    supplier_category    TEXT,
    address              TEXT,
    effective_start_date DATE    NOT NULL,
    effective_end_date   DATE    NOT NULL DEFAULT DATE '9999-12-31',
    is_current           BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (supplier_id, effective_start_date)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_dim_supplier_current
    ON dim_supplier (supplier_id) WHERE is_current;

CREATE TABLE IF NOT EXISTS dim_location (
    location_key         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    location_id          TEXT    NOT NULL,
    location_name        TEXT    NOT NULL,
    address              TEXT,
    region               TEXT,
    latitude             NUMERIC(9,6),
    longitude            NUMERIC(9,6),
    effective_start_date DATE    NOT NULL,
    effective_end_date   DATE    NOT NULL DEFAULT DATE '9999-12-31',
    is_current           BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (location_id, effective_start_date)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_dim_location_current
    ON dim_location (location_id) WHERE is_current;

-- dim_endpoint dimuat SETELAH dim_location (punya FK location_key)
CREATE TABLE IF NOT EXISTS dim_endpoint (
    endpoint_key         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    endpoint_id          TEXT    NOT NULL,
    endpoint_name        TEXT    NOT NULL,
    endpoint_type        TEXT    NOT NULL,   -- Gerobak Sendiri, Gerobak Mitra, Outlet Mandiri, Toko/Kantin Mitra
    area                 TEXT,
    location_key         BIGINT  NOT NULL REFERENCES dim_location (location_key),
    effective_start_date DATE    NOT NULL,
    effective_end_date   DATE    NOT NULL DEFAULT DATE '9999-12-31',
    is_current           BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (endpoint_id, effective_start_date)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_dim_endpoint_current
    ON dim_endpoint (endpoint_id) WHERE is_current;

-- ---------------------------------------------------------------------
-- FAKTA  (kunci UPSERT = kunci bisnis + date_key, sesuai tabel grain)
-- ---------------------------------------------------------------------

-- Grain: satu pembelian per bahan per suplier per tanggal
CREATE TABLE IF NOT EXISTS fact_procurement (
    procurement_key  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_record_id TEXT          NOT NULL,
    date_key         INTEGER       NOT NULL REFERENCES dim_date (date_key),
    supplier_key     BIGINT        NOT NULL REFERENCES dim_supplier (supplier_key),
    material_key     BIGINT        NOT NULL REFERENCES dim_material (material_key),
    quantity         NUMERIC(14,3) NOT NULL CHECK (quantity     >= 0),  -- kg
    unit_price       NUMERIC(14,2) NOT NULL CHECK (unit_price   >= 0),  -- Rp per kg
    total_amount     NUMERIC(16,2) NOT NULL CHECK (total_amount >= 0),
    market_price     NUMERIC(14,2),                                     -- NULL jika API gagal
    UNIQUE (source_record_id, date_key)
);
CREATE INDEX IF NOT EXISTS ix_fproc_date     ON fact_procurement (date_key);
CREATE INDEX IF NOT EXISTS ix_fproc_supplier ON fact_procurement (supplier_key);
CREATE INDEX IF NOT EXISTS ix_fproc_material ON fact_procurement (material_key);

-- Grain: satu batch produksi per produk per tanggal
-- quantity_planned & quantity_produced dalam porsi; quantity_used dalam kg
CREATE TABLE IF NOT EXISTS fact_production (
    production_key       BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    production_batch_id  TEXT          NOT NULL,
    date_key             INTEGER       NOT NULL REFERENCES dim_date (date_key),
    product_key          BIGINT        NOT NULL REFERENCES dim_product (product_key),
    quantity_planned     INTEGER       NOT NULL CHECK (quantity_planned  >= 0),
    quantity_produced    INTEGER       NOT NULL CHECK (quantity_produced >= 0),
    quantity_used        NUMERIC(12,3) NOT NULL CHECK (quantity_used     >= 0),
    UNIQUE (production_batch_id, date_key)
);
CREATE INDEX IF NOT EXISTS ix_fprod_date    ON fact_production (date_key);
CREATE INDEX IF NOT EXISTS ix_fprod_product ON fact_production (product_key);

-- Grain: total penjualan satu titik per tanggal
CREATE TABLE IF NOT EXISTS fact_sales (
    sales_key         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_record_id  TEXT          NOT NULL,
    date_key          INTEGER       NOT NULL REFERENCES dim_date (date_key),
    endpoint_key      BIGINT        NOT NULL REFERENCES dim_endpoint (endpoint_key),
    quantity_sold     INTEGER       NOT NULL CHECK (quantity_sold >= 0),
    revenue           NUMERIC(16,2) NOT NULL CHECK (revenue       >= 0),
    weather_condition TEXT,                                        -- NULL jika API gagal
    UNIQUE (source_record_id, date_key)
);
CREATE INDEX IF NOT EXISTS ix_fsales_date     ON fact_sales (date_key);
CREATE INDEX IF NOT EXISTS ix_fsales_endpoint ON fact_sales (endpoint_key);

-- Grain: satu pengiriman ke satu titik per tanggal
CREATE TABLE IF NOT EXISTS fact_distribution (
    distribution_key   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_record_id   TEXT          NOT NULL,
    date_key           INTEGER       NOT NULL REFERENCES dim_date (date_key),
    endpoint_key       BIGINT        NOT NULL REFERENCES dim_endpoint (endpoint_key),
    location_key       BIGINT        NOT NULL REFERENCES dim_location (location_key),
    quantity_delivered INTEGER       NOT NULL CHECK (quantity_delivered >= 0),
    delivery_cost      NUMERIC(14,2) NOT NULL CHECK (delivery_cost      >= 0),
    distance_km        NUMERIC(8,2)  CHECK (distance_km >= 0),
    estimated_duration INTEGER       CHECK (estimated_duration >= 0),   -- menit
    actual_duration    INTEGER       CHECK (actual_duration    >= 0),   -- menit
    UNIQUE (source_record_id, date_key)
);
CREATE INDEX IF NOT EXISTS ix_fdist_date     ON fact_distribution (date_key);
CREATE INDEX IF NOT EXISTS ix_fdist_endpoint ON fact_distribution (endpoint_key);
CREATE INDEX IF NOT EXISTS ix_fdist_location ON fact_distribution (location_key);

-- ---------------------------------------------------------------------
-- Hak akses untuk tabel yang baru dibuat (default privileges dari Tahap 1
-- hanya berlaku untuk objek yang dibuat SETELAH didefinisikan; ini jaring pengaman)
-- ---------------------------------------------------------------------
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES    IN SCHEMA dw TO etl_role;
GRANT USAGE, SELECT                  ON ALL SEQUENCES IN SCHEMA dw TO etl_role;
GRANT ALL                            ON ALL TABLES    IN SCHEMA dw TO admin_role;
