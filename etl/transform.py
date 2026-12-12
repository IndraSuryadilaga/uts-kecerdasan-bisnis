"""TRANSFORM: stg_raw -> stg_clean. Aturan CLN / VAL / STD / ENR mengikuti tabel di bab 4 dokumen.
Fungsi transform murni Python (list of dict) agar mudah diuji; akses database ada di run_transform()."""
import csv
import json
from dataclasses import dataclass, field

from . import config
from .utils import (BadValue, clean_id, clean_text, is_blank, parse_date, parse_idr, to_float, to_int)

META_COLS = {"extracted_at", "run_id", "source_name", "_id"}

ENDPOINT_TYPE_MAP = {   # STD-04
    "gerobak sendiri": "Gerobak Sendiri", "gerobak pt": "Gerobak Sendiri",
    "gerobak milik perusahaan": "Gerobak Sendiri", "gerobak mitra": "Gerobak Mitra",
    "outlet mandiri": "Outlet Mandiri", "kantin mitra": "Toko/Kantin Mitra",
    "toko mitra": "Toko/Kantin Mitra", "toko/kantin mitra": "Toko/Kantin Mitra",
}


class Reject(Exception):
    def __init__(self, rule, reason):
        super().__init__(reason)
        self.rule, self.reason = rule, reason


class Collector:
    """Menampung baris ditolak (audit.rejected_records) dan peringatan (audit.data_quality_log)."""

    def __init__(self, run_id):
        self.run_id, self.rejects, self.dq = run_id, [], []

    def reject(self, source, table, rec_id, rule, reason, raw):
        payload = {k: v for k, v in raw.items() if k not in META_COLS}
        self.rejects.append(dict(run_id=self.run_id, source_name=source, target_table=table,
                                 source_record_id=rec_id, rule_id=rule, reason=reason,
                                 raw_payload=json.dumps(payload, ensure_ascii=False, default=str)))

    def warn(self, rule, table, rec_id, message):
        self.dq.append(dict(run_id=self.run_id, rule_id=rule, table_name=table,
                            source_record_id=rec_id, message=message))


def dedupe_latest(rows, key_fn):
    """CLN-02: pertahankan baris dengan extracted_at terbaru per kunci bisnis."""
    latest, dup = {}, 0
    for r in sorted(rows, key=lambda r: str(r.get("extracted_at"))):
        k = key_fn(r)
        dup += k in latest
        latest[k] = r
    return list(latest.values()), dup


def run_rows(rows, fn, col, source, table):
    out = []
    for r in rows:
        try:
            out.append(fn(r))
        except Reject as e:
            col.reject(source, table, r.get("_id"), e.rule, e.reason, r)
        except BadValue as e:
            col.reject(source, table, r.get("_id"), "VAL-01", str(e), r)
    return out


def prepare(rows, id_col, col, source, table):
    """CLN-01 untuk kunci bisnis + CLN-02 deduplikasi. Baris tanpa ID ditolak (CLN-03)."""
    ok = []
    for r in rows:
        rid = clean_id(r.get(id_col))
        if rid is None:
            col.reject(source, table, None, "CLN-03", f"{id_col} kosong", r)
        else:
            ok.append({**r, "_id": rid})
    ok, dup = dedupe_latest(ok, lambda r: r["_id"])
    if dup:
        col.warn("CLN-02", table, None, f"{dup} baris duplikat dari {source} dibuang (dipertahankan extracted_at terbaru)")
    return ok


def need(r, *names):
    """CLN-03: atribut numerik penting yang kosong ditolak."""
    for n in names:
        if is_blank(r.get(n)):
            raise Reject("CLN-03", f"{n} kosong")


def parse_payloads(rows, kind_col):
    out = []
    for r in rows:
        try:
            p = json.loads(r["payload"])
        except (TypeError, ValueError):
            continue
        out.append({**p, "_kind": r[kind_col], "extracted_at": r.get("extracted_at")})
    return out


