"""Perhitungan KPI dashboard (murni pandas, tanpa Streamlit) agar mudah diuji.

Definisi KPI mengikuti tabel "Stakeholders and Data Owners" di dokumen desain (BI-DW-001).
Semua target ada di TARGETS: ubah di sini jika dokumen berubah.
"""
import pandas as pd

MITRA_TYPES = ("Gerobak Mitra", "Toko/Kantin Mitra")
TOTAL_ENDPOINTS = 45

# op: ">=" artinya makin tinggi makin baik; "<=" artinya makin rendah makin baik
TARGETS = {
    "gross_margin":      dict(op=">=", value=30.0, unit="%",     label="Gross Margin Total"),
    "cost_ratio":        dict(op="<=", value=50.0, unit="%",     label="Rasio Biaya Bahan terhadap Pendapatan"),
    "leftover_pct":      dict(op="<=", value=10.0, unit="%",     label="Porsi Sisa dari Produksi"),
    "usage_eff":         dict(op=">=", value=95.0, unit="%",     label="Material Usage Efficiency"),
    "plan_accuracy":     dict(op="<=", value=10.0, unit="%",     label="Akurasi Rencana Produksi (selisih vs terjual)"),
    "sold_delivered":    dict(op=">=", value=90.0, unit="%",     label="Rasio Terjual terhadap Dikirim"),
    "sold_delivered_mitra": dict(op=">=", value=85.0, unit="%",  label="Rasio Terjual terhadap Dikirim (mitra)"),
    "duration_var":      dict(op="<=", value=15.0, unit="menit", label="Delivery Duration Variance"),
    "price_gap":         dict(op="<=", value=10.0, unit="%",     label="Price Gap Ratio"),
    "above_market_share": dict(op="<=", value=20.0, unit="%",    label="Transaksi di atas harga acuan (> toleransi 10%)"),
    "etl_success":       dict(op=">=", value=95.0, unit="%",     label="ETL harian sukses"),
    "rejected_ratio":    dict(op="<=", value=2.0,  unit="%",     label="Rejected records"),
}
# tanpa target di dokumen: dipantau saja
MONITOR_ONLY = ("cost_per_portion_material", "cost_per_portion_delivery", "revenue", "gross_margin_rp",
                "endpoints_ok_pct")


def _div(a, b):
    return None if b in (0, None) or pd.isna(b) or pd.isna(a) else a / b


def _pct(a, b):
    r = _div(a, b)
    return None if r is None else 100.0 * r


def status_of(key, value):
    """'good' | 'bad' | 'none' (tidak ada data)."""
    if value is None or pd.isna(value):
        return "none"
    t = TARGETS[key]
    ok = value >= t["value"] if t["op"] == ">=" else value <= t["value"]
    return "good" if ok else "bad"


# ------------------------------------------------------------------ KPI utama
def compute_kpis(dist, sales, proc, prod):
    """dist/sales/proc/prod: DataFrame mart yang SUDAH difilter periode."""
    k = {}
    # --- keuangan & penjualan
    rev = sales["pendapatan"].sum()
    k["revenue"] = rev if len(sales) else None
    k["gross_margin_rp"] = sales["gross_margin"].sum() if len(sales) else None
    k["gross_margin"] = _pct(sales["gross_margin"].sum(), rev)
    k["cost_ratio"] = _pct(sales["biaya_bahan"].sum(), rev)

    ep = margin_by_endpoint(sales)
    k["endpoints_ok"] = int((ep["margin_persen"] >= TARGETS["gross_margin"]["value"]).sum()) if len(ep) else None
    k["endpoints_total"] = int(len(ep)) if len(ep) else None
    k["endpoints_ok_pct"] = _pct(k["endpoints_ok"], TOTAL_ENDPOINTS) if len(ep) else None

    # --- distribusi
    d = dist[dist["quantity_sold"].notna()]
    k["sold_delivered"] = _pct(d["quantity_sold"].sum(), d["quantity_delivered"].sum())
    dm = d[d["endpoint_type"].isin(MITRA_TYPES)]
    k["sold_delivered_mitra"] = _pct(dm["quantity_sold"].sum(), dm["quantity_delivered"].sum())
    k["duration_var"] = dist["selisih_durasi_menit"].abs().mean() if len(dist) else None
    k["cost_per_portion_delivery"] = _div(dist["biaya_kirim"].sum(), dist["quantity_delivered"].sum())

    # --- produksi
    produced, planned = prod["quantity_produced"].sum(), prod["quantity_planned"].sum()
    sold_total = d["quantity_sold"].sum()
    k["produced"], k["sold"], k["planned"] = (produced if len(prod) else None), (sold_total if len(d) else None), \
        (planned if len(prod) else None)
    k["leftover_pct"] = _pct(produced - sold_total, produced) if len(prod) and len(d) else None
    std_used = (prod["kg_per_porsi_standar"] * prod["quantity_produced"]).sum()
    k["usage_eff"] = _pct(std_used, prod["bahan_terpakai_kg"].sum())
    k["plan_accuracy"] = plan_accuracy(prod, d)
    k["cost_per_portion_material"] = _div(proc["total_amount"].sum(), produced) if len(prod) else None

    # --- pengadaan
    m = proc[proc["market_price"].notna()]
    ref = (m["quantity"] * m["market_price"]).sum()
    k["price_gap"] = _pct(m["kelebihan_bayar_vs_acuan"].sum(), ref)
    k["above_market_share"] = above_market_share(m)
    return k


