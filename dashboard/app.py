"""Dashboard Market-to-Cart (PT Batagor Banua Sejahtera). Jalankan dari folder proyek:
    streamlit run dashboard/app.py
"""
import os
import sys
from datetime import date

import pandas as pd
import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import charts  # noqa: E402
import data  # noqa: E402
import kpi  # noqa: E402
import style  # noqa: E402
import theme  # noqa: E402
from theme import id_num, pct, rp, rp_short  # noqa: E402

st.set_page_config(page_title="Market-to-Cart DW", page_icon=style.asset("mark.svg"), layout="wide")
MODE = theme.detect_mode(st)
T = kpi.TARGETS
st.markdown(style.css(MODE), unsafe_allow_html=True)
st.logo(style.asset(f"logo_{MODE}.svg"), icon_image=style.asset("mark.svg"), size="large")

_n = [0]


def _key(prefix):
    _n[0] += 1
    return f"{prefix}_{_n[0]}"


# ------------------------------------------------------------------ komponen kecil
def target_text(key):
    t = T[key]
    return f"target {t['op']} {id_num(t['value'], 0)}{'' if t['unit'] == '%' else ' '}{t['unit']}"


def status_line(key, value):
    s = kpi.status_of(key, value)
    icon, label = theme.ICON[s], theme.LABEL[s]
    color = {"good": "green", "bad": "red", "none": "gray"}[s]
    return f":{color}[{icon} {label}] · {target_text(key)}"


def kpi_card(col, key, value, decimals=1, unit="%", help_text=None):
    with col.container(key=_key("card")):
        label = T[key]["label"]
        shown = "-" if value is None or pd.isna(value) else f"{id_num(value, decimals)}{unit if unit == '%' else ' ' + unit}"
        st.metric(label, shown, help=help_text)
        st.markdown(status_line(key, value))


def plain_card(col, label, shown, caption=""):
    with col.container(key=_key("card")):
        st.metric(label, shown)
        if caption:
            st.caption(caption)


def chart(fig):
    with st.container(key=_key("panel")):
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})


def hero(title, subtitle):
    st.markdown(style.hero_html(title, subtitle, CHIPS), unsafe_allow_html=True)


def table_view(df, title="Lihat tabel data", **kw):
    with st.expander(title):
        st.dataframe(df, use_container_width=True, hide_index=True, **kw)


def fmt_date_range(a, b):
    return f"{a:%d %b %Y} – {b:%d %b %Y}"


# ------------------------------------------------------------------ data & filter
try:
    marts = data.load_marts()
    status = data.load_status()
except Exception as e:  # koneksi/izin
    st.error("Tidak dapat membaca data mart. Pastikan container PostgreSQL berjalan, "
             "`05_data_marts.sql` sudah dijalankan, dan `python -m etl.pipeline mart` sudah berhasil.")
    st.exception(e)
    st.stop()

dist_all, sales_all = marts["distribution"], marts["sales_endpoint"]
proc_all, prod_all = marts["procurement"], marts["production"]
all_dates = pd.concat([dist_all["tanggal"], sales_all["tanggal"], proc_all["tanggal"], prod_all["tanggal"]])
dmin, dmax = (all_dates.min(), all_dates.max()) if len(all_dates) else (date.today(), date.today())

st.sidebar.markdown("<div class='side-foot'><b>FILTER GLOBAL</b></div>", unsafe_allow_html=True)
period = st.sidebar.date_input("Periode data", value=(dmin, dmax), min_value=dmin, max_value=dmax)
if isinstance(period, (tuple, list)) and len(period) == 2:
    d0, d1 = period
else:
    d0 = d1 = period[0] if isinstance(period, (tuple, list)) else period
if st.sidebar.button("Muat ulang data", icon=":material/refresh:", use_container_width=True):
    st.cache_data.clear()
    st.rerun()


def within(df):
    return df[(df["tanggal"] >= d0) & (df["tanggal"] <= d1)]


dist, sales, proc, prod = within(dist_all), within(sales_all), within(proc_all), within(prod_all)
K = kpi.compute_kpis(dist, sales, proc, prod)