# ============================================================================= EXTERNAL
def transform_external(raw_rows, col):
    """Kembalikan (baris stg_external_data, lookup food/weather/routing)."""
    items = parse_payloads(raw_rows, "dataset")
    clean, food, weather, routes = [], {}, {}, {}
    by_kind = {k: [i for i in items if i["_kind"] == k] for k in ("food_price", "weather", "routing")}

    def handle(kind, key_fn, build):
        rows = []
        for it in by_kind[kind]:
            try:
                key, attrs = key_fn(it), None
                attrs = build(it)
                rows.append({**it, "_id": key, "_attrs": attrs})
            except (Reject, BadValue, KeyError, AttributeError) as e:
                col.reject(f"api_{kind}", "stg_external_data", None, "VAL-01", f"{kind}: {e}", it)
        rows, _ = dedupe_latest(rows, lambda r: r["_id"])
        return rows

    def food_key(it):
        d = parse_date(it.get("date"))
        c = clean_text(it.get("commodity_name"))
        if d is None or c is None:
            raise Reject("VAL-01", "tanggal/komoditas tidak valid")
        return f"{c}|{d.isoformat()}"

    def food_build(it):
        price = to_float(it.get("national_consumer_price"))
        if price is None or price < 0:
            raise Reject("VAL-02", "harga kosong/negatif")
        return {"commodity_name": clean_text(it["commodity_name"]), "date": parse_date(it["date"]).isoformat(),
                "price": price}

    for r in handle("food_price", food_key, food_build):
        food[(r["_attrs"]["commodity_name"], r["_attrs"]["date"])] = r["_attrs"]["price"]
        clean.append(("food_price", r["_id"], r["_attrs"]))

    def weather_key(it):
        d, loc = parse_date(str(it.get("timestamp", ""))[:10]), clean_id(it.get("location_id"))
        if d is None or loc is None:
            raise Reject("VAL-01", "timestamp/location_id tidak valid")
        return f"{d.isoformat()}|{loc}"

    def weather_build(it):
        cond = clean_text(it.get("weather_condition"))
        if cond is None:
            raise Reject("CLN-03", "weather_condition kosong")
        d, loc = weather_key(it).split("|")
        return {"date": d, "location_id": loc, "weather_condition": cond,
                "temperature": to_float(it.get("temperature")), "rainfall": to_float(it.get("rainfall"))}

    for r in handle("weather", weather_key, weather_build):
        a = r["_attrs"]
        weather[(a["date"], a["location_id"])] = a["weather_condition"]
        clean.append(("weather", r["_id"], a))

    def route_key(it):
        loc = clean_id(it.get("location_id"))
        if loc is None:
            raise Reject("VAL-01", "location_id tidak valid")
        return loc

    def route_build(it):
        dist, dur = to_float(it.get("distance_meter")), to_float(it.get("duration_sec"))
        if dist is None or dur is None or dist < 0 or dur < 0:
            raise Reject("VAL-02", "jarak/durasi kosong atau negatif")
        dest = it.get("destination_coord") or [None, None]
        return {"location_id": route_key(it), "distance_km": round(dist / 1000, 2),
                "duration_min": int(round(dur / 60)),
                "latitude": to_float(dest[0]), "longitude": to_float(dest[1])}

    for r in handle("routing", route_key, route_build):
        routes[r["_id"]] = r["_attrs"]
        clean.append(("routing", r["_id"], r["_attrs"]))

    rows = [dict(dataset=k, natural_key=nk, attrs=a) for k, nk, a in clean]
    return rows, food, weather, routes


# ============================================================================= MASTER
MASTER_SPEC = [  # urutan penting: location sebelum endpoint
    ("supplier", "supplier_id", "master_supplier.xlsx"),
    ("material", "material_id", "tbl_materials"),
    ("product", "product_id", "tbl_products"),
    ("location", "location_id", "tbl_locations"),
    ("endpoint", "endpoint_id", "tbl_endpoints"),
]


