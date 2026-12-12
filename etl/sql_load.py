"""SQL untuk tahap Load (tanpa import apa pun, agar bisa diuji langsung lewat psql).

Parameter bernama:  :run_date  (tanggal proses)   :since  (batas bawah jendela load, NULL = semua)
"""

# ---------------------------------------------------------------------------------------------
# Dimensi SCD Type 2. Pencarian dilakukan di dw.* berdasarkan business key.
#   trigger = atribut yang memicu versi baru; type1 = atribut yang ditimpa di versi aktif.
#   Baris pertama sebuah business key berlaku sejak 1900-01-01 supaya data transaksi lama tetap terhubung.
# ---------------------------------------------------------------------------------------------
INITIAL_START = "DATE '1900-01-01'"

DIM_SPECS = [
    dict(table="dim_supplier", key="supplier_id", trigger=["supplier_name", "supplier_category", "address"], type1=[],
         src="""SELECT business_key AS supplier_id,
                       attrs->>'supplier_name' AS supplier_name,
                       attrs->>'supplier_category' AS supplier_category,
                       attrs->>'address' AS address
                FROM stg_clean.stg_master WHERE entity = 'supplier'"""),
    dict(table="dim_material", key="material_id", trigger=["material_name", "material_category", "unit", "commodity_name"],
         type1=[],
         src="""SELECT business_key AS material_id,
                       attrs->>'material_name' AS material_name,
                       attrs->>'material_category' AS material_category,
                       COALESCE(attrs->>'unit', 'kg') AS unit,
                       attrs->>'commodity_name' AS commodity_name
                FROM stg_clean.stg_master WHERE entity = 'material'"""),
    dict(table="dim_product", key="product_id",
         trigger=["product_name", "product_category", "standard_material_kg_per_portion"], type1=[],
         src="""SELECT business_key AS product_id,
                       attrs->>'product_name' AS product_name,
                       attrs->>'product_category' AS product_category,
                       CAST(attrs->>'standard_material_kg_per_portion' AS numeric(8,4)) AS standard_material_kg_per_portion
                FROM stg_clean.stg_master WHERE entity = 'product'"""),
    dict(table="dim_location", key="location_id", trigger=["location_name", "address", "latitude", "longitude"],
         type1=["region"],   # pemicu versi baru sesuai tabel "Data Dimensi" di dokumen (hlm. 45-46)
         src="""SELECT business_key AS location_id,
                       attrs->>'location_name' AS location_name,
                       attrs->>'address' AS address,
                       attrs->>'region' AS region,
                       CAST(attrs->>'latitude' AS numeric(9,6)) AS latitude,
                       CAST(attrs->>'longitude' AS numeric(9,6)) AS longitude
                FROM stg_clean.stg_master WHERE entity = 'location'"""),
    # dim_endpoint dimuat SETELAH dim_location karena butuh location_key
    dict(table="dim_endpoint", key="endpoint_id", trigger=["endpoint_type", "area", "location_key"],
         type1=["endpoint_name"],
         src="""SELECT e.business_key AS endpoint_id,
                       e.attrs->>'endpoint_name' AS endpoint_name,
                       e.attrs->>'endpoint_type' AS endpoint_type,
                       e.attrs->>'area' AS area,
                       l.location_key AS location_key
                FROM stg_clean.stg_master e
                JOIN dw.dim_location l ON l.location_id = e.attrs->>'location_id' AND l.is_current
                WHERE e.entity = 'endpoint'"""),
]


def build_scd2_sql(spec):
    """Kembalikan 3 pernyataan: (1) tutup versi lama yang berubah, (2) timpa atribut Type 1, (3) sisipkan versi baru."""
    t, key, trig, t1, src = spec["table"], spec["key"], spec["trigger"], spec["type1"], spec["src"]
    d_trig = ", ".join(f"d.{c}" for c in trig)
    s_trig = ", ".join(f"s.{c}" for c in trig)

    close = f"""
WITH src AS ({src})
UPDATE dw.{t} d
SET effective_end_date = GREATEST(CAST(:run_date AS date), d.effective_start_date + 1) - 1,
    is_current = FALSE
FROM src s
WHERE d.{key} = s.{key} AND d.is_current
  AND ROW({d_trig}) IS DISTINCT FROM ROW({s_trig})"""

    stmts = [close]
    if t1:
        d1 = ", ".join(f"d.{c}" for c in t1)
        s1 = ", ".join(f"s.{c}" for c in t1)
        sets = ", ".join(f"{c} = s.{c}" for c in t1)
        stmts.append(f"""
WITH src AS ({src})
UPDATE dw.{t} d SET {sets}
FROM src s
WHERE d.{key} = s.{key} AND d.is_current AND ROW({d1}) IS DISTINCT FROM ROW({s1})""")

    cols = [key] + trig + t1
    col_list = ", ".join(cols)
    sel_list = ", ".join(f"s.{c}" for c in cols)
    stmts.append(f"""
WITH src AS ({src})
INSERT INTO dw.{t} ({col_list}, effective_start_date, effective_end_date, is_current)
SELECT {sel_list},
       COALESCE((SELECT max(x.effective_end_date) + 1 FROM dw.{t} x WHERE x.{key} = s.{key}), {INITIAL_START}),
       DATE '9999-12-31', TRUE
FROM src s
WHERE NOT EXISTS (SELECT 1 FROM dw.{t} c WHERE c.{key} = s.{key} AND c.is_current)""")
    return stmts


