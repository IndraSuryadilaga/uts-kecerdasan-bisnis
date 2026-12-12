"""Pemuat data: hanya SELECT dari schema mart dan audit (hak akses analyst_role)."""
import pandas as pd
import streamlit as st
from sqlalchemy import create_engine, text

import config


@st.cache_resource
def engine():
    return create_engine(config.DB_URL, pool_pre_ping=True)


def _q(sql):
    with engine().connect() as conn:
        return pd.read_sql_query(text(sql), conn)


@st.cache_data(ttl=config.CACHE_TTL, show_spinner="Memuat data mart...")
def load_marts():
    out = {}
    for name in ("distribution", "sales_endpoint", "procurement", "production"):
        df = _q(f"SELECT * FROM mart.{name}")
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
    return _q("SELECT * FROM mart.pipeline_status")


@st.cache_data(ttl=60)
def load_audit():
    etl = _q("SELECT * FROM audit.etl_log ORDER BY log_id DESC LIMIT 500")
    rej = _q("SELECT * FROM audit.rejected_records ORDER BY 1 DESC")
    dq = _q("SELECT * FROM audit.data_quality_log ORDER BY 1 DESC")
    return etl, rej, dq