def transform_master(raw_rows, col, run_id, commodity_map, routes):
    """CLN-01, STD-04, VAL-03 untuk 5 dimensi. Kembalikan (baris stg_master, kumpulan kunci)."""
    items = parse_payloads(raw_rows, "entity")
    out, keys = [], {k: set() for k, _, _ in MASTER_SPEC}
    endpoint_loc = {}

    for entity, key_col, source in MASTER_SPEC:
        rows = prepare([i for i in items if i["_kind"] == entity], key_col, col, source, f"dim_{entity}")

        def fn(r, entity=entity):
            if entity == "supplier":
                attrs = {"supplier_name": clean_text(r.get("supplier_name")),
                         "supplier_category": clean_text(r.get("supplier_category")),
                         "address": clean_text(r.get("address"))}
                req = "supplier_name"
            elif entity == "material":
                attrs = {"material_name": clean_text(r.get("material_name")),
                         "material_category": clean_text(r.get("material_category")),
                         "unit": (clean_text(r.get("unit")) or "kg").lower(),
                         "commodity_name": commodity_map.get(r["_id"])}
                req = "material_name"
            elif entity == "product":
                attrs = {"product_name": clean_text(r.get("product_name")),
                         "product_category": clean_text(r.get("product_category")),
                         "standard_material_kg_per_portion": to_float(r.get("standard_material_kg_per_portion"))}
                req = "product_name"
            elif entity == "location":
                lat, lon = to_float(r.get("latitude")), to_float(r.get("longitude"))
                route = routes.get(r["_id"])
                if route and route.get("latitude") is not None:   # ENR-03: koordinat dari API rute
                    lat, lon = route["latitude"], route["longitude"]
                attrs = {"location_name": clean_text(r.get("location_name")),
                         "address": clean_text(r.get("address")), "region": clean_text(r.get("region")),
                         "latitude": None if lat is None else round(lat, 6),
                         "longitude": None if lon is None else round(lon, 6)}
                req = "location_name"
            else:
                etype = ENDPOINT_TYPE_MAP.get((clean_text(r.get("endpoint_type")) or "").lower())
                if etype is None:
                    raise Reject("STD-04", f"jenis titik tidak dikenal: {r.get('endpoint_type')!r}")
                loc = clean_id(r.get("location_id"))
                if loc not in keys["location"]:
                    raise Reject("VAL-03", f"location_id {loc} tidak ada di master lokasi")
                attrs = {"endpoint_name": clean_text(r.get("endpoint_name")), "endpoint_type": etype,
                         "area": clean_text(r.get("area")), "location_id": loc}
                req = "endpoint_name"
            if attrs[req] is None:
                raise Reject("CLN-03", f"{req} kosong")
            return {"entity": entity, "business_key": r["_id"], "attrs": attrs, "run_id": run_id}

        for row in run_rows(rows, fn, col, source, f"dim_{entity}"):
            out.append(row)
            keys[entity].add(row["business_key"])
            if entity == "endpoint":
                endpoint_loc[row["business_key"]] = row["attrs"]["location_id"]
    keys["endpoint_loc"] = endpoint_loc
    return out, keys


