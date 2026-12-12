"""Konfigurasi ETL. Otomatis menyesuaikan: dijalankan di dalam Airflow (Docker) atau langsung dari laptop."""
import os
from pathlib import Path

IN_DOCKER = Path("/opt/airflow").exists()
PROJECT_DIR = Path(__file__).resolve().parents[1]

# --- koneksi database (etl_role dibuat di sql/01_schemas_roles.sql)
DW_HOST = os.getenv("DW_HOST", "postgres" if IN_DOCKER else "localhost")
DW_PORT = os.getenv("DW_PORT", "5432" if IN_DOCKER else "5433")
DW_USER = os.getenv("DW_USER", "etl_role")
DW_PASSWORD = os.getenv("DW_PASSWORD", "etl_pass")
DW_DB = os.getenv("DW_DB", "batagor_dw")
OLTP_DB = os.getenv("OLTP_DB", "batagor_oltp")


def _url(db: str) -> str:
    return f"postgresql+psycopg2://{DW_USER}:{DW_PASSWORD}@{DW_HOST}:{DW_PORT}/{db}"


DW_URL = _url(DW_DB)
OLTP_URL = _url(OLTP_DB)

# --- lokasi file sumber
DATA_DIR = Path(os.getenv("DATA_DIR", "/opt/airflow/data_source" if IN_DOCKER else PROJECT_DIR / "data_source"))
EXTERNAL_DIR = DATA_DIR / "external"
REFERENCE_DIR = DATA_DIR / "reference"

# --- API eksternal. Default = file JSON tiruan. Ganti dengan URL http(s) untuk API sungguhan.
API_SOURCES = {
    "food_price": os.getenv("FOOD_PRICE_API_URL", str(EXTERNAL_DIR / "food_price_api.json")),
    "weather": os.getenv("WEATHER_API_URL", str(EXTERNAL_DIR / "weather_api.json")),
    "routing": os.getenv("ROUTING_API_URL", str(EXTERNAL_DIR / "routing_api.json")),
}
API_TIMEOUT_SEC = int(os.getenv("API_TIMEOUT_SEC", "30"))

LOOKBACK_DAYS = 3   # jendela re-extract & re-load (bab 4 dokumen)
