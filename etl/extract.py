"""EXTRACT: sumber -> stg_raw tanpa mengubah nilai asli (bab 4 dokumen).
Tiga extractor mewarisi BaseExtractor: DatabaseExtractor, FileExtractor, ApiExtractor.
Tiap baris ditambah metadata source_name, extracted_at, run_id. Status dicatat ke audit.etl_log."""
import json
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from pathlib import Path

from . import config
from .utils import parse_date


def _stringify(rec):
    return {str(k): (None if v is None else str(v)) for k, v in rec.items()}


class BaseExtractor(ABC):
    def __init__(self, source_name, target_table, run_id, run_date, full_load=False, engine=None):
        self.source_name = source_name
        self.target_table = target_table
        self.run_id = run_id
        self.run_date = run_date
        self.full_load = full_load
        self.engine = engine
        self.window_start = run_date - timedelta(days=config.LOOKBACK_DAYS)

    @abstractmethod
    def extract(self) -> list:
        """Kembalikan list of dict (belum ada metadata)."""

    def in_window(self, value) -> bool:
        """Jendela re-extract 3 hari. Tanggal tak terbaca tetap dibawa agar ditolak di Transform (VAL-01)."""
        if self.full_load:
            return True
        d = parse_date(value)
        return d is None or self.window_start <= d <= self.run_date

    def run(self) -> int:
        from .db import EtlLogger, dw_engine, insert_rows
        engine = self.engine or dw_engine()
        logger = EtlLogger(engine)
        log_id = logger.start(self.run_id, self.source_name, f"stg_raw.{self.target_table}")
        try:
            rows = self.extract()
            now = datetime.now().astimezone()
            for r in rows:
                r["source_name"] = self.source_name
                r["extracted_at"] = now
                r["run_id"] = self.run_id
            with engine.begin() as conn:
                n = insert_rows(conn, f"stg_raw.{self.target_table}", rows)
            logger.finish(log_id, "SKIPPED" if n == 0 else "SUCCESS", len(rows), n)
            return n
        except Exception as e:
            logger.finish(log_id, "FAILED", error=f"{type(e).__name__}: {e}")
            raise


class DatabaseExtractor(BaseExtractor):
    """Database OLTP. Tabel transaksi: incremental via kolom updated_at. Tabel master: salinan penuh."""

    def __init__(self, *a, query_table, watermark_column=None, entity=None, **kw):
        super().__init__(*a, **kw)
        self.query_table = query_table
        self.watermark_column = watermark_column
        self.entity = entity

    def get_last_watermark(self):
        from sqlalchemy import text
        from .db import dw_engine
        col = self.watermark_column
        with (self.engine or dw_engine()).connect() as conn:
            return conn.execute(text(
                f"SELECT max(NULLIF({col}, '')::timestamp) FROM stg_raw.{self.target_table}")).scalar()

    def extract(self):
        from .db import oltp_engine, read_rows
        sql, params = f"SELECT * FROM public.{self.query_table}", {}
        if self.watermark_column and not self.full_load:
            wm = self.get_last_watermark()
            if wm is not None:
                sql += f" WHERE {self.watermark_column} >= :wm"
                params["wm"] = wm - timedelta(days=config.LOOKBACK_DAYS)
        with oltp_engine().connect() as conn:
            rows = [_stringify(r) for r in read_rows(conn, sql, **params)]
        if self.entity:
            rows = [{"entity": self.entity, "payload": json.dumps(r, ensure_ascii=False)} for r in rows]
        return rows


class FileExtractor(BaseExtractor):
    """File Excel. Hanya baris dalam jendela 3 hari terakhir (kecuali full_load)."""

    def __init__(self, *a, file_path, sheets=None, date_column=None, keep_sheet_name=False, entity=None, **kw):
        super().__init__(*a, **kw)
        self.file_path = Path(file_path)
        self.sheets = sheets or [0]
        self.date_column = date_column
        self.keep_sheet_name = keep_sheet_name
        self.entity = entity

    def extract(self):
        import pandas as pd
        if not self.file_path.exists():
            raise FileNotFoundError(f"File belum tersedia: {self.file_path}")
        rows = []
        for sh in self.sheets:
            df = pd.read_excel(self.file_path, sheet_name=sh, dtype=str)
            for rec in df.to_dict("records"):
                r = {str(k): (None if pd.isna(v) else str(v)) for k, v in rec.items()}
                if self.date_column and not self.in_window(r.get(self.date_column)):
                    continue
                if self.keep_sheet_name:
                    r["sheet_name"] = str(sh)
                rows.append(r)
        if self.entity:
            rows = [{"entity": self.entity, "payload": json.dumps(r, ensure_ascii=False)} for r in rows]
        return rows


