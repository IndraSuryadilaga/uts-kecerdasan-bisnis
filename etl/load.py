"""LOAD: stg_clean -> dw. Urutan: dimensi induk -> dim_endpoint -> fakta (UPSERT, 1 transaksi per tabel)."""
from datetime import timedelta

from . import config
from .sql_load import DIM_SQL, FACT_SQL


class LoadError(RuntimeError):
    pass


def _params(sql, **all_params):
    return {k: v for k, v in all_params.items() if f":{k}" in sql}


def run_load(run_id, run_date, full_load=False, engine=None):
    from sqlalchemy import text
    from .db import EtlLogger, dw_engine
    engine = engine or dw_engine()
    logger = EtlLogger(engine)
    since = None if full_load else run_date - timedelta(days=config.LOOKBACK_DAYS)
    values = {"run_date": run_date, "since": since}
    failures = []

    # Tahap 1-2: dimensi (satu transaksi; dim_endpoint setelah dim_location)
    log_id = logger.start(run_id, "stg_clean.stg_master", "dw.dim_*")
    try:
        with engine.begin() as conn:
            for table, stmts in DIM_SQL:
                for sql in stmts:
                    conn.execute(text(sql), _params(sql, **values))
        logger.finish(log_id, "SUCCESS")
        print("[load] dimensi SCD2 selesai")
    except Exception as e:
        logger.finish(log_id, "FAILED", error=f"{type(e).__name__}: {e}")
        raise LoadError(f"Load dimensi gagal: {e}")   # fakta tidak boleh dimuat tanpa dimensi

    # Tahap 3-4: fakta (surrogate key lookup berdasarkan tanggal transaksi + UPSERT)
    for name, spec in FACT_SQL.items():
        log_id = logger.start(run_id, f"stg_clean -> {name}", f"dw.{name}")
        try:
            with engine.begin() as conn:
                staged = conn.execute(text(spec["count"]), _params(spec["count"], **values)).scalar()
                loaded = conn.execute(text(spec["sql"]), _params(spec["sql"], **values)).rowcount
            note = None
            if loaded < staged:
                note = f"{staged - loaded} baris staging tidak punya versi dimensi yang berlaku pada tanggal transaksi"
            logger.finish(log_id, "SUCCESS", staged, loaded, note)
            print(f"[load] {name:18s} staging={staged:>6}  di-upsert={loaded:>6}" + (f"  ! {note}" if note else ""))
        except Exception as e:
            failures.append(name)
            logger.finish(log_id, "FAILED", error=f"{type(e).__name__}: {e}")
            print(f"[load] {name} GAGAL: {e}")
    if failures:
        raise LoadError("Fakta gagal dimuat: " + ", ".join(failures))