# ============================================================================= FACTS
def transform_distribution(raw_rows, col, run_id, keys, routes):
    src = "delivery_records.xlsx"
    rows = prepare(raw_rows, "source_record_id", col, src, "fact_distribution")

    def fn(r):
        d = parse_date(r.get("delivery_date"))
        if d is None:
            raise Reject("VAL-01", f"format tanggal tidak valid: {r.get('delivery_date')!r}")
        need(r, "quantity_delivered", "delivery_cost")
        qty, cost = to_int(r["quantity_delivered"]), parse_idr(r["delivery_cost"])
        dist, est, act = to_float(r.get("distance_km")), to_int(r.get("estimated_duration")), to_int(r.get("actual_duration"))
        for name, v in [("quantity_delivered", qty), ("delivery_cost", cost), ("distance_km", dist),
                        ("estimated_duration", est), ("actual_duration", act)]:
            if v is not None and v < 0:
                raise Reject("VAL-02", f"{name} bernilai negatif")
        ep, loc = clean_id(r.get("endpoint_id")), clean_id(r.get("location_id"))
        if ep not in keys["endpoint"]:
            raise Reject("VAL-03", f"endpoint_id {ep} tidak ada di master")
        if loc not in keys["location"]:
            raise Reject("VAL-03", f"location_id {loc} tidak ada di master")
        route = routes.get(loc)                     # ENR-03
        if route:
            dist, est = route["distance_km"], route["duration_min"]
        return dict(source_record_id=r["_id"], delivery_date=d, endpoint_id=ep, location_id=loc,
                    quantity_delivered=qty, delivery_cost=cost, distance_km=dist,
                    estimated_duration=est, actual_duration=act, run_id=run_id)

    return run_rows(rows, fn, col, src, "fact_distribution")


def transform_sales(raw_rows, col, run_id, keys, weather, delivered):
    src = "daily_sales_report.xlsx"
    rows = prepare(raw_rows, "source_record_id", col, src, "fact_sales")

    def fn(r):
        d = parse_date(r.get("sales_date"))
        if d is None:
            raise Reject("VAL-01", f"format tanggal tidak valid: {r.get('sales_date')!r}")
        need(r, "quantity_sold", "revenue")
        qty, rev = to_int(r["quantity_sold"]), parse_idr(r["revenue"])
        if qty < 0 or rev < 0:
            raise Reject("VAL-02", "quantity_sold/revenue bernilai negatif")
        ep = clean_id(r.get("endpoint_id"))
        if ep not in keys["endpoint"]:
            raise Reject("VAL-03", f"endpoint_id {ep} tidak ada di master")
        sent = delivered.get((ep, d))               # VAL-05: peringatan, baris tetap dimuat
        if sent is not None and qty > sent:
            col.warn("VAL-05", "fact_sales", r["_id"],
                     f"{ep} {d}: terjual {qty} porsi > dikirim {sent} porsi, mohon dicek Data Owner")
        cond = weather.get((d.isoformat(), keys["endpoint_loc"][ep]))   # ENR-02, NULL jika tidak ada
        return dict(source_record_id=r["_id"], sales_date=d, endpoint_id=ep, quantity_sold=qty,
                    revenue=rev, weather_condition=cond, run_id=run_id)

    return run_rows(rows, fn, col, src, "fact_sales")


def transform_procurement(raw_rows, col, run_id, keys, food, commodity_map):
    src = "purchase_records.xlsx"
    rows = prepare(raw_rows, "source_record_id", col, src, "fact_procurement")

    def fn(r):
        d = parse_date(r.get("purchase_date"))      # STD-01
        if d is None:
            raise Reject("VAL-01", f"format tanggal tidak valid: {r.get('purchase_date')!r}")
        need(r, "quantity", "unit_price", "total_amount")
        qty, price, total = to_float(r["quantity"]), parse_idr(r["unit_price"]), parse_idr(r["total_amount"])
        unit = (r.get("unit") or "kg").strip().lower()   # STD-02
        if unit in ("g", "gr", "gram"):
            qty = qty / 1000
        elif unit not in ("kg", "kilogram"):
            raise Reject("VAL-01", f"satuan tidak dikenal: {unit!r}")
        qty = round(qty, 3)
        if qty < 0 or price < 0 or total < 0:
            raise Reject("VAL-02", "quantity/unit_price/total_amount bernilai negatif")
        sup, mat = clean_id(r.get("supplier_id")), clean_id(r.get("material_id"))
        if sup not in keys["supplier"]:
            raise Reject("VAL-03", f"supplier_id {sup} tidak ada di master")
        if mat not in keys["material"]:
            raise Reject("VAL-03", f"material_id {mat} tidak ada di master")
        if abs(total - qty * price) > 1:            # VAL-04, toleransi Rp1
            raise Reject("VAL-04", f"total_amount {total:.0f} != quantity x unit_price ({qty * price:.0f})")
        commodity = commodity_map.get(mat)          # ENR-01
        market = food.get((commodity, d.isoformat())) if commodity else None
        return dict(source_record_id=r["_id"], purchase_date=d, supplier_id=sup, material_id=mat,
                    quantity=qty, unit_price=price, total_amount=total, market_price=market, run_id=run_id)

    return run_rows(rows, fn, col, src, "fact_procurement")