class ApiExtractor(BaseExtractor):
    """API eksternal. Sumber boleh URL http(s) atau file JSON tiruan. Retry 3x/5 menit diatur Airflow (retries)."""

    def __init__(self, *a, dataset, source_uri, date_getter=None, **kw):
        super().__init__(*a, **kw)
        self.dataset = dataset
        self.source_uri = str(source_uri)
        self.date_getter = date_getter

    def fetch(self):
        if self.source_uri.startswith(("http://", "https://")):
            import requests
            resp = requests.get(self.source_uri, params={"date": self.run_date.isoformat()},
                                timeout=config.API_TIMEOUT_SEC)
            resp.raise_for_status()
            return resp.json()
        path = Path(self.source_uri)
        if not path.exists():
            raise FileNotFoundError(f"Sumber API tiruan tidak ditemukan: {path}")
        return json.loads(path.read_text(encoding="utf-8"))

    def parse_json(self, payload):
        items = payload.get("data", []) if isinstance(payload, dict) else payload
        if not isinstance(items, list):
            raise ValueError("Respons API tidak berisi daftar data")
        return items

    def extract(self):
        items = self.parse_json(self.fetch())
        if self.date_getter:
            items = [it for it in items if self.in_window(self.date_getter(it))]
        return [{"dataset": self.dataset, "payload": json.dumps(it, ensure_ascii=False)} for it in items]


# --------------------------------------------------------------------------- daftar extractor
GROUPS = ["oltp", "files", "food_price", "weather", "routing"]


def build_extractors(group, run_id, run_date, full_load=False):
    c = dict(run_id=run_id, run_date=run_date, full_load=full_load)
    d = config.DATA_DIR
    if group == "oltp":
        ex = [DatabaseExtractor("tbl_production_runs", "raw_production", query_table="tbl_production_runs",
                                watermark_column="updated_at", **c),
              DatabaseExtractor("production_material_usage", "raw_production_usage",
                                query_table="production_material_usage", watermark_column="updated_at", **c)]
        for table, entity in [("tbl_products", "product"), ("tbl_materials", "material"),
                              ("tbl_endpoints", "endpoint"), ("tbl_locations", "location")]:
            ex.append(DatabaseExtractor(table, "raw_master", query_table=table, entity=entity, **c))
        return ex
    if group == "files":
        return [
            FileExtractor("purchase_records.xlsx", "raw_procurement", file_path=d / "purchase_records.xlsx",
                          date_column="purchase_date", **c),
            FileExtractor("daily_sales_report.xlsx", "raw_sales", file_path=d / "daily_sales_report.xlsx",
                          sheets=["Gerobak", "Outlet dan Mitra"], date_column="sales_date",
                          keep_sheet_name=True, **c),
            FileExtractor("delivery_records.xlsx", "raw_distribution", file_path=d / "delivery_records.xlsx",
                          date_column="delivery_date", **c),
            FileExtractor("master_supplier.xlsx", "raw_master", file_path=d / "master_supplier.xlsx",
                          entity="supplier", **c),
        ]
    if group == "food_price":
        return [ApiExtractor("api_food_price", "raw_external_data", dataset="food_price",
                             source_uri=config.API_SOURCES["food_price"],
                             date_getter=lambda it: it.get("date"), **c)]
    if group == "weather":
        return [ApiExtractor("api_weather", "raw_external_data", dataset="weather",
                             source_uri=config.API_SOURCES["weather"],
                             date_getter=lambda it: str(it.get("timestamp", ""))[:10], **c)]
    if group == "routing":
        return [ApiExtractor("api_routing", "raw_external_data", dataset="routing",
                             source_uri=config.API_SOURCES["routing"], **c)]
    raise ValueError(f"grup extractor tidak dikenal: {group}")


class ExtractionError(RuntimeError):
    pass


def run_group(group, run_id, run_date, full_load=False):
    """Jalankan semua extractor dalam satu grup. Kegagalan satu sumber tidak menghentikan sumber lain
    (isolasi kegagalan); di akhir, error dilempar agar task Airflow ditandai gagal."""
    total, failed = 0, []
    for ex in build_extractors(group, run_id, run_date, full_load):
        try:
            n = ex.run()
            total += n
            print(f"[extract] {ex.source_name:28s} -> stg_raw.{ex.target_table:22s} {n:>6} baris")
        except Exception as e:
            failed.append(f"{ex.source_name}: {e}")
            print(f"[extract] {ex.source_name:28s} GAGAL: {e}")
    if failed:
        raise ExtractionError("; ".join(failed))
    return total
