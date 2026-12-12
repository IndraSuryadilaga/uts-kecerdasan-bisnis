"""Akses database: engine, helper baca/tulis, dan pencatat audit.etl_log.
Sengaja memakai SQLAlchemy text() saja (tanpa pandas.read_sql/to_sql) supaya cocok dengan versi SQLAlchemy di Airflow."""
import json

from sqlalchemy import create_engine, text

from . import config

_ENGINES = {}


def get_engine(url):
    if url not in _ENGINES:
        _ENGINES[url] = create_engine(url, pool_pre_ping=True)
    return _ENGINES[url]


def dw_engine():
    return get_engine(config.DW_URL)


def oltp_engine():
    return get_engine(config.OLTP_URL)


def read_rows(conn, sql, **params):
    return [dict(r) for r in conn.execute(text(sql), params).mappings()]


def insert_rows(conn, table, rows, json_cols=(), chunk=1000):
    """INSERT massal. Kolom di json_cols dikirim sebagai JSON (di-CAST ke jsonb)."""
    if not rows:
        return 0
    cols = list(rows[0].keys())
    ph = [f"CAST(:{c} AS jsonb)" if c in json_cols else f":{c}" for c in cols]
    stmt = text(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(ph)})")
    for i in range(0, len(rows), chunk):
        part = []
        for r in rows[i:i + chunk]:
            r = dict(r)
            for c in json_cols:
                if not isinstance(r[c], str):
                    r[c] = json.dumps(r[c], ensure_ascii=False, default=str)
            part.append(r)
        conn.execute(stmt, part)
    return len(rows)


class EtlLogger:
    """Mencatat setiap langkah ke audit.etl_log (RUNNING -> SUCCESS / FAILED / SKIPPED)."""

    def __init__(self, engine):
        self.engine = engine

    def start(self, run_id, source_name, target_table):
        with self.engine.begin() as conn:
            return conn.execute(text(
                "INSERT INTO audit.etl_log (run_id, source_name, target_table, status) "
                "VALUES (:r, :s, :t, 'RUNNING') RETURNING log_id"),
                {"r": run_id, "s": source_name, "t": target_table}).scalar()

    def finish(self, log_id, status, rows_extracted=None, rows_loaded=None, error=None):
        with self.engine.begin() as conn:
            conn.execute(text(
                "UPDATE audit.etl_log SET end_time = now(), status = :st, rows_extracted = :re, "
                "rows_loaded = :rl, error_message = :err WHERE log_id = :id"),
                {"st": status, "re": rows_extracted, "rl": rows_loaded,
                 "err": (error or None) and str(error)[:2000], "id": log_id})