def transform_production(raw_runs, raw_usage, col, run_id, keys):
    src = "tbl_production_runs"
    runs = prepare(raw_runs, "production_batch_id", col, src, "fact_production")
    usage_rows = []
    for u in raw_usage:
        b, m = clean_id(u.get("production_batch_id")), clean_id(u.get("material_id"))
        if b is None or m is None:
            col.reject("production_material_usage", "fact_production", b, "CLN-03", "batch/material kosong", u)
        else:
            usage_rows.append({**u, "_id": f"{b}|{m}", "_batch": b, "_material": m})
    usage_rows, dup = dedupe_latest(usage_rows, lambda r: r["_id"])
    if dup:
        col.warn("CLN-02", "fact_production", None, f"{dup} baris pemakaian bahan duplikat dibuang")

    used = {}

    def usage_fn(u):
        need(u, "quantity_used")
        q = to_float(u["quantity_used"])            # satuan bahan di OLTP sudah kg (STD-02)
        if q < 0:
            raise Reject("VAL-02", "quantity_used bernilai negatif")
        if u["_material"] not in keys["material"]:
            raise Reject("VAL-03", f"material_id {u['_material']} tidak ada di master")
        used[u["_batch"]] = used.get(u["_batch"], 0.0) + q
        return u

    run_rows(usage_rows, usage_fn, col, "production_material_usage", "fact_production")

    def fn(r):
        d = parse_date(r.get("production_date"))
        if d is None:
            raise Reject("VAL-01", f"format tanggal tidak valid: {r.get('production_date')!r}")
        need(r, "quantity_planned", "quantity_produced")
        planned, produced = to_int(r["quantity_planned"]), to_int(r["quantity_produced"])
        if planned < 0 or produced < 0:
            raise Reject("VAL-02", "quantity bernilai negatif")
        prod = clean_id(r.get("product_id"))
        if prod not in keys["product"]:
            raise Reject("VAL-03", f"product_id {prod} tidak ada di master")
        if produced > planned * 1.2:                # VAL-04
            raise Reject("VAL-04", f"quantity_produced {produced} melebihi 120% dari rencana {planned}")
        if r["_id"] not in used:
            raise Reject("CLN-03", "tidak ada data pemakaian bahan untuk batch ini")
        return dict(production_batch_id=r["_id"], production_date=d, product_id=prod,
                    quantity_planned=planned, quantity_produced=produced,
                    quantity_used=round(used[r["_id"]], 3), run_id=run_id)

    return run_rows(runs, fn, col, src, "fact_production")


# ============================================================================= ORKESTRASI
@dataclass
class TransformResult:
    tables: dict = field(default_factory=dict)
    collector: Collector = None


def load_commodity_map(path=None):
    path = path or (config.REFERENCE_DIR / "map_material_commodity.csv")
    with open(path, newline="", encoding="utf-8") as f:
        return {clean_id(r["material_id"]): clean_text(r["commodity_name"]) for r in csv.DictReader(f)
                if not is_blank(r.get("commodity_name"))}