DIM_SQL = [(spec["table"], build_scd2_sql(spec)) for spec in DIM_SPECS]

# ---------------------------------------------------------------------------------------------
# Fakta: surrogate key lookup berdasarkan tanggal transaksi (start <= tanggal <= end, TANPA is_current),
# lalu UPSERT pada kunci bisnis + date_key. Aman dijalankan ulang (idempoten).
# ---------------------------------------------------------------------------------------------
SINCE = "(CAST(:since AS date) IS NULL OR {col} >= CAST(:since AS date))"

FACT_SQL = {
    "fact_procurement": dict(
        count=f"SELECT count(*) FROM stg_clean.stg_procurement WHERE {SINCE.format(col='purchase_date')}",
        sql=f"""
INSERT INTO dw.fact_procurement
    (source_record_id, date_key, supplier_key, material_key, quantity, unit_price, total_amount, market_price)
SELECT s.source_record_id, d.date_key, sup.supplier_key, mat.material_key,
       s.quantity, s.unit_price, s.total_amount, s.market_price
FROM stg_clean.stg_procurement s
JOIN dw.dim_date d ON d.full_date = s.purchase_date
JOIN dw.dim_supplier sup ON sup.supplier_id = s.supplier_id
     AND s.purchase_date BETWEEN sup.effective_start_date AND sup.effective_end_date
JOIN dw.dim_material mat ON mat.material_id = s.material_id
     AND s.purchase_date BETWEEN mat.effective_start_date AND mat.effective_end_date
WHERE {SINCE.format(col='s.purchase_date')}
ON CONFLICT (source_record_id, date_key) DO UPDATE SET
    supplier_key = EXCLUDED.supplier_key, material_key = EXCLUDED.material_key,
    quantity = EXCLUDED.quantity, unit_price = EXCLUDED.unit_price,
    total_amount = EXCLUDED.total_amount, market_price = EXCLUDED.market_price"""),
    "fact_production": dict(
        count=f"SELECT count(*) FROM stg_clean.stg_production WHERE {SINCE.format(col='production_date')}",
        sql=f"""
INSERT INTO dw.fact_production
    (production_batch_id, date_key, product_key, quantity_planned, quantity_produced, quantity_used)
SELECT s.production_batch_id, d.date_key, p.product_key,
       s.quantity_planned, s.quantity_produced, s.quantity_used
FROM stg_clean.stg_production s
JOIN dw.dim_date d ON d.full_date = s.production_date
JOIN dw.dim_product p ON p.product_id = s.product_id
     AND s.production_date BETWEEN p.effective_start_date AND p.effective_end_date
WHERE {SINCE.format(col='s.production_date')}
ON CONFLICT (production_batch_id, date_key) DO UPDATE SET
    product_key = EXCLUDED.product_key, quantity_planned = EXCLUDED.quantity_planned,
    quantity_produced = EXCLUDED.quantity_produced, quantity_used = EXCLUDED.quantity_used"""),
    "fact_sales": dict(
        count=f"SELECT count(*) FROM stg_clean.stg_sales WHERE {SINCE.format(col='sales_date')}",
        sql=f"""
INSERT INTO dw.fact_sales
    (source_record_id, date_key, endpoint_key, quantity_sold, revenue, weather_condition)
SELECT s.source_record_id, d.date_key, e.endpoint_key, s.quantity_sold, s.revenue, s.weather_condition
FROM stg_clean.stg_sales s
JOIN dw.dim_date d ON d.full_date = s.sales_date
JOIN dw.dim_endpoint e ON e.endpoint_id = s.endpoint_id
     AND s.sales_date BETWEEN e.effective_start_date AND e.effective_end_date
WHERE {SINCE.format(col='s.sales_date')}
ON CONFLICT (source_record_id, date_key) DO UPDATE SET
    endpoint_key = EXCLUDED.endpoint_key, quantity_sold = EXCLUDED.quantity_sold,
    revenue = EXCLUDED.revenue, weather_condition = EXCLUDED.weather_condition"""),
    "fact_distribution": dict(
        count=f"SELECT count(*) FROM stg_clean.stg_distribution WHERE {SINCE.format(col='delivery_date')}",
        sql=f"""
INSERT INTO dw.fact_distribution
    (source_record_id, date_key, endpoint_key, location_key, quantity_delivered, delivery_cost,
     distance_km, estimated_duration, actual_duration)
SELECT s.source_record_id, d.date_key, e.endpoint_key, l.location_key, s.quantity_delivered,
       s.delivery_cost, s.distance_km, s.estimated_duration, s.actual_duration
FROM stg_clean.stg_distribution s
JOIN dw.dim_date d ON d.full_date = s.delivery_date
JOIN dw.dim_endpoint e ON e.endpoint_id = s.endpoint_id
     AND s.delivery_date BETWEEN e.effective_start_date AND e.effective_end_date
JOIN dw.dim_location l ON l.location_id = s.location_id
     AND s.delivery_date BETWEEN l.effective_start_date AND l.effective_end_date
WHERE {SINCE.format(col='s.delivery_date')}
ON CONFLICT (source_record_id, date_key) DO UPDATE SET
    endpoint_key = EXCLUDED.endpoint_key, location_key = EXCLUDED.location_key,
    quantity_delivered = EXCLUDED.quantity_delivered, delivery_cost = EXCLUDED.delivery_cost,
    distance_km = EXCLUDED.distance_km, estimated_duration = EXCLUDED.estimated_duration,
    actual_duration = EXCLUDED.actual_duration"""),
}
