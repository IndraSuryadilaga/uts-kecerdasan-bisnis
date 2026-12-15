"""Simpan isi data mart dan audit ke dashboard/snapshot/ agar dashboard bisa tampil tanpa database.

Jalankan ulang setelah ETL menghasilkan data baru (dari folder utama proyek):
    python dashboard/export_snapshot.py
"""
import json

import config
import data


def main():
    # Baca semuanya dulu: jika database bermasalah, snapshot lama tidak tertimpa sebagian.
    frames = {name: data._q(sql) for name, sql in data.QUERIES.items()}
    config.SNAPSHOT_DIR.mkdir(exist_ok=True)
    for name, df in frames.items():
        for c in df.columns:    # kolom JSONB -> teks
            if df[c].map(lambda v: isinstance(v, (dict, list))).any():
                df[c] = df[c].map(lambda v: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v)
        df.to_parquet(config.SNAPSHOT_DIR / f"{name}.parquet", index=False)
        print(f"[snapshot] {name:18s} {len(df):>6} baris")


if __name__ == "__main__":
    main()
