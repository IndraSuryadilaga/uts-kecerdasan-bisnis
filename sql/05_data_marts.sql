-- =====================================================================
-- Tahap 5: 4 Data Mart (schema mart) + status pipeline untuk dashboard
--   mart.distribution     Kebutuhan 1  porsi sisa, biaya kirim, efisiensi rute   (endpoint x hari)
--   mart.sales_endpoint   Kebutuhan 2  pendapatan, biaya bahan, biaya kirim, gross margin (endpoint x hari)
--   mart.procurement      harga beli vs harga acuan pasar (price gap)             (pembelian)
--   mart.production       rencana vs realisasi, efisiensi resep BOM               (batch produksi)
--   mart.pipeline_status  apakah seluruh fakta berhasil dimuat & mart sudah segar
--
-- Berupa MATERIALIZED VIEW, disegarkan oleh ETL (etl/refresh_marts.py) setelah semua fakta berhasil dimuat.
-- Dijalankan sebagai postgres; objek dibuat atas nama etl_role agar etl_role boleh REFRESH,
-- dan default privileges Tahap 1 otomatis memberi SELECT kepada analyst_role.
-- Aman dijalankan ulang (DROP lalu CREATE).
-- =====================================================================
SET ROLE etl_role;

DROP VIEW IF EXISTS mart.pipeline_status;
DROP MATERIALIZED VIEW IF EXISTS mart.distribution;
DROP MATERIALIZED VIEW IF EXISTS mart.sales_endpoint;
DROP MATERIALIZED VIEW IF EXISTS mart.procurement;
DROP MATERIALIZED VIEW IF EXISTS mart.production;

-- ---------------------------------------------------------------------
-- 1. Distribution Data Mart  (Kebutuhan 1: titik mana yang menerima porsi berlebih?)
--    Rumus sisa sama dengan query di dokumen. Target sisa <= 10%.
--    LEFT JOIN: pengiriman tanpa data penjualan (mis. baris penjualan ditolak) tetap tampil,
--    dengan quantity_sold dan porsi_sisa = NULL.
-- ---------------------------------------------------------------------
CREATE MATERIALIZED VIEW mart.distribution AS
WITH dl AS (
    SELECT date_key, endpoint_key,
           SUM(quantity_delivered)   AS quantity_delivered,
           SUM(delivery_cost)        AS delivery_cost,
           AVG(distance_km)          AS distance_km,
           AVG(estimated_duration)   AS estimated_duration,
           AVG(actual_duration)      AS actual_duration
    FROM dw.fact_distribution
    GROUP BY date_key, endpoint_key
), s AS (
    SELECT date_key, endpoint_key,
           SUM(quantity_sold)        AS quantity_sold,
           MAX(weather_condition)    AS weather_condition
    FROM dw.fact_sales
    GROUP BY date_key, endpoint_key
)
SELECT d.date_key,
       d.full_date                                   AS tanggal,
       d.year, d.month, d.month_name, d.day_name,
       e.endpoint_id, e.endpoint_name, e.endpoint_type, e.area,
       dl.quantity_delivered,
       s.quantity_sold,
       dl.quantity_delivered - s.quantity_sold       AS porsi_sisa,
       ROUND(100.0 * (dl.quantity_delivered - s.quantity_sold)
             / NULLIF(dl.quantity_delivered, 0), 1)  AS sisa_persen,
       (100.0 * (dl.quantity_delivered - s.quantity_sold)
             / NULLIF(dl.quantity_delivered, 0)) > 10 AS melebihi_target_sisa,
       dl.delivery_cost                              AS biaya_kirim,
       ROUND(dl.delivery_cost / NULLIF(dl.quantity_delivered, 0), 2) AS biaya_kirim_per_porsi,
       ROUND(dl.distance_km, 2)                      AS distance_km,
       ROUND(dl.estimated_duration, 1)               AS estimated_duration,
       ROUND(dl.actual_duration, 1)                  AS actual_duration,
       ROUND(dl.actual_duration - dl.estimated_duration, 1) AS selisih_durasi_menit,
       s.weather_condition
