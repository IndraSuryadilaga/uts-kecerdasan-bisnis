"""Menjalankan ETL dari terminal (tanpa Airflow).

Contoh (dari folder utama proyek):
    python -m etl.pipeline all --full --run-date 2026-01-31      # muat seluruh data Januari 2026
    python -m etl.pipeline extract --group files --full
    python -m etl.pipeline transform
    python -m etl.pipeline load --full --run-date 2026-01-31
    python -m etl.pipeline mart
"""
import argparse
from datetime import date, datetime

from .extract import GROUPS, run_group


def main(argv=None):
    ap = argparse.ArgumentParser(description="ETL Market-to-Cart DW")
    ap.add_argument("step", choices=["extract", "transform", "load", "mart", "all"])
    ap.add_argument("--group", choices=GROUPS, help="khusus step extract; default semua grup")
    ap.add_argument("--run-date", default=date.today().isoformat(), help="YYYY-MM-DD")
    ap.add_argument("--full", action="store_true", help="abaikan jendela 3 hari (muat penuh)")
    ap.add_argument("--run-id", default=datetime.now().strftime("%Y%m%d_%H%M%S"))
    a = ap.parse_args(argv)
    run_date = date.fromisoformat(a.run_date)

    if a.step in ("extract", "all"):
        errors = []
        for g in ([a.group] if a.group else GROUPS):
            try:
                run_group(g, a.run_id, run_date, a.full)
            except Exception as e:          # isolasi: lanjut ke grup berikutnya
                errors.append(f"{g}: {e}")
        if errors:
            print("[extract] ADA SUMBER GAGAL ->", " | ".join(errors))
    if a.step in ("transform", "all"):
        from .transform import run_transform
        run_transform(a.run_id)
    if a.step in ("load", "all"):
        from .load import run_load
        run_load(a.run_id, run_date, a.full)
    if a.step in ("mart", "all"):
        from .refresh_marts import run_mart_refresh
        run_mart_refresh(a.run_id)


if __name__ == "__main__":
    main()