# status pipeline & kesegaran data
CHIPS = [style.icon("calendar") + fmt_date_range(d0, d1)]
if data.using_snapshot():
    CHIPS.append("Snapshot data, tanpa koneksi database")
if len(status):
    s_ = status.iloc[0]
    complete = bool(s_["is_complete"])
    refreshed = s_.get("mart_refreshed_at")
    if pd.notna(refreshed):
        CHIPS.append(f"Mart diperbarui {pd.Timestamp(refreshed):%d %b %Y %H:%M}")
    CHIPS.append(style.icon("check") + "Data lengkap" if complete else style.icon("cross") + "Data belum lengkap")
    if not complete:
        st.warning("Data belum lengkap: pemuatan fakta terakhir belum berhasil untuk keempat tabel fakta "
                   "atau mart belum di-refresh. Angka di bawah mungkin belum mutakhir.", icon=":material/warning:")
st.sidebar.markdown(f"<div class='side-foot'><b>{style.COMPANY}</b><br>{style.TAGLINE}<br>"
                    "Dokumen BI-DW-001 \u00b7 Data Warehouse &amp; BI</div>", unsafe_allow_html=True)


# ------------------------------------------------------------------ halaman
def page_exec():
    hero("Ringkasan Eksekutif", "KPI semua divisi terhadap target dokumen BI-DW-001")
    c = st.columns(4)
    plain_card(c[0], "Pendapatan", rp_short(K["revenue"]), "Total pendapatan penjualan")
    plain_card(c[1], "Gross Margin (Rp)", rp_short(K["gross_margin_rp"]), "Pendapatan - biaya bahan - biaya kirim")
    plain_card(c[2], "Titik margin ≥ 30%",
               "-" if K["endpoints_ok"] is None else f"{K['endpoints_ok']} dari {kpi.TOTAL_ENDPOINTS}",
               "-" if K["endpoints_ok_pct"] is None else f"{id_num(K['endpoints_ok_pct'], 1)}% titik memenuhi target")
    plain_card(c[3], "Produksi vs terjual",
               "-" if K["produced"] is None else f"{id_num(K['produced'])} / {id_num(K['sold'])}",
               "porsi diproduksi / porsi terjual")
    c = st.columns(4)
    kpi_card(c[0], "gross_margin", K["gross_margin"])
    kpi_card(c[1], "cost_ratio", K["cost_ratio"])
    kpi_card(c[2], "sold_delivered", K["sold_delivered"])
    kpi_card(c[3], "leftover_pct", K["leftover_pct"])

    st.subheader("Gross margin harian")
    md = kpi.margin_daily(sales)
    if len(md):
        chart(charts.line_chart(md, "tanggal", [("margin_persen", "Gross margin")], MODE, ysuffix="%",
                                target=T["gross_margin"]["value"], target_text="Target 30%"))
        table_view(md.rename(columns={"margin_persen": "Gross margin (%)"}))
    else:
        st.info("Tidak ada data penjualan pada periode ini.")

    st.subheader("Scorecard KPI")
    rows = [("Keuangan", "gross_margin"), ("Keuangan", "cost_ratio"), ("Produksi", "leftover_pct"),
            ("Produksi", "usage_eff"), ("Produksi", "plan_accuracy"), ("Distribusi", "sold_delivered"),
            ("Distribusi", "sold_delivered_mitra"), ("Distribusi", "duration_var"), ("Pengadaan", "price_gap"),
            ("Pengadaan", "above_market_share")]
    sc = []
    for div, key in rows:
        v = K.get(key)
        stt = kpi.status_of(key, v)
        t = T[key]
        sc.append({"Divisi": div, "KPI": t["label"],
                   "Nilai": "-" if v is None or pd.isna(v) else f"{id_num(v, 1)} {t['unit']}",
                   "Target": f"{t['op']} {id_num(t['value'], 0)} {t['unit']}",
                   "Status": theme.LABEL[stt]})
    st.dataframe(pd.DataFrame(sc), use_container_width=True, hide_index=True)