FROM dl
JOIN dw.dim_date     d ON d.date_key     = dl.date_key
JOIN dw.dim_endpoint e ON e.endpoint_key = dl.endpoint_key
LEFT JOIN s ON s.date_key = dl.date_key AND s.endpoint_key = dl.endpoint_key;

CREATE INDEX ix_mart_dist_tgl ON mart.distribution (tanggal);
CREATE INDEX ix_mart_dist_ep  ON mart.distribution (endpoint_id);

-- ---------------------------------------------------------------------
-- 2. Sales & Endpoint Data Mart  (Kebutuhan 2: titik mana yang gross margin-nya di bawah 30%?)
--    biaya bahan = porsi terjual x biaya bahan per porsi hari itu
--    biaya bahan per porsi = total pengadaan hari itu / total porsi diproduksi hari itu
--    gross margin = pendapatan - biaya bahan - biaya kirim.   Target margin >= 30%.
--    Untuk margin periode, jumlahkan kolom lalu bagi: SUM(gross_margin) / SUM(pendapatan).
--    Hari tanpa data pengadaan/produksi tidak punya dasar biaya, sehingga tidak ikut (sama seperti query dokumen).
-- ---------------------------------------------------------------------
CREATE MATERIALIZED VIEW mart.sales_endpoint AS
WITH biaya_porsi AS (
    SELECT b.date_key, b.biaya_bahan / NULLIF(p.porsi, 0) AS biaya_per_porsi
    FROM (SELECT date_key, SUM(total_amount) AS biaya_bahan
          FROM dw.fact_procurement GROUP BY date_key) b
    JOIN (SELECT date_key, SUM(quantity_produced) AS porsi
          FROM dw.fact_production GROUP BY date_key) p USING (date_key)
), kirim AS (
    SELECT date_key, endpoint_key, SUM(delivery_cost) AS biaya_kirim
    FROM dw.fact_distribution GROUP BY date_key, endpoint_key
), jual AS (
    SELECT date_key, endpoint_key,
           SUM(quantity_sold) AS qty, SUM(revenue) AS rev, MAX(weather_condition) AS weather_condition
    FROM dw.fact_sales GROUP BY date_key, endpoint_key
)
SELECT d.date_key,
       d.full_date                                   AS tanggal,
       d.year, d.month, d.month_name, d.day_name,
       e.endpoint_id, e.endpoint_name, e.endpoint_type, e.area,
       j.qty                                         AS quantity_sold,
       j.rev                                         AS pendapatan,
       j.qty * bp.biaya_per_porsi                    AS biaya_bahan,
       COALESCE(k.biaya_kirim, 0)                    AS biaya_kirim,
       j.rev - j.qty * bp.biaya_per_porsi - COALESCE(k.biaya_kirim, 0) AS gross_margin,
       ROUND(100.0 * (j.rev - j.qty * bp.biaya_per_porsi - COALESCE(k.biaya_kirim, 0))
             / NULLIF(j.rev, 0), 1)                  AS margin_persen,
       ROUND(bp.biaya_per_porsi, 2)                  AS biaya_bahan_per_porsi,
       j.weather_condition
FROM jual j
JOIN biaya_porsi bp ON bp.date_key = j.date_key
JOIN dw.dim_endpoint e ON e.endpoint_key = j.endpoint_key
JOIN dw.dim_date     d ON d.date_key     = j.date_key
LEFT JOIN kirim k ON k.date_key = j.date_key AND k.endpoint_key = j.endpoint_key;

CREATE INDEX ix_mart_sales_tgl ON mart.sales_endpoint (tanggal);
CREATE INDEX ix_mart_sales_ep  ON mart.sales_endpoint (endpoint_id);

-- ---------------------------------------------------------------------
-- 3. Procurement Data Mart  (biaya bahan dan price gap terhadap harga acuan pasar publik)
--    market_price adalah harga konsumen nasional, bukan harga suplier: selisih dibaca sebagai acuan.
--    Rata-rata harga harus berbobot kuantitas: SUM(total_amount) / SUM(quantity).
-- ---------------------------------------------------------------------
CREATE MATERIALIZED VIEW mart.procurement AS
SELECT d.date_key,
       d.full_date                                   AS tanggal,
       d.year, d.month, d.month_name, d.day_name,
       s.supplier_id, s.supplier_name, s.supplier_category,
       m.material_id, m.material_name, m.material_category, m.commodity_name,
       f.quantity,
       f.unit_price,
       f.total_amount,
       f.market_price,
       f.unit_price - f.market_price                 AS selisih_harga,
       ROUND(100.0 * (f.unit_price - f.market_price) / NULLIF(f.market_price, 0), 1) AS selisih_persen,
       f.total_amount - f.quantity * f.market_price  AS kelebihan_bayar_vs_acuan
