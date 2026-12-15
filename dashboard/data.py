"""Pemuat data: hanya SELECT dari schema mart dan audit (hak akses analyst_role).
Tanpa database, data dibaca dari snapshot di dashboard/snapshot/ (dibuat oleh export_snapshot.py)."""
import pandas as pd
import streamlit as st
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

import config


@st.cache_resource
def engine():
    return create_engine(config.DB_URL, pool_pre_ping=True, connect_args={"connect_timeout": 5})


def _q(sql):
    with engine().connect() as conn:
        return pd.read_sql_query(text(sql), conn)


QUERIES = {
    "distribution": "SELECT * FROM mart.distribution",
    "sales_endpoint": "SELECT * FROM mart.sales_endpoint",
    "procurement": "SELECT * FROM mart.procurement",
    "production": "SELECT * FROM mart.production",
    "pipeline_status": "SELECT * FROM mart.pipeline_status",
    "etl_log": "SELECT * FROM audit.etl_log ORDER BY log_id DESC LIMIT 500",
    "rejected_records": "SELECT * FROM audit.rejected_records ORDER BY 1 DESC",
    "data_quality_log": "SELECT * FROM audit.data_quality_log ORDER BY 1 DESC",
}


@st.cache_data(ttl=60, show_spinner=False)
def using_snapshot():
    """True jika database tidak terjangkau dan snapshot boleh dipakai."""
    if not (config.ALLOW_SNAPSHOT and config.SNAPSHOT_DIR.is_dir()):
        return False
    try:
        with engine().connect():
            return False
    except OperationalError:
        return True


def _load(name):
    if using_snapshot():
        return pd.read_parquet(config.SNAPSHOT_DIR / f"{name}.parquet")
    return _q(QUERIES[name])


@st.cache_data(ttl=config.CACHE_TTL, show_spinner="Memuat data mart...")
def load_marts():
    out = {}
    for name in ("distribution", "sales_endpoint", "procurement", "production"):
        df = _load(name)
        df["tanggal"] = pd.to_datetime(df["tanggal"]).dt.date
        out[name] = df
    # kolom numerik dari NUMERIC -> float agar pandas/plotly tidak memakai Decimal
    for df in out.values():
        for c in df.columns:
            if df[c].dtype == object and c not in ("tanggal",):
                try:
                    df[c] = pd.to_numeric(df[c])
                except (ValueError, TypeError):
                    pass
    return out


@st.cache_data(ttl=60)
def load_status():
    return _load("pipeline_status")


@st.cache_data(ttl=60)
def load_audit():
    return _load("etl_log"), _load("rejected_records"), _load("data_quality_log")
