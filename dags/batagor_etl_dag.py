"""DAG Airflow - Market-to-Cart Data Warehouse PT Batagor Banua Sejahtera.

Jadwal mengikuti tabel Scheduling di dokumen desain (zona waktu Asia/Makassar):
  batagor_extract_oltp        22.30 harian   OLTP produksi + master
  batagor_extract_files       23.00 harian   Excel pengadaan, penjualan, distribusi, master supplier
  batagor_extract_food_price  23.30 harian   API harga pangan   (retry 3x, jeda 5 menit)
  batagor_extract_weather     23.40 harian   API cuaca          (retry 3x, jeda 5 menit)
  batagor_extract_routing     01.00 Minggu   API geolokasi/rute (retry 3x, jeda 5 menit)
  batagor_transform_load      00.00 harian   Transform -> Load DW
  batagor_refresh_mart        00.20 harian   Segarkan 4 data mart (hanya jika semua fakta sukses)
  batagor_full_pipeline       manual         Seluruh alur berurutan, untuk demo / muat ulang (param full_load)

Semua DAG dibuat dalam keadaan paused (lihat docker-compose). Nyalakan toggle DAG yang ingin dijalankan.
"""
import re
import sys
from datetime import date, timedelta

import pendulum
from airflow import DAG
from airflow.models.param import Param
from airflow.operators.python import PythonOperator
from airflow.utils.trigger_rule import TriggerRule

sys.path.insert(0, "/opt/airflow")   # folder ./etl di-mount ke /opt/airflow/etl

TZ = pendulum.timezone("Asia/Makassar")
START = pendulum.datetime(2026, 1, 1, tz=TZ)


def _runtime(context):
    """Hitung run_id, tanggal proses, dan mode muat penuh dari konteks Airflow."""
    dr = context["dag_run"]
    params = context.get("params") or {}
    manual = dr.run_type == "manual"
    run_date = None
    if manual and params.get("run_date"):
        run_date = date.fromisoformat(str(params["run_date"]))
    if run_date is None:
        run_date = context["data_interval_end"].in_timezone("Asia/Makassar").date()
    full_load = bool(manual and params.get("full_load"))
    run_id = re.sub(r"[^0-9A-Za-z_.:-]", "_", dr.run_id)
    return run_id, run_date, full_load


def extract_task(group, **context):
    from etl.extract import run_group
    run_id, run_date, full = _runtime(context)
    run_group(group, run_id, run_date, full)


def transform_task(**context):
    from etl.transform import run_transform
    run_id, _, _ = _runtime(context)
    run_transform(run_id)


def load_task(**context):
    from etl.load import run_load
    run_id, run_date, full = _runtime(context)
    run_load(run_id, run_date, full)


def mart_task(**context):
    from etl.refresh_marts import run_mart_refresh
    run_id, _, _ = _runtime(context)
    run_mart_refresh(run_id)


def _dag(dag_id, schedule, description, params=None, tags=None):
    return DAG(dag_id=dag_id, description=description, schedule=schedule, start_date=START, catchup=False,
               max_active_runs=1, params=params or {}, tags=["batagor", "dw"] + (tags or []),
               default_args={"owner": "data-engineer"})


# ---------------------------------------------------------------- DAG ekstraksi terjadwal
SCHEDULES = {
    "oltp": ("30 22 * * *", 0),
    "files": ("0 23 * * *", 0),
    "food_price": ("30 23 * * *", 3),
    "weather": ("40 23 * * *", 3),
    "routing": ("0 1 * * 0", 3),
}
for group, (cron, retries) in SCHEDULES.items():
    with _dag(f"batagor_extract_{group}", cron, f"Extract {group} ke stg_raw", tags=["extract"]) as dag:
        PythonOperator(task_id=f"extract_{group}", python_callable=extract_task, op_kwargs={"group": group},
                       retries=retries, retry_delay=timedelta(minutes=5))
    globals()[dag.dag_id] = dag

# ---------------------------------------------------------------- Transform + Load terjadwal (00.00)
with _dag("batagor_transform_load", "0 0 * * *", "Transform stg_raw -> stg_clean, lalu Load ke dw",
          tags=["transform", "load"]) as dag_tl:
    t = PythonOperator(task_id="transform", python_callable=transform_task)
    l = PythonOperator(task_id="load_dw", python_callable=load_task)
    t >> l

# ---------------------------------------------------------------- Refresh Data Mart (00.20)
with _dag("batagor_refresh_mart", "20 0 * * *", "Refresh materialized view schema mart", tags=["mart"]) as dag_mart:
    PythonOperator(task_id="refresh_mart", python_callable=mart_task)

# ---------------------------------------------------------------- Alur penuh manual (untuk demo)
with _dag("batagor_full_pipeline", None, "Extract (paralel) -> Transform -> Load -> Refresh mart. Jalankan manual.",
          params={"full_load": Param(True, type="boolean", description="Muat seluruh data, abaikan jendela 3 hari"),
                  "run_date": Param("", type="string",
                                    description="Opsional YYYY-MM-DD. Kosong = hari ini. Untuk data Jan 2026 isi 2026-01-31")},
          tags=["manual"]) as dag_full:
    extracts = [PythonOperator(task_id=f"extract_{g}", python_callable=extract_task, op_kwargs={"group": g})
                for g in SCHEDULES]
    tr = PythonOperator(task_id="transform", python_callable=transform_task,
                        trigger_rule=TriggerRule.ALL_DONE)      # tetap jalan walau ada ekstraksi gagal
    ld = PythonOperator(task_id="load_dw", python_callable=load_task)   # hanya jika transform sukses
    mt = PythonOperator(task_id="refresh_mart", python_callable=mart_task)   # hanya jika load sukses
    extracts >> tr >> ld >> mt