FROM dw.fact_procurement f
JOIN dw.dim_date     d ON d.date_key     = f.date_key
JOIN dw.dim_supplier s ON s.supplier_key = f.supplier_key
JOIN dw.dim_material m ON m.material_key = f.material_key;

CREATE INDEX ix_mart_proc_tgl ON mart.procurement (tanggal);
CREATE INDEX ix_mart_proc_sup ON mart.procurement (supplier_id);

-- ---------------------------------------------------------------------
-- 4. Production Data Mart  (rencana vs realisasi, efisiensi resep BOM)
--    kg_per_porsi_aktual dibanding standar di dim_product (versi yang berlaku pada hari itu).
--    deviasi_bom_persen > 0 berarti bahan terpakai lebih banyak dari resep standar.
-- ---------------------------------------------------------------------
CREATE MATERIALIZED VIEW mart.production AS
SELECT d.date_key,
       d.full_date                                   AS tanggal,
       d.year, d.month, d.month_name, d.day_name,
       p.product_id, p.product_name, p.product_category,
       f.production_batch_id,
       f.quantity_planned,
       f.quantity_produced,
       f.quantity_used                               AS bahan_terpakai_kg,
       ROUND(100.0 * f.quantity_produced / NULLIF(f.quantity_planned, 0), 1)  AS capaian_persen,
       ROUND(f.quantity_used / NULLIF(f.quantity_produced, 0), 4)             AS kg_per_porsi_aktual,
       p.standard_material_kg_per_portion                                     AS kg_per_porsi_standar,
       ROUND(100.0 * (f.quantity_used / NULLIF(f.quantity_produced, 0) - p.standard_material_kg_per_portion)
             / NULLIF(p.standard_material_kg_per_portion, 0), 1)              AS deviasi_bom_persen
FROM dw.fact_production f
JOIN dw.dim_date    d ON d.date_key    = f.date_key
JOIN dw.dim_product p ON p.product_key = f.product_key;

CREATE INDEX ix_mart_prod_tgl ON mart.production (tanggal);

-- ---------------------------------------------------------------------
-- 5. Status pipeline untuk dashboard: tampilkan "data belum lengkap" jika is_complete = FALSE.
--    is_complete = keempat fakta pada pemuatan terakhir SUKSES dan mart disegarkan setelahnya.
-- ---------------------------------------------------------------------
CREATE VIEW mart.pipeline_status AS
WITH latest AS (
    SELECT DISTINCT ON (target_table) target_table, status, end_time
    FROM audit.etl_log
    WHERE target_table IN ('dw.fact_procurement', 'dw.fact_production', 'dw.fact_sales', 'dw.fact_distribution')
    ORDER BY target_table, log_id DESC
), mr AS (
    SELECT max(end_time) AS refreshed_at
    FROM audit.etl_log WHERE source_name = 'mart_refresh' AND status = 'SUCCESS'
)
SELECT (SELECT count(*) FROM latest WHERE status = 'SUCCESS') = 4          AS facts_ok,
       (SELECT max(end_time) FROM latest)                                  AS last_fact_load,
       mr.refreshed_at                                                     AS mart_refreshed_at,
       COALESCE((SELECT count(*) FROM latest WHERE status = 'SUCCESS') = 4
                AND mr.refreshed_at >= (SELECT max(end_time) FROM latest), FALSE) AS is_complete
FROM mr;

RESET ROLE;

-- Jaring pengaman hak akses (default privileges Tahap 1 sudah memberi SELECT ke analyst_role)
GRANT USAGE ON SCHEMA mart TO analyst_role;
GRANT SELECT ON ALL TABLES IN SCHEMA mart TO analyst_role;