def page_prod():
    hero("Produksi", "Rencana, hasil produksi, dan efisiensi bahan")
    c = st.columns(3)
    kpi_card(c[0], "leftover_pct", K["leftover_pct"], help_text="(diproduksi - terjual) / diproduksi")
    kpi_card(c[1], "usage_eff", K["usage_eff"], help_text="bahan standar BOM / bahan aktual terpakai")
    kpi_card(c[2], "plan_accuracy", K["plan_accuracy"], help_text="selisih absolut rencana vs terjual per hari")
    st.subheader("Rencana, produksi, dan terjual per hari")
    pdy = kpi.production_daily(prod, dist)
    if len(pdy):
        chart(charts.line_chart(pdy, "tanggal", [("direncanakan", "Direncanakan"), ("diproduksi", "Diproduksi"),
                                                 ("terjual", "Terjual")], MODE, yfmt=",.0f", ysuffix=" porsi"))
        table_view(pdy)
    else:
        st.info("Tidak ada data produksi pada periode ini.")
    st.subheader("Efisiensi bahan per produk")
    up = kpi.usage_by_product(prod)
    if len(up):
        ok = up["efisiensi_persen"] >= T["usage_eff"]["value"]
        chart(charts.column_chart(up, "product_name", "efisiensi_persen", MODE, ok_mask=ok, ysuffix="%",
                                  target=T["usage_eff"]["value"], target_text="Target 95%", height=320))
        table_view(up)


def page_dist():
    hero("Distribusi", "Pengiriman ke 45 titik, porsi sisa, dan ketepatan waktu")
    c = st.columns(4)
    kpi_card(c[0], "sold_delivered", K["sold_delivered"])
    kpi_card(c[1], "sold_delivered_mitra", K["sold_delivered_mitra"])
    kpi_card(c[2], "duration_var", K["duration_var"], unit="menit")
    plain_card(c[3], "Biaya kirim per porsi", rp(K["cost_per_portion_delivery"]), "dipantau per bulan (tanpa target)")

    st.subheader("Porsi sisa per titik")
    mode_sel = st.radio("Tampilan", ["Satu hari", "Seluruh periode"], horizontal=True)
    if mode_sel == "Satu hari":
        default = date(2026, 1, 5) if d0 <= date(2026, 1, 5) <= d1 else d1
        day = st.date_input("Tanggal", value=default, min_value=d0, max_value=d1, key="day_pick")
        base = dist[dist["tanggal"] == day]
    else:
        base = dist
    lo = kpi.leftover_by_endpoint(base)
    thr = T["leftover_pct"]["value"]
    if len(lo):
        over = lo["sisa_persen"] > thr
        st.markdown(f":red[:material/cancel: {int(over.sum())} titik di atas batas {id_num(thr, 0)}%] · "
                    f":green[:material/check_circle: {int((~over).sum())} titik sesuai target]")
        top = lo.head(20)
        chart(charts.bar_chart_h(top[["endpoint_name", "sisa_persen"]], "sisa_persen", "endpoint_name", MODE,
                                 xsuffix="%", ok_mask=~(top["sisa_persen"] > thr), ok_label="Sesuai target",
                                 bad_label="Di atas batas sisa", target=thr, target_text="Batas 10%"))
        st.caption("Menampilkan 20 titik dengan sisa tertinggi.")
        table_view(lo.rename(columns={"endpoint_id": "ID", "endpoint_name": "Titik", "endpoint_type": "Tipe",
                                      "quantity_delivered": "Dikirim", "quantity_sold": "Terjual",
                                      "porsi_sisa": "Porsi sisa", "sisa_persen": "Sisa (%)"}),
                   "Lihat tabel lengkap")
    else:
        st.info("Tidak ada data distribusi pada pilihan ini.")

    st.subheader("Jarak vs biaya kirim per porsi")
    ep = kpi.leftover_by_endpoint(dist)
    if len(ep):
        chart(charts.scatter_chart(ep, "jarak_km", "biaya_kirim_per_porsi", MODE, "endpoint_name",
                                   xtitle="Jarak rata-rata (km)", ytitle="Biaya kirim per porsi (Rp)"))


