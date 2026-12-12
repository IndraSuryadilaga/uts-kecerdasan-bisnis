#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generator data dummy - Market-to-Cart Data Warehouse (PT Batagor Banua Sejahtera)

Menghasilkan (di folder yang sama dengan script ini):
  purchase_records.xlsx, master_supplier.xlsx, daily_sales_report.xlsx
      (sheet "Gerobak" dan "Outlet dan Mitra"), delivery_records.xlsx
  external/food_price_api.json, weather_api.json, routing_api.json   (API tiruan)
  reference/map_material_commodity.csv
  + database OLTP produksi `batagor_oltp` di PostgreSQL (kecuali --no-db)

Data sengaja dibuat "kotor" dalam jumlah kecil dan tetap, supaya aturan transform
(CLN / VAL / STD / ENR) di Tahap 4 benar-benar bekerja:
  - ID huruf kecil / spasi berlebih, tanggal format dd/mm/yyyy, harga "Rp 38.000"
  - satuan gram, baris ganda, nilai kosong, suplier tidak dikenal, total salah hitung
  - porsi terjual > porsi dikirim, produksi > 120% rencana, label jenis titik tidak baku

Contoh di dokumen desain (5 Januari 2026) dibuat persis:
  PUR-20260105-003 (sup-003, 25000 gram, Rp 38.000), DLV-20260105-007 (120 porsi, Rp25.000),
  EP-007 120/112, EP-015 100/99, EP-022 60/51, EP-031 45/30 (kirim/terjual).

Pemakaian:
  pip install pandas openpyxl sqlalchemy psycopg2-binary
  python generate_dummy_data.py                 # default Januari 2026, PostgreSQL localhost:5433
  python generate_dummy_data.py --no-db         # hanya file, tanpa database
