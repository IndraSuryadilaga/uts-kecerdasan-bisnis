"""REFRESH DATA MART (bab 4, Tahap 5): mart hanya disegarkan jika keempat fakta pada pemuatan terakhir berhasil.
Jika tidak, mart dibiarkan apa adanya, tugas ditandai gagal, dan dashboard menampilkan "data belum lengkap"
(lihat mart.pipeline_status)."""

MARTS = ["distribution", "sales_endpoint", "procurement", "production"]
FACT_TARGETS = ("dw.fact_procurement", "dw.fact_production", "dw.fact_sales", "dw.fact_distribution")


class MartRefreshError(RuntimeError):
    pass


def run_mart_refresh(run_id, engine=None):
    from sqlalchemy import text
    from .db import EtlLogger, dw_engine
    engine = engine or dw_engine()
    logger = EtlLogger(engine)
    log_id = logger.start(run_id, "mart_refresh", "mart.*")
    try:
        in_list = ", ".join(f"'{t}'" for t in FACT_TARGETS)
        with engine.connect() as conn:
            latest = {r[0]: r[1] for r in conn.execute(text(
                "SELECT DISTINCT ON (target_table) target_table, status FROM audit.etl_log "
                f"WHERE target_table IN ({in_list}) ORDER BY target_table, log_id DESC"))}
        not_ok = [t for t in FACT_TARGETS if latest.get(t) != "SUCCESS"]
        if not_ok:
            msg = "Data belum lengkap, mart tidak disegarkan. Fakta belum sukses: " + ", ".join(not_ok)
            logger.finish(log_id, "SKIPPED", error=msg)
            raise MartRefreshError(msg)
        with engine.begin() as conn:        # semua mart dalam satu transaksi: segar semua atau tidak sama sekali
            for m in MARTS:
                conn.execute(text(f"REFRESH MATERIALIZED VIEW mart.{m}"))
        logger.finish(log_id, "SUCCESS", rows_loaded=len(MARTS))
        print(f"[mart] {len(MARTS)} data mart disegarkan: " + ", ".join(MARTS))
    except MartRefreshError:
        raise
    except Exception as e:
        logger.finish(log_id, "FAILED", error=f"{type(e).__name__}: {e}")
        raise