def page_sales():
    hero("Penjualan & Titik", "Pendapatan dan gross margin per titik penjualan")
    c = st.columns(3)
    kpi_card(c[0], "gross_margin", K["gross_margin"])
    plain_card(c[1], "Titik margin ≥ 30%",
               "-" if K["endpoints_ok"] is None else f"{K['endpoints_ok']} dari {kpi.TOTAL_ENDPOINTS}")
    plain_card(c[2], "Pendapatan", rp_short(K["revenue"]))

    f1, f2 = st.columns(2)
    types = sorted(sales["endpoint_type"].dropna().unique())
    areas = sorted(sales["area"].dropna().unique())
    sel_t = f1.multiselect("Tipe titik", types, default=types)
    sel_a = f2.multiselect("Area", areas, default=areas)
    sf = sales[sales["endpoint_type"].isin(sel_t) & sales["area"].isin(sel_a)]
    me = kpi.margin_by_endpoint(sf)
    thr = T["gross_margin"]["value"]
    st.subheader("Gross margin per titik (terendah di kiri)")
    if len(me):
        below = me["margin_persen"] < thr
        st.markdown(f":red[:material/cancel: {int(below.sum())} titik di bawah {id_num(thr, 0)}%] · "
                    f":green[:material/check_circle: {int((~below).sum())} titik sesuai target]")
        chart(charts.column_chart(me, "endpoint_name", "margin_persen", MODE, ok_mask=~below,
                                  bad_label="Di bawah target", ysuffix="%", target=thr, target_text="Target 30%",
                                  hover_cols=["area"], height=400))
        table_view(me.rename(columns={"endpoint_id": "ID", "endpoint_name": "Titik", "endpoint_type": "Tipe",
                                      "area": "Area", "pendapatan": "Pendapatan", "biaya_bahan": "Biaya bahan",
                                      "biaya_kirim": "Biaya kirim", "gross_margin": "Gross margin",
                                      "margin_persen": "Margin (%)", "pendapatan_per_hari": "Pendapatan/hari",
                                      "peringkat_area": "Peringkat di area"}), "Lihat tabel lengkap")
    else:
        st.info("Tidak ada data penjualan pada pilihan ini.")

    st.subheader("Dampak cuaca terhadap penjualan")
    we = kpi.weather_effect(sf)
    if len(we):
        chart(charts.column_chart(we, "weather_condition", "rata_rata", MODE, yfmt=",.1f", ysuffix=" porsi",
                                  height=300))
        st.caption("Rata-rata porsi terjual per titik per hari menurut kondisi cuaca.")
        table_view(we)


def page_proc():
    hero("Pengadaan", "Harga beli bahan baku terhadap harga acuan pasar")
    c = st.columns(3)
    kpi_card(c[0], "price_gap", K["price_gap"], help_text="(bayar - acuan) / acuan, berbobot kuantitas")
    kpi_card(c[1], "above_market_share", K["above_market_share"],
             help_text=f"Transaksi dengan harga beli > harga acuan + {kpi.ABOVE_MARKET_TOLERANCE_PCT:.0f}%. "
                       "Atur toleransi di kpi.ABOVE_MARKET_TOLERANCE_PCT.")
    plain_card(c[2], "Biaya bahan per porsi", rp(K["cost_per_portion_material"]), "dipantau per bulan (tanpa target)")

    st.subheader("Price gap harian")
    pg = kpi.price_gap_daily(proc)
    if len(pg):
        chart(charts.line_chart(pg, "tanggal", [("price_gap_persen", "Price gap")], MODE, ysuffix="%",
                                target=T["price_gap"]["value"], target_text="Batas 10%"))
        table_view(pg)
    l, r = st.columns(2)
    with l:
        st.subheader("Price gap per pemasok")
        g = kpi.price_gap_by(proc, "supplier_name")
        if len(g):
            chart(charts.bar_chart_h(g[["supplier_name", "price_gap_persen"]], "price_gap_persen", "supplier_name",
                                     MODE, xsuffix="%", ok_mask=g["price_gap_persen"] <= T["price_gap"]["value"],
                                     bad_label="Di atas batas", target=T["price_gap"]["value"], target_text="10%"))
    with r:
        st.subheader("Belanja per pemasok")
        sp = kpi.spend_by_supplier(proc)
        if len(sp):
            chart(charts.bar_chart_h(sp, "total", "supplier_name", MODE, xfmt=",.0f"))
    st.subheader("Price gap per bahan")
    gm = kpi.price_gap_by(proc, "material_name")
    st.dataframe(gm.rename(columns={"material_name": "Bahan", "bayar": "Dibayar", "acuan": "Nilai acuan", "kg": "Kuantitas",
                                    "transaksi": "Transaksi", "price_gap_persen": "Price gap (%)",
                                    "harga_beli_rata2": "Harga beli rata-rata", "harga_acuan_rata2": "Harga acuan rata-rata"}),
                 use_container_width=True, hide_index=True)