# Asumsi: harga acuan adalah harga KONSUMEN nasional, sehingga hampir semua pembelian suplier sedikit di atasnya.
# Agar KPI informatif, "di atas harga acuan" dibaca sebagai melebihi acuan lebih dari ambang toleransi ini
# (sama dengan target Price Gap Ratio, 10%). Set ke 0 untuk definisi harfiah (setiap transaksi di atas acuan).
ABOVE_MARKET_TOLERANCE_PCT = 10.0


def above_market_share(m, tolerance_pct=ABOVE_MARKET_TOLERANCE_PCT):
    """Porsi transaksi yang harga belinya melebihi harga acuan + toleransi (target dokumen: <= 20% dari transaksi)."""
    if len(m) == 0:
        return None
    limit = m["market_price"] * (1 + tolerance_pct / 100.0)
    return 100.0 * float((m["unit_price"] > limit).mean())


def plan_accuracy(prod, dist_sold):
    """Selisih absolut rencana vs terjual per hari, dibagi total rencana (%)."""
    if len(prod) == 0 or len(dist_sold) == 0:
        return None
    plan = prod.groupby("tanggal")["quantity_planned"].sum()
    sold = dist_sold.groupby("tanggal")["quantity_sold"].sum()
    j = pd.concat([plan, sold], axis=1, join="inner").dropna()
    return _pct((j["quantity_planned"] - j["quantity_sold"]).abs().sum(), j["quantity_planned"].sum())


# ------------------------------------------------------------------ tabel & deret waktu
def margin_by_endpoint(sales):
    """Kebutuhan 2: gross margin per titik (jumlahkan dulu, baru bagi)."""
    if len(sales) == 0:
        return pd.DataFrame(columns=["endpoint_id", "endpoint_name", "endpoint_type", "area", "pendapatan",
                                     "biaya_bahan", "biaya_kirim", "gross_margin", "margin_persen",
                                     "pendapatan_per_hari", "peringkat_area"])
    g = (sales.groupby(["endpoint_id", "endpoint_name", "endpoint_type", "area"], as_index=False)
         .agg(pendapatan=("pendapatan", "sum"), biaya_bahan=("biaya_bahan", "sum"),
              biaya_kirim=("biaya_kirim", "sum"), gross_margin=("gross_margin", "sum"),
              hari=("tanggal", "nunique")))
    g["margin_persen"] = (100.0 * g["gross_margin"] / g["pendapatan"]).round(1)
    g["pendapatan_per_hari"] = (g["pendapatan"] / g["hari"]).round(0)
    g["peringkat_area"] = g.groupby("area")["pendapatan_per_hari"].rank(ascending=False, method="min").astype(int)
    return g.sort_values("margin_persen").reset_index(drop=True)


def leftover_by_endpoint(dist):
    """Kebutuhan 1: porsi sisa per titik pada periode terpilih."""
    d = dist[dist["quantity_sold"].notna()]
    if len(d) == 0:
        return pd.DataFrame(columns=["endpoint_id", "endpoint_name", "endpoint_type", "quantity_delivered",
                                     "quantity_sold", "porsi_sisa", "sisa_persen"])
    g = (d.groupby(["endpoint_id", "endpoint_name", "endpoint_type"], as_index=False)
         .agg(quantity_delivered=("quantity_delivered", "sum"), quantity_sold=("quantity_sold", "sum"),
              biaya_kirim=("biaya_kirim", "sum"), jarak_km=("distance_km", "mean")))
    g["porsi_sisa"] = g["quantity_delivered"] - g["quantity_sold"]
    g["sisa_persen"] = (100.0 * g["porsi_sisa"] / g["quantity_delivered"]).round(1)
    g["biaya_kirim_per_porsi"] = (g["biaya_kirim"] / g["quantity_delivered"]).round(0)
    return g.sort_values("sisa_persen", ascending=False).reset_index(drop=True)