def transform_all(raw, commodity_map, run_id):
    """raw: dict nama_tabel_raw -> list of dict. Urutan: external -> master -> distribusi -> penjualan -> pengadaan -> produksi."""
    col = Collector(run_id)
    ext_rows, food, weather, routes = transform_external(raw["raw_external_data"], col)
    master, keys = transform_master(raw["raw_master"], col, run_id, commodity_map, routes)
    dist = transform_distribution(raw["raw_distribution"], col, run_id, keys, routes)
    delivered = {}
    for r in dist:
        k = (r["endpoint_id"], r["delivery_date"])
        delivered[k] = delivered.get(k, 0) + r["quantity_delivered"]
    sales = transform_sales(raw["raw_sales"], col, run_id, keys, weather, delivered)
    proc = transform_procurement(raw["raw_procurement"], col, run_id, keys, food, commodity_map)
    prod = transform_production(raw["raw_production"], raw["raw_production_usage"], col, run_id, keys)
    for r in ext_rows:
        r["run_id"] = run_id
    tables = {"stg_master": master, "stg_procurement": proc, "stg_production": prod, "stg_sales": sales,
              "stg_distribution": dist, "stg_external_data": ext_rows}
    return TransformResult(tables=tables, collector=col)


RAW_TABLES = ["raw_procurement", "raw_sales", "raw_distribution", "raw_production",
              "raw_production_usage", "raw_master", "raw_external_data"]
CLEAN_JSON_COLS = {"stg_master": ("attrs",), "stg_external_data": ("attrs",)}


def _save_audit(conn, col):
    """Simpan reject/DQ baru saja (kunci yang sudah tercatat tidak diduplikasi saat transform diulang)."""
    from sqlalchemy import text
    from .db import insert_rows
    seen = {(r[0], r[1] or "", r[2]) for r in conn.execute(text(
        "SELECT target_table, source_record_id, rule_id FROM audit.rejected_records"))}
    new_rej, ids = [], set()
    for r in col.rejects:
        k = (r["target_table"], r["source_record_id"] or "", r["rule_id"])
        if k not in seen and (k not in ids or not r["source_record_id"]):
            new_rej.append(r)
            ids.add(k)
    insert_rows(conn, "audit.rejected_records", new_rej, json_cols=("raw_payload",))

    seen_dq = {(r[0], r[1], r[2]) for r in conn.execute(text(
        "SELECT rule_id, table_name, source_record_id FROM audit.data_quality_log WHERE source_record_id IS NOT NULL"))}
    new_dq = [r for r in col.dq if r["source_record_id"] is None
              or (r["rule_id"], r["table_name"], r["source_record_id"]) not in seen_dq]
    insert_rows(conn, "audit.data_quality_log", new_dq)
    return len(new_rej), len(new_dq)


def run_transform(run_id, engine=None):
    from sqlalchemy import text
    from .db import EtlLogger, dw_engine, insert_rows, read_rows
    engine = engine or dw_engine()
    logger = EtlLogger(engine)
    log_id = logger.start(run_id, "stg_raw -> stg_clean", "stg_clean.*")
    try:
        with engine.begin() as conn:          # satu transaksi: gagal = rollback
            raw = {t: read_rows(conn, f"SELECT * FROM stg_raw.{t}") for t in RAW_TABLES}
            res = transform_all(raw, load_commodity_map(), run_id)
            for t in res.tables:
                conn.execute(text(f"TRUNCATE stg_clean.{t}"))
            for t, rows in res.tables.items():
                insert_rows(conn, f"stg_clean.{t}", rows, json_cols=CLEAN_JSON_COLS.get(t, ()))
            n_rej, n_dq = _save_audit(conn, res.collector)
        n_raw = sum(len(v) for v in raw.values())
        n_clean = sum(len(v) for v in res.tables.values())
        logger.finish(log_id, "SUCCESS", n_raw, n_clean)
        print(f"[transform] raw={n_raw} -> clean={n_clean} | ditolak baru={n_rej} | peringatan DQ baru={n_dq}")
        for t, rows in res.tables.items():
            print(f"[transform]   stg_clean.{t:20s} {len(rows):>6} baris")
        return res
    except Exception as e:
        logger.finish(log_id, "FAILED", error=f"{type(e).__name__}: {e}")
        raise