def page_pipeline():
    hero("Pipeline Data", "Kesehatan ETL, baris ditolak, dan kualitas data")
    etl, rej, dq = data.load_audit()
    fact_rows = 0
    if len(etl):
        last = (etl[(etl["status"] == "SUCCESS") & etl["target_table"].isin(
            ["dw.fact_procurement", "dw.fact_production", "dw.fact_sales", "dw.fact_distribution"])]
                .sort_values("log_id").groupby("target_table").tail(1))
        fact_rows = last["rows_loaded"].fillna(0).sum()
    PK = kpi.pipeline_kpis(etl, rej, fact_rows)
    c = st.columns(2)
    kpi_card(c[0], "etl_success", PK["etl_success"],
             help_text=f"{PK['runs']} langkah selesai, {PK['failed']} gagal (SKIPPED tidak dihitung)")
    kpi_card(c[1], "rejected_ratio", PK["rejected_ratio"],
             help_text=f"{PK['rejected_count']} baris ditolak dari {PK['loaded_rows'] + PK['rejected_count']} baris fakta")
    if len(status):
        s = status.iloc[0]
        st.markdown((":material/check_circle: Data lengkap: keempat fakta termuat dan mart sudah di-refresh." if bool(s["is_complete"])
                     else ":material/cancel: Data belum lengkap: periksa log ETL di bawah."))
    st.subheader("Log ETL terbaru")
    if len(etl):
        st.dataframe(etl.head(100), use_container_width=True, hide_index=True)
    st.subheader("Baris ditolak per aturan")
    if len(rej):
        g = rej.groupby("rule_id", as_index=False).size().rename(columns={"size": "jumlah"}).sort_values(
            "jumlah", ascending=False)
        chart(charts.column_chart(g, "rule_id", "jumlah", MODE, yfmt=",.0f", height=280))
        table_view(rej.drop(columns=[c for c in ("raw_payload",) if c in rej.columns]), "Lihat baris yang ditolak")
    else:
        st.info("Tidak ada baris ditolak.")
    st.subheader("Catatan kualitas data")
    if len(dq):
        st.dataframe(dq.head(200), use_container_width=True, hide_index=True)


nav = st.navigation({
    "Ringkasan": [st.Page(page_exec, title="Ringkasan Eksekutif", icon=":material/space_dashboard:", url_path="ringkasan", default=True)],
    "Divisi": [
        st.Page(page_prod, title="Produksi", icon=":material/skillet:", url_path="produksi"),
        st.Page(page_dist, title="Distribusi", icon=":material/local_shipping:", url_path="distribusi"),
        st.Page(page_sales, title="Penjualan & Titik", icon=":material/storefront:", url_path="penjualan"),
        st.Page(page_proc, title="Pengadaan", icon=":material/shopping_basket:", url_path="pengadaan"),
    ],
    "Sistem": [st.Page(page_pipeline, title="Pipeline Data", icon=":material/monitor_heart:", url_path="pipeline")],
})
nav.run()