def production_daily(prod, dist):
    """Rencana, produksi, dan terjual per hari (satu satuan: porsi)."""
    d = dist[dist["quantity_sold"].notna()]
    a = prod.groupby("tanggal", as_index=False).agg(direncanakan=("quantity_planned", "sum"),
                                                    diproduksi=("quantity_produced", "sum"))
    b = d.groupby("tanggal", as_index=False).agg(terjual=("quantity_sold", "sum"))
    return a.merge(b, on="tanggal", how="outer").sort_values("tanggal").reset_index(drop=True)


def usage_by_product(prod):
    if len(prod) == 0:
        return pd.DataFrame(columns=["product_name", "efisiensi_persen"])
    g = prod.assign(std=prod["kg_per_porsi_standar"] * prod["quantity_produced"]).groupby(
        "product_name", as_index=False).agg(std=("std", "sum"), used=("bahan_terpakai_kg", "sum"),
                                            diproduksi=("quantity_produced", "sum"),
                                            direncanakan=("quantity_planned", "sum"))
    g["efisiensi_persen"] = (100.0 * g["std"] / g["used"]).round(1)
    return g.drop(columns=["std"]).sort_values("efisiensi_persen")


def margin_daily(sales):
    g = sales.groupby("tanggal", as_index=False).agg(g=("gross_margin", "sum"), r=("pendapatan", "sum"))
    g["margin_persen"] = (100.0 * g["g"] / g["r"]).round(1)
    return g[["tanggal", "margin_persen"]]


def price_gap_by(proc, col):
    """Price gap berbobot kuantitas per pemasok / bahan (hanya baris dengan harga acuan)."""
    m = proc[proc["market_price"].notna()].copy()
    if len(m) == 0:
        return pd.DataFrame(columns=[col, "price_gap_persen"])
    m["acuan"] = m["quantity"] * m["market_price"]
    g = m.groupby(col, as_index=False).agg(bayar=("total_amount", "sum"), acuan=("acuan", "sum"),
                                           kg=("quantity", "sum"), transaksi=("quantity", "size"))
    g["price_gap_persen"] = (100.0 * (g["bayar"] - g["acuan"]) / g["acuan"]).round(1)
    g["harga_beli_rata2"] = (g["bayar"] / g["kg"]).round(0)
    g["harga_acuan_rata2"] = (g["acuan"] / g["kg"]).round(0)
    return g.sort_values("price_gap_persen", ascending=False)


def price_gap_daily(proc):
    m = proc[proc["market_price"].notna()].copy()
    if len(m) == 0:
        return pd.DataFrame(columns=["tanggal", "price_gap_persen"])
    m["acuan"] = m["quantity"] * m["market_price"]
    g = m.groupby("tanggal", as_index=False).agg(bayar=("total_amount", "sum"), acuan=("acuan", "sum"))
    g["price_gap_persen"] = (100.0 * (g["bayar"] - g["acuan"]) / g["acuan"]).round(1)
    return g[["tanggal", "price_gap_persen"]]


def spend_by_supplier(proc):
    return (proc.groupby("supplier_name", as_index=False).agg(total=("total_amount", "sum"))
            .sort_values("total", ascending=False))


def weather_effect(sales):
    """Rata-rata porsi terjual per titik-hari menurut cuaca (urut dari cerah ke hujan lebat)."""
    order = ["Cerah", "Berawan", "Hujan Ringan", "Hujan Lebat"]
    s = sales[sales["weather_condition"].notna()]
    g = s.groupby("weather_condition", as_index=False).agg(rata_rata=("quantity_sold", "mean"),
                                                           jumlah=("quantity_sold", "size"))
    g["urut"] = g["weather_condition"].map({c: i for i, c in enumerate(order)})
    return g.sort_values("urut").drop(columns="urut")


# ------------------------------------------------------------------ pipeline (schema audit)
def pipeline_kpis(etl_log, rejected, fact_loaded_rows):
    """ETL sukses = SUCCESS / (SUCCESS + FAILED) pada log 30 hari terakhir (SKIPPED tidak dihitung).
    Rejected = baris fakta ditolak / (ditolak + baris fakta termuat pada pemuatan terakhir)."""
    out = {"etl_success": None, "rejected_ratio": None, "runs": 0, "failed": 0}
    if len(etl_log):
        done = etl_log[etl_log["status"].isin(["SUCCESS", "FAILED"])]
        out["runs"], out["failed"] = int(len(done)), int((done["status"] == "FAILED").sum())
        out["etl_success"] = _pct((done["status"] == "SUCCESS").sum(), len(done))
    rej_facts = int(rejected["target_table"].str.startswith("fact_").sum()) if len(rejected) else 0
    loaded = float(fact_loaded_rows)
    out["rejected_count"], out["loaded_rows"] = rej_facts, int(loaded)
    out["rejected_ratio"] = _pct(rej_facts, rej_facts + loaded) if (rej_facts + loaded) else None
    return out