"""
import argparse
import json
import math
import random
from collections import defaultdict, namedtuple
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
EXT_DIR = BASE_DIR / "external"
REF_DIR = BASE_DIR / "reference"

PIN_DATE = date(2026, 1, 5)
KITCHEN = (-3.3186, 114.5944)          # dapur pusat, Banjarmasin
DELIVERY_RATE_PER_KM = 5000            # Rp per km -> EP-007 (5 km) = Rp25.000

# ----------------------------------------------------------------------------
# MASTER DATA
# ----------------------------------------------------------------------------
SUPPLIERS = [
    ("SUP-001", "Pasar Induk Antasari", "Sayur dan Bumbu", "Jl. Antasari, Banjarmasin Utara"),
    ("SUP-002", "CV Tani Banua", "Sayur dan Bumbu", "Jl. A. Yani Km 12, Gambut"),
    ("SUP-003", "UD Ayam Sejahtera", "Unggas", "Jl. Kuripan, Banjarmasin Timur"),
    ("SUP-004", "UD Nelayan Barito", "Ikan", "Pelabuhan Trisakti, Banjarmasin Barat"),
    ("SUP-005", "Grosir Sinar Jaya", "Sembako", "Jl. Pasar Baru, Banjarmasin Tengah"),
    ("SUP-006", "Pabrik Tahu Barokah", "Olahan Kedelai", "Jl. Kayu Tangi, Banjarmasin Utara"),
    ("SUP-007", "UD Telur Murni", "Unggas", "Jl. Sultan Adam, Banjarmasin Utara"),
]

Mat = namedtuple("Mat", "id name category price commodity suppliers")
# Urutan penting: Tapioka, Terigu (1 suplier) lalu Ayam -> Ayam selalu jadi nomor urut 3
MATERIALS = [
    Mat("MAT-001", "Tepung Tapioka", "Karbohidrat", 12000, None, ["SUP-005"]),
    Mat("MAT-002", "Tepung Terigu", "Karbohidrat", 12500, "Tepung Terigu", ["SUP-005"]),
    Mat("MAT-003", "Daging Ayam Ras", "Protein", 38000, "Daging Ayam Ras", ["SUP-003", "SUP-007"]),
    Mat("MAT-004", "Ikan Tenggiri", "Protein", 80000, None, ["SUP-004"]),
    Mat("MAT-005", "Tahu Putih", "Olahan Kedelai", 18000, None, ["SUP-006"]),
    Mat("MAT-006", "Telur Ayam Ras", "Protein", 30000, "Telur Ayam Ras", ["SUP-003", "SUP-007"]),
    Mat("MAT-007", "Kentang", "Sayuran", 17000, None, ["SUP-001", "SUP-002"]),
    Mat("MAT-008", "Kol", "Sayuran", 12000, None, ["SUP-001", "SUP-002"]),
    Mat("MAT-009", "Bawang Putih", "Bumbu", 38000, "Bawang Putih", ["SUP-001", "SUP-002"]),
    Mat("MAT-010", "Bawang Merah", "Bumbu", 40000, "Bawang Merah", ["SUP-001", "SUP-002"]),
    Mat("MAT-011", "Cabai Merah Keriting", "Bumbu", 50000, "Cabai Merah Keriting", ["SUP-001", "SUP-002"]),
    Mat("MAT-012", "Minyak Goreng", "Minyak", 20000, "Minyak Goreng Curah", ["SUP-005"]),
    Mat("MAT-013", "Kacang Tanah", "Kacang", 35000, None, ["SUP-005"]),
    Mat("MAT-014", "Gula Pasir", "Pemanis", 18000, "Gula Pasir", ["SUP-005"]),
    Mat("MAT-015", "Garam dan Bumbu Dapur", "Bumbu", 15000, None, ["SUP-005"]),
]
MAT_BY_ID = {m.id: m for m in MATERIALS}

# product_id, kode batch, nama, kategori, porsi dari total produksi harian
PRODUCTS = [
    ("PRD-001", "BTG", "Batagor", "Gorengan", 0.45),
    ("PRD-002", "SMY", "Siomay", "Kukusan", 0.30),
    ("PRD-003", "THI", "Tahu Isi", "Gorengan", 0.20),
    ("PRD-004", "BKC", "Bumbu Kacang Kemasan", "Bumbu Kemasan", 0.05),
]

# Bill of Materials: kg bahan per 1 porsi
BOM = {
    "BTG": {"MAT-001": 0.040, "MAT-004": 0.035, "MAT-005": 0.020, "MAT-006": 0.010, "MAT-009": 0.004,
            "MAT-012": 0.025, "MAT-015": 0.003, "MAT-013": 0.020, "MAT-014": 0.005, "MAT-011": 0.005},
    "SMY": {"MAT-004": 0.030, "MAT-003": 0.015, "MAT-001": 0.030, "MAT-002": 0.010, "MAT-005": 0.020,
            "MAT-007": 0.025, "MAT-008": 0.020, "MAT-006": 0.010, "MAT-009": 0.004, "MAT-013": 0.020,
            "MAT-015": 0.003, "MAT-014": 0.005, "MAT-011": 0.004},
    "THI": {"MAT-005": 0.060, "MAT-008": 0.020, "MAT-003": 0.020, "MAT-002": 0.025, "MAT-012": 0.030,
            "MAT-009": 0.004, "MAT-015": 0.003, "MAT-013": 0.015, "MAT-014": 0.004, "MAT-011": 0.004,
            "MAT-006": 0.008},
    "BKC": {"MAT-013": 0.100, "MAT-014": 0.020, "MAT-011": 0.010, "MAT-009": 0.005, "MAT-015": 0.003,
            "MAT-010": 0.010, "MAT-012": 0.010},
}

# ----------------------------------------------------------------------------
# TITIK PENJUALAN (45 endpoint)
# ----------------------------------------------------------------------------
GS_NAMES = ["Gerobak Pasar Baru", "Gerobak Antasari", "Gerobak Veteran", "Gerobak Lambung Mangkurat",
            "Gerobak Kayu Tangi", "Gerobak Sungai Andai", "Gerobak Pasar Lama", "Gerobak A. Yani Km 4",
            "Gerobak Pangeran", "Gerobak Kampus ULM", "Gerobak Alalak", "Gerobak Banua Anyar",
            "Gerobak Teluk Dalam", "Gerobak Sultan Adam"]
KM_NAMES = ["Kantin Mitra X", "Kantin Mitra Y", "Kantin Mitra Z",
            "Kantin Kampus Mitra 1", "Kantin Sekolah Mitra 2", "Kantin Kantor Mitra 3"]

# tipe, id awal, id akhir, demand/hari (lo,hi), rasio kirim/demand (lo,hi), jarak km (lo,hi), harga/porsi (Rp)
# harga mitra = setoran ke perusahaan, bukan harga jual ke konsumen
TYPE_SPECS = [
    ("Gerobak Sendiri", 1, 14, (85, 130), (1.04, 1.10), (3, 9), 15000),
    ("Outlet Mandiri", 15, 20, (90, 125), (1.02, 1.08), (4, 10), 15000),
    ("Gerobak Mitra", 21, 30, (40, 70), (1.10, 1.25), (6, 15), 13000),
    ("Kantin Mitra", 31, 36, (30, 48), (1.20, 1.45), (8, 22), 12000),
    ("Toko Mitra", 37, 45, (20, 40), (1.10, 1.30), (8, 18), 12500),
]
# titik contoh dari dokumen: base demand, rasio kirim, jarak
PINNED_EP = {
    "EP-007": dict(base=112, over=1.07, dist=5.0),
    "EP-015": dict(base=100, over=1.02, dist=8.0),
    "EP-022": dict(base=55, over=1.18, dist=12.0),
    "EP-031": dict(base=31, over=1.45, dist=20.0),
}
PIN_VALUES = {"EP-007": (120, 112), "EP-015": (100, 99), "EP-022": (60, 51), "EP-031": (45, 30)}  # kirim, terjual
RAW_TYPE_LABEL = {"EP-002": "Gerobak PT", "EP-004": "gerobak milik perusahaan", "EP-009": "Gerobak Sendiri "}

AREAS_BY_DIST = [
    (6, ["Banjarmasin Tengah", "Banjarmasin Barat"]),
    (10, ["Banjarmasin Utara", "Banjarmasin Timur", "Banjarmasin Selatan"]),
    (16, ["Banjarbaru", "Landasan Ulin", "Gambut"]),
    (99, ["Martapura", "Banjarbaru", "Gambut"]),
]
REGION_BY_AREA = {
    "Banjarmasin Tengah": "Kota Banjarmasin", "Banjarmasin Barat": "Kota Banjarmasin",
    "Banjarmasin Utara": "Kota Banjarmasin", "Banjarmasin Timur": "Kota Banjarmasin",
    "Banjarmasin Selatan": "Kota Banjarmasin", "Banjarbaru": "Kota Banjarbaru",
    "Landasan Ulin": "Kota Banjarbaru", "Gambut": "Kabupaten Banjar", "Martapura": "Kabupaten Banjar",
}
STREETS = ["Jl. A. Yani", "Jl. Veteran", "Jl. Lambung Mangkurat", "Jl. Kayu Tangi", "Jl. Sultan Adam",
           "Jl. Pangeran Antasari", "Jl. S. Parman", "Jl. Brigjen H. Hasan Basri", "Jl. Gubernur Syarkawi"]

# ----------------------------------------------------------------------------
# CUACA
# ----------------------------------------------------------------------------
COND = ["Cerah", "Berawan", "Hujan Ringan", "Hujan Lebat"]
COND_PROB = [0.25, 0.30, 0.30, 0.15]            # Januari = musim hujan
SALES_FACTOR = {"Cerah": 1.00, "Berawan": 0.97, "Hujan Ringan": 0.92, "Hujan Lebat": 0.80}
DELAY_MIN = {"Cerah": 0, "Berawan": 0, "Hujan Ringan": 3, "Hujan Lebat": 8}
TEMP = {"Cerah": 32.0, "Berawan": 30.0, "Hujan Ringan": 27.0, "Hujan Lebat": 25.0}


def round5(x):
    return max(5, int(5 * round(x / 5)))


def idr(n):
    return "Rp " + f"{int(round(n)):,}".replace(",", ".")


def idr_plain(n):
    return f"{int(round(n)):,}".replace(",", ".")


# ----------------------------------------------------------------------------
# BANGUN DATA
# ----------------------------------------------------------------------------
def build_endpoints_and_locations(rng):
    endpoints, locations = [], []
    locations.append(dict(location_id="LOC-000", location_name="Dapur Pusat Banjarmasin",
                          address="Jl. Hasan Basri No. 10, Banjarmasin Utara", region="Kota Banjarmasin",
                          latitude=KITCHEN[0], longitude=KITCHEN[1]))
    for typ, a, b, dem, over, dist, price in TYPE_SPECS:
        for n in range(a, b + 1):
            ep_id, loc_id = f"EP-{n:03d}", f"LOC-{n:03d}"
            if typ == "Gerobak Sendiri":
                name = GS_NAMES[n - a]
            elif typ == "Outlet Mandiri":
                name = f"Outlet Mandiri {chr(ord('A') + n - a)}"
            elif typ == "Gerobak Mitra":
                name = f"Gerobak Mitra {chr(ord('A') + n - a)}"
            elif typ == "Kantin Mitra":
                name = KM_NAMES[n - a]
            else:
                name = f"Toko Mitra {n - a + 1}"
            pin = PINNED_EP.get(ep_id)
            base = pin["base"] if pin else rng.randint(*dem)
            ov = pin["over"] if pin else round(rng.uniform(*over), 3)
            d_km = pin["dist"] if pin else round(rng.uniform(*dist), 1)
            area = rng.choice(next(v for lim, v in AREAS_BY_DIST if d_km < lim))
            bearing = rng.uniform(0, 2 * math.pi)
            lat = KITCHEN[0] + d_km * math.cos(bearing) / 111.0
            lon = KITCHEN[1] + d_km * math.sin(bearing) / (111.0 * math.cos(math.radians(lat)))
            endpoints.append(dict(id=ep_id, num=n, name=name, type=typ, area=area, loc=loc_id,
                                  base=base, over=ov, dist=d_km, price=price,
                                  est_min=round(d_km * 2.4)))
            locations.append(dict(location_id=loc_id, location_name=f"Lokasi {name}",
                                  address=f"{rng.choice(STREETS)} No. {rng.randint(1, 120)}, {area}",
                                  region=REGION_BY_AREA[area],
                                  latitude=round(lat, 6), longitude=round(lon, 6)))
    return endpoints, locations


def build_weather(rng, days, endpoints):
    city = {d: rng.choices(COND, COND_PROB)[0] for d in days}
    if PIN_DATE in city:
        city[PIN_DATE] = "Berawan"
    loc_w = {}
    for d in days:
        for ep in endpoints:
            c = city[d] if rng.random() < 0.8 else rng.choices(COND, COND_PROB)[0]
            if d == PIN_DATE and ep["id"] in PIN_VALUES:
                c = "Berawan"
            loc_w[(d, ep["loc"])] = c
    return loc_w


def build_market_prices(rng, days):
    """Harga acuan nasional per komoditas per hari (random walk), lalu harga bahan non-komoditas."""
    market, nonc = {}, {}
    for m in MATERIALS:
        p = m.price / 1.07 if m.commodity else m.price
        for d in days:
            p *= 1 + rng.gauss(0, 0.008)
            if m.commodity:
                market[(m.commodity, d)] = int(round(p / 50) * 50)
            else:
                nonc[(m.id, d)] = p
    if PIN_DATE in days:
        market[("Daging Ayam Ras", PIN_DATE)] = 35000
    return market, nonc


def generate(args):
    rng = random.Random(args.seed)
    start, end = date.fromisoformat(args.start), date.fromisoformat(args.end)
    days = [start + timedelta(i) for i in range((end - start).days + 1)]

    endpoints, locations = build_endpoints_and_locations(rng)
    loc_w = build_weather(rng, days, endpoints)
    market, nonc = build_market_prices(rng, days)

    sales, deliveries = [], []          # bersih (sebelum noise)
    prod_runs, prod_usage = [], []
    purchases = []
    daily_produced = defaultdict(int)

    for d in days:
        dow = 1.12 if d.weekday() >= 5 else 1.0
        day_delivered = 0
        # ---- penjualan & pengiriman per titik
        for ep in endpoints:
            cond = loc_w[(d, ep["loc"])]
            delivered = round5(ep["base"] * ep["over"] * rng.uniform(0.97, 1.03))
            sold = min(delivered, max(0, round(ep["base"] * SALES_FACTOR[cond] * dow * rng.gauss(1, 0.05))))
            if d == PIN_DATE and ep["id"] in PIN_VALUES:
                delivered, sold = PIN_VALUES[ep["id"]]
            est = ep["est_min"]
            actual = max(5, est + round(rng.gauss(1, 4)) + DELAY_MIN[cond])
            cost = int(round(ep["dist"] * DELIVERY_RATE_PER_KM / 500) * 500)
            sid = f"{d:%Y%m%d}-{ep['num']:03d}"
            deliveries.append(dict(source_record_id=f"DLV-{sid}", date=d, endpoint_id=ep["id"],
                                   location_id=ep["loc"], quantity_delivered=delivered,
                                   distance_km=ep["dist"], delivery_cost=cost,
                                   estimated_duration=est, actual_duration=actual))
            sales.append(dict(source_record_id=f"SLS-{sid}", date=d, endpoint_id=ep["id"],
                              quantity_sold=sold, revenue=sold * ep["price"], delivered=delivered,
                              etype=ep["type"], price=ep["price"]))
            day_delivered += delivered

        # ---- produksi per produk (mengikuti total kiriman hari itu)
        usage_day = defaultdict(float)
        for pid, code, pname, pcat, share in PRODUCTS:
            produced = round(day_delivered * share * rng.uniform(1.00, 1.04))
            planned = round(produced * rng.uniform(0.97, 1.08))
            batch = f"BTH-{d:%Y%m%d}-{code}"
            upd = datetime(d.year, d.month, d.day, 20, 0) + timedelta(minutes=rng.randint(0, 120))
            prod_runs.append(dict(production_batch_id=batch, production_date=d, product_id=pid,
                                  quantity_planned=planned, quantity_produced=produced, updated_at=upd))
            daily_produced[d] += produced
            for mid, kg in BOM[code].items():
                used = round(kg * produced * rng.uniform(0.98, 1.07), 3)
                usage_day[mid] += used
                prod_usage.append(dict(production_batch_id=batch, material_id=mid,
                                       quantity_used=used, updated_at=upd))

        # ---- pengadaan harian (beli = pemakaian + buffer 4-14%)
        seq = 0
        for m in MATERIALS:
            need = usage_day.get(m.id, 0)
            if need <= 0:
                continue
            buy = need * rng.uniform(1.04, 1.14)
            sups = list(m.suppliers)
            rng.shuffle(sups)
            if m.id == "MAT-003" and d == PIN_DATE:
                sups = ["SUP-003", "SUP-007"]
            two = len(sups) > 1 and (m.id == "MAT-003" or rng.random() < 0.7)
            if two:
                f = rng.uniform(0.4, 0.7)
                parts = [(sups[0], buy * f), (sups[1], buy * (1 - f))]
            else:
                parts = [(sups[0], buy)]
            for i, (sup, q) in enumerate(parts):
                seq += 1
                if m.commodity:
                    price = market[(m.commodity, d)] * rng.uniform(1.00, 1.13)
                else:
                    price = nonc[(m.id, d)] * rng.uniform(0.98, 1.04)
                price = int(round(price / 500) * 500)
                qty = round(q, 2)
                pin = False
                if m.id == "MAT-003" and d == PIN_DATE:
                    if i == 0:
                        qty, price, pin = 25.0, 38000, True
                    else:
                        qty = round(max(buy - 25.0, 3.0), 2)
                purchases.append(dict(id=f"PUR-{d:%Y%m%d}-{seq:03d}", date=d, supplier=sup,
                                      material=m.id, qty=qty, price=price,
                                      total=int(round(qty * price)), pin=pin))
    return dict(days=days, endpoints=endpoints, locations=locations, loc_w=loc_w, market=market,
                sales=sales, deliveries=deliveries, prod_runs=prod_runs, prod_usage=prod_usage,
                purchases=purchases, daily_produced=daily_produced, rng=rng)


# ----------------------------------------------------------------------------
# NOISE + FORMAT "MENTAH" UNTUK EXCEL
# ----------------------------------------------------------------------------
def raw_purchase(r, rng):
    pin = r["pin"]
    gram = pin or rng.random() < 0.08
    price_str = pin or rng.random() < 0.25
    total_str = pin or rng.random() < 0.25
    lower = pin or rng.random() < 0.10
    return {
        "source_record_id": r["id"],
        "purchase_date": r["date"].strftime("%d/%m/%Y"),
        "supplier_id": r["supplier"].lower() if lower else r["supplier"],
        "material_id": r["material"],
        "quantity": int(round(r["qty"] * 1000)) if gram else r["qty"],
        "unit": "gram" if gram else "kg",
        "unit_price": idr(r["price"]) if price_str else r["price"],
        "total_amount": idr_plain(r["total"]) if total_str else r["total"],
    }


def build_purchase_raw(g, noise):
    rng = g["rng"]
    rows = [raw_purchase(r, rng) for r in g["purchases"]]
    eligible = [i for i, r in enumerate(g["purchases"]) if not r["pin"]]
    pick = rng.sample(eligible, 12)
    for i in pick[0:4]:
        rows[i]["quantity"] = None                      # CLN-03 -> rejected
    for i in pick[4:7]:
        rows[i]["supplier_id"] = "SUP-099"              # VAL-03 -> rejected
    for i in pick[7:10]:
        base = g["purchases"][i]["total"]
        rows[i]["total_amount"] = int(round(base * 1.10))   # VAL-04 -> rejected
    for i in pick[10:12]:
        rows.append(dict(rows[i]))                      # CLN-02 duplikat
    noise["purchase"] = dict(qty_kosong=4, suplier_tidak_dikenal=3, total_salah=3, duplikat=2)
    return rows


def build_sales_raw(g, noise):
    rng = g["rng"]
    rows = [dict(source_record_id=s["source_record_id"], sales_date=s["date"], endpoint_id=s["endpoint_id"],
                 quantity_sold=s["quantity_sold"], revenue=s["revenue"], _type=s["etype"],
                 _delivered=s["delivered"], _price=s["price"]) for s in g["sales"]]
    eligible = [i for i, s in enumerate(g["sales"]) if s["date"] != PIN_DATE]
    pick = rng.sample(eligible, 10)
    for i in pick[0:3]:                                 # VAL-05: terjual > dikirim (peringatan)
        rows[i]["quantity_sold"] = rows[i]["_delivered"] + rng.randint(3, 8)
        rows[i]["revenue"] = rows[i]["quantity_sold"] * rows[i]["_price"]
    for i in pick[3:5]:
        rows[i]["revenue"] = None                       # CLN-03 -> rejected
    for i in pick[5:8]:
        rows[i]["endpoint_id"] = f" {rows[i]['endpoint_id'].lower()} "   # CLN-01
    for i in pick[8:10]:
        rows.append(dict(rows[i]))                      # CLN-02 duplikat
    noise["sales"] = dict(terjual_lebih_dari_kirim=3, revenue_kosong=2, id_tidak_rapi=3, duplikat=2)
    return rows


def build_delivery_raw(g, noise):
    rng = g["rng"]
    rows = []
    for r in g["deliveries"]:
        rows.append(dict(source_record_id=r["source_record_id"],
                         delivery_date=r["date"].strftime("%Y-%m-%d"), endpoint_id=r["endpoint_id"],
                         location_id=r["location_id"], quantity_delivered=r["quantity_delivered"],
                         distance_km=r["distance_km"], delivery_cost=r["delivery_cost"],
                         estimated_duration=r["estimated_duration"], actual_duration=r["actual_duration"]))
    eligible = [i for i, r in enumerate(g["deliveries"])
                if date(2026, 1, 3) > r["date"] or r["date"] > date(2026, 1, 5)]
    pick = rng.sample(eligible, 3)
    for i in pick[0:2]:
        rows[i]["endpoint_id"] = f"  {rows[i]['endpoint_id'].lower()}"   # CLN-01
    rows.append(dict(rows[pick[2]]))                                     # CLN-02 duplikat
    noise["delivery"] = dict(id_tidak_rapi=2, duplikat=1)
    return rows


# ----------------------------------------------------------------------------
# FILE OUTPUT
# ----------------------------------------------------------------------------
def write_excel_files(g, noise):
    pur = pd.DataFrame(build_purchase_raw(g, noise))
    pur.to_excel(BASE_DIR / "purchase_records.xlsx", index=False)

    pd.DataFrame(SUPPLIERS, columns=["supplier_id", "supplier_name", "supplier_category", "address"]) \
        .to_excel(BASE_DIR / "master_supplier.xlsx", index=False)

    sal = pd.DataFrame(build_sales_raw(g, noise))
    cols = ["source_record_id", "sales_date", "endpoint_id", "quantity_sold", "revenue"]
    with pd.ExcelWriter(BASE_DIR / "daily_sales_report.xlsx") as xw:
        sal[sal["_type"] == "Gerobak Sendiri"][cols].to_excel(xw, sheet_name="Gerobak", index=False)
        sal[sal["_type"] != "Gerobak Sendiri"][cols].to_excel(xw, sheet_name="Outlet dan Mitra", index=False)

    pd.DataFrame(build_delivery_raw(g, noise)).to_excel(BASE_DIR / "delivery_records.xlsx",
                                                        sheet_name="Pengiriman", index=False)
    return len(pur), len(sal)


def write_external_files(g):
    EXT_DIR.mkdir(exist_ok=True)
    REF_DIR.mkdir(exist_ok=True)
    now = datetime.now().isoformat(timespec="seconds")

    food = [dict(commodity_name=c, date=d.isoformat(), national_consumer_price=p, unit="kg")
            for (c, d), p in sorted(g["market"].items(), key=lambda kv: (kv[0][0], kv[0][1]))]
    (EXT_DIR / "food_price_api.json").write_text(json.dumps(
        {"source": "MOCK - Panel Harga Badan Pangan Nasional", "generated_at": now, "data": food},
        ensure_ascii=False, indent=1), encoding="utf-8")

    loc_by_id = {l["location_id"]: l for l in g["locations"]}
    weather = []
    for d in g["days"]:
        for ep in g["endpoints"]:
            c = g["loc_w"][(d, ep["loc"])]
            rain = 0.0 if c in ("Cerah", "Berawan") else (
                round(g["rng"].uniform(1, 10), 1) if c == "Hujan Ringan" else round(g["rng"].uniform(15, 60), 1))
            L = loc_by_id[ep["loc"]]
            weather.append(dict(timestamp=f"{d.isoformat()}T12:00:00+08:00", location_id=ep["loc"],
                                location_coord=[L["latitude"], L["longitude"]], weather_condition=c,
                                temperature=round(TEMP[c] + g["rng"].gauss(0, 1.0), 1), rainfall=rain))
    (EXT_DIR / "weather_api.json").write_text(json.dumps(
        {"source": "MOCK - OpenWeatherMap / BMKG", "generated_at": now, "data": weather},
        ensure_ascii=False, indent=1), encoding="utf-8")

    routes = [dict(location_id=ep["loc"], origin_coord=list(KITCHEN),
                   destination_coord=[loc_by_id[ep["loc"]]["latitude"], loc_by_id[ep["loc"]]["longitude"]],
                   distance_meter=int(ep["dist"] * 1000), duration_sec=int(ep["est_min"] * 60))
              for ep in g["endpoints"]]
    (EXT_DIR / "routing_api.json").write_text(json.dumps(
        {"source": "MOCK - OSRM / OpenStreetMap", "generated_at": now, "data": routes},
        ensure_ascii=False, indent=1), encoding="utf-8")

    pd.DataFrame([(m.id, m.commodity) for m in MATERIALS if m.commodity],
                 columns=["material_id", "commodity_name"]).to_csv(
        REF_DIR / "map_material_commodity.csv", index=False)


# ----------------------------------------------------------------------------
# DATABASE OLTP PRODUKSI
# ----------------------------------------------------------------------------
OLTP_DDL = [
    """CREATE TABLE tbl_products (
        product_id TEXT PRIMARY KEY, product_name TEXT NOT NULL, product_category TEXT,
        standard_material_kg_per_portion NUMERIC(8,4))""",
    """CREATE TABLE tbl_materials (
        material_id TEXT PRIMARY KEY, material_name TEXT NOT NULL, material_category TEXT,
        unit TEXT NOT NULL DEFAULT 'kg')""",
    """CREATE TABLE tbl_locations (
        location_id TEXT PRIMARY KEY, location_name TEXT NOT NULL, address TEXT, region TEXT,
        latitude NUMERIC(9,6), longitude NUMERIC(9,6))""",
    """CREATE TABLE tbl_endpoints (
        endpoint_id TEXT PRIMARY KEY, endpoint_name TEXT NOT NULL, endpoint_type TEXT,
        area TEXT, location_id TEXT REFERENCES tbl_locations(location_id))""",
    """CREATE TABLE tbl_production_runs (
        production_batch_id TEXT PRIMARY KEY, production_date DATE NOT NULL,
        product_id TEXT NOT NULL REFERENCES tbl_products(product_id),
        quantity_planned INTEGER, quantity_produced INTEGER, updated_at TIMESTAMP NOT NULL)""",
    """CREATE TABLE production_material_usage (
        production_batch_id TEXT NOT NULL REFERENCES tbl_production_runs(production_batch_id),
        material_id TEXT NOT NULL REFERENCES tbl_materials(material_id),
        quantity_used NUMERIC(12,3), updated_at TIMESTAMP NOT NULL,
        PRIMARY KEY (production_batch_id, material_id))""",
    "CREATE INDEX ix_runs_updated ON tbl_production_runs (updated_at)",
    "CREATE INDEX ix_usage_updated ON production_material_usage (updated_at)",
]


def load_oltp(args, g):
    from sqlalchemy import create_engine, text
    url = f"postgresql+psycopg2://{args.pg_user}:{args.pg_password}@{args.pg_host}:{args.pg_port}"
    admin = create_engine(f"{url}/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text("DROP DATABASE IF EXISTS batagor_oltp WITH (FORCE)"))
        c.execute(text("CREATE DATABASE batagor_oltp"))
    eng = create_engine(f"{url}/batagor_oltp")
    with eng.begin() as c:
        for stmt in OLTP_DDL:
            c.execute(text(stmt))

    bom_total = {code: round(sum(b.values()), 4) for code, b in BOM.items()}
    products = pd.DataFrame([(p[0], p[2], p[3], bom_total[p[1]]) for p in PRODUCTS],
                            columns=["product_id", "product_name", "product_category",
                                     "standard_material_kg_per_portion"])
    materials = pd.DataFrame([(m.id, m.name, m.category, "kg") for m in MATERIALS],
                             columns=["material_id", "material_name", "material_category", "unit"])
    locations = pd.DataFrame(g["locations"])
    endpoints = pd.DataFrame([dict(endpoint_id=e["id"], endpoint_name=e["name"],
                                   endpoint_type=RAW_TYPE_LABEL.get(e["id"], e["type"]),
                                   area=e["area"], location_id=e["loc"]) for e in g["endpoints"]])
    runs = pd.DataFrame(g["prod_runs"])
    usage = pd.DataFrame(g["prod_usage"])

    for name, df in [("tbl_products", products), ("tbl_materials", materials),
                     ("tbl_locations", locations), ("tbl_endpoints", endpoints),
                     ("tbl_production_runs", runs), ("production_material_usage", usage)]:
        df.to_sql(name, eng, if_exists="append", index=False, method="multi", chunksize=500)

    with eng.begin() as c:
        c.execute(text("GRANT CONNECT ON DATABASE batagor_oltp TO etl_role"))
        c.execute(text("GRANT USAGE ON SCHEMA public TO etl_role"))
        c.execute(text("GRANT SELECT ON ALL TABLES IN SCHEMA public TO etl_role"))
    return {n: len(d) for n, d in [("tbl_products", products), ("tbl_materials", materials),
                                   ("tbl_locations", locations), ("tbl_endpoints", endpoints),
                                   ("tbl_production_runs", runs), ("production_material_usage", usage)]}


# ----------------------------------------------------------------------------
# RINGKASAN (rumus sama dengan query "Kebutuhan 2" di dokumen, dihitung dari data bersih)
# ----------------------------------------------------------------------------
def summary(g):
    proc = defaultdict(float)
    for r in g["purchases"]:
        proc[r["date"]] += r["total"]
    bp = {d: proc[d] / g["daily_produced"][d] for d in g["days"] if g["daily_produced"][d]}
    cost = {(r["date"], r["endpoint_id"]): r["delivery_cost"] for r in g["deliveries"]}
    agg = defaultdict(lambda: [0, 0, 0.0, 0, 0])   # rev, bahan, kirim, sold, delivered
    for s in g["sales"]:
        a = agg[s["endpoint_id"]]
        a[0] += s["revenue"]
        a[1] += s["quantity_sold"] * bp[s["date"]]
        a[2] += cost[(s["date"], s["endpoint_id"])]
        a[3] += s["quantity_sold"]
        a[4] += s["delivered"]
    names = {e["id"]: e["name"] for e in g["endpoints"]}
    out, below = [], 0
    for ep, (rev, bahan, kirim, sold, dlv) in agg.items():
        m = 100.0 * (rev - bahan - kirim) / rev if rev else 0
        below += m < 30
        out.append((ep, names[ep], rev, bahan, kirim, m, 100.0 * (dlv - sold) / dlv))
    return bp, out, below


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", default="2026-01-01")
    ap.add_argument("--end", default="2026-01-31")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--no-db", action="store_true", help="lewati pembuatan database OLTP")
    ap.add_argument("--pg-host", default="localhost")
    ap.add_argument("--pg-port", default="5433")
    ap.add_argument("--pg-user", default="postgres")
    ap.add_argument("--pg_password", "--pg-password", dest="pg_password", default="postgres_admin_pass")
    args = ap.parse_args()

    g = generate(args)
    noise = {}
    n_pur, n_sal = write_excel_files(g, noise)
    write_external_files(g)

    # noise OLTP: 1 batch produksi > 120% rencana (VAL-04 -> rejected)
    target = date(2026, 1, 20)
    if target in g["days"]:
        for r in g["prod_runs"]:
            if r["production_date"] == target and r["product_id"] == "PRD-004":
                r["quantity_produced"] = round(r["quantity_planned"] * 1.4)
        noise["oltp"] = dict(produksi_lebih_120_persen_rencana=1, label_jenis_titik_tidak_baku=len(RAW_TYPE_LABEL))

    db_info = None
    if not args.no_db:
        db_info = load_oltp(args, g)

    bp, rows, below = summary(g)
    print("=" * 70)
    print(f"Periode            : {g['days'][0]} s/d {g['days'][-1]} ({len(g['days'])} hari), seed={args.seed}")
    print(f"purchase_records   : {n_pur} baris | daily_sales_report: {n_sal} baris | "
          f"delivery_records: {len(g['deliveries']) + 1} baris")
    print(f"produksi (OLTP)    : {len(g['prod_runs'])} batch, {len(g['prod_usage'])} baris pemakaian bahan")
    if db_info:
        print("Database batagor_oltp:", ", ".join(f"{k}={v}" for k, v in db_info.items()))
    else:
        print("Database batagor_oltp: DILEWATI (--no-db)")
    print("Noise sengaja     :", noise)
    print(f"Biaya bahan/porsi  : rata-rata Rp{sum(bp.values()) / len(bp):,.0f}".replace(",", "."))
    print(f"Titik margin < 30% : {below} dari {len(rows)} titik (target dokumen: >= 30%)")
    print("-" * 70)
    print(f"{'ID':7}{'Titik':24}{'Pendapatan':>13}{'Bahan':>12}{'Kirim':>11}{'Margin%':>9}{'Sisa%':>7}")
    for ep, name, rev, bahan, kirim, m, left in sorted(rows):
        if ep in PIN_VALUES:
            print(f"{ep:7}{name:24}{rev:>13,.0f}{bahan:>12,.0f}{kirim:>11,.0f}{m:>9.1f}{left:>7.1f}"
                  .replace(",", "."))
    print("=" * 70)


if __name__ == "__main__":
    main()
