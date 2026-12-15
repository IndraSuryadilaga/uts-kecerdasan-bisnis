"""Konfigurasi koneksi dashboard. Dashboard hanya memakai analyst_role (baca mart + audit)."""
import os
from pathlib import Path

DB_HOST = os.getenv("DW_HOST", "localhost")
DB_PORT = os.getenv("DW_PORT", "5433")
DB_NAME = os.getenv("DW_DB", "batagor_dw")
DB_USER = os.getenv("DW_USER", "analyst_role")
DB_PASS = os.getenv("DW_PASSWORD", "analyst_pass")
DB_URL = f"postgresql+psycopg2://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
# Snapshot data mart di repo, dipakai jika database tidak terjangkau (mis. di Streamlit Community Cloud).
# Jika DW_HOST diisi, berarti database memang diharapkan ada: kegagalan koneksi ditampilkan sebagai error.
SNAPSHOT_DIR = Path(__file__).resolve().parent / "snapshot"
ALLOW_SNAPSHOT = "DW_HOST" not in os.environ
CACHE_TTL = 300   # detik; data mart hanya berubah setelah refresh harian
