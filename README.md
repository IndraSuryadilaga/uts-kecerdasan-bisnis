# Market-to-Cart Data Warehouse

Data warehouse dan dashboard Business Intelligence untuk **PT Batagor Banua Sejahtera**, perusahaan batagor (fiktif) yang mengelola 45 titik penjualan berupa gerobak, outlet, dan toko/kantin mitra. Proyek ini dikerjakan untuk **UTS mata kuliah Kecerdasan Bisnis**.

Data dari pengadaan bahan, produksi, distribusi, dan penjualan digabungkan untuk menjawab dua pertanyaan utama:

1. Titik mana yang menerima porsi berlebih? (target porsi sisa ≤ 10%)
2. Titik mana yang gross margin-nya di bawah 30%?

> Seluruh data adalah data dummy untuk periode Januari 2026. API eksternal disimulasikan dengan file JSON.

## Hasil untuk Januari 2026

| KPI | Nilai | Target | Status |
|---|---:|---:|---|
| Gross margin total | 53,4% | ≥ 30% | Sesuai target |
| Rasio biaya bahan terhadap pendapatan | 41,7% | ≤ 50% | Sesuai target |
| Efisiensi pemakaian bahan | 97,6% | ≥ 95% | Sesuai target |
| Selisih harga beli terhadap harga acuan pasar | 6,5% | ≤ 10% | Sesuai target |
| Porsi sisa dari produksi | 14,9% | ≤ 10% | Di luar target |
| Porsi terjual terhadap dikirim | 86,6% | ≥ 90% | Di luar target |
| Selisih rencana produksi terhadap porsi terjual | 17,2% | ≤ 10% | Di luar target |

- **Porsi berlebih:** 37 dari 45 titik melewati batas sisa 10%. Yang tertinggi adalah Kantin Mitra X (33,2%), Kantin Mitra Y (30,2%), dan Kantin Kampus Mitra 1 (29,9%).
- **Margin rendah:** 4 titik berada di bawah 30%, yaitu Kantin Mitra X (22,8%), Toko Mitra 9 (25,5%), Toko Mitra 6 (25,6%), dan Toko Mitra 7 (27,0%).

Keempat titik bermargin rendah adalah toko/kantin mitra, begitu pula lima titik dengan porsi sisa tertinggi.

## Arsitektur

```mermaid
flowchart LR
    subgraph Sumber
        A[(OLTP produksi<br/>PostgreSQL)]
        B[File Excel<br/>pengadaan, penjualan,<br/>distribusi, supplier]
        C[API tiruan JSON<br/>harga pangan, cuaca, rute]
    end
    subgraph DW[Database batagor_dw]
        D[stg_raw<br/>data mentah]
        E[stg_clean<br/>data bersih]
        F[dw<br/>star schema]
        G[mart<br/>4 data mart]
        H[audit<br/>log, baris ditolak]
    end
    A --> D
    B --> D
    C --> D
    D -->|Transform| E
    E -->|Load| F
    F -->|Refresh| G
    E -.-> H
    G --> I[Dashboard<br/>Streamlit]
    H --> I
```

| Komponen | Teknologi |
|---|---|
| Database | PostgreSQL 16 |
| ETL | Python, pandas, SQLAlchemy |
| Penjadwalan | Apache Airflow 2.10 |
| Dashboard | Streamlit, Plotly |
| Lingkungan lokal | Docker Compose |

## Star schema

Enam dimensi (`dim_date`, `dim_material`, `dim_product`, `dim_supplier`, `dim_location`, `dim_endpoint`) dan empat tabel fakta:

| Tabel fakta | Satu baris mewakili | Dimensi |
|---|---|---|
| `fact_procurement` | Pembelian satu bahan dari satu supplier per tanggal | date, supplier, material |
| `fact_production` | Batch produksi satu produk per tanggal | date, product |
| `fact_distribution` | Pengiriman ke satu titik per tanggal | date, endpoint, location |
| `fact_sales` | Total penjualan satu titik per tanggal | date, endpoint |

Semua dimensi selain `dim_date` memakai **SCD Type 2**, sehingga riwayat perubahan data master tetap tersimpan.

## Pipeline ETL

1. **Extract:** menyalin data sumber ke `stg_raw` tanpa mengubah nilai aslinya. Kegagalan satu sumber tidak menghentikan sumber lain.
2. **Transform:** membersihkan dan memvalidasi data ke `stg_clean`.
3. **Load:** memuat dimensi, lalu fakta dengan UPSERT, sehingga aman dijalankan ulang.
4. **Refresh mart:** menyegarkan data mart hanya jika keempat fakta berhasil dimuat.

Aturan transformasi dibagi menjadi empat kelompok:

| Kode | Fungsi | Contoh |
|---|---|---|
| CLN | Pembersihan | Merapikan ID, membuang duplikat, menolak nilai penting yang kosong |
| VAL | Validasi | Menolak tanggal tidak valid, nilai negatif, atau supplier yang tidak terdaftar |
| STD | Standardisasi | Menyeragamkan tanggal, satuan ke kg, dan jenis titik |
| ENR | Pengayaan | Menambahkan harga acuan pasar, cuaca, dan data rute |

Data dummy sengaja dibuat sedikit kotor agar aturan ini teruji. Baris yang ditolak dicatat di `audit.rejected_records`, sedangkan peringatan dicatat di `audit.data_quality_log`.

## Cara menjalankan

Prasyarat: **Docker Desktop**, **Python 3.12**, dan **Git**. Pastikan port 5433, 8080, dan 8501 tidak terpakai.

Jalankan semua perintah dari folder utama proyek.

**1. Instal dependensi Python**

```bash
pip install -r dashboard/requirements.txt openpyxl requests
```

**2. Jalankan PostgreSQL dan Airflow**

```bash
docker compose up -d
```

Skrip di folder `sql/` otomatis dijalankan saat database pertama kali dibuat. Tunggu sampai `batagor_postgres` berstatus `healthy` pada `docker compose ps`.

**3. Buat database sumber (OLTP)**

```bash
python generate_dummy_data.py
```

Perintah ini membuat database `batagor_oltp`; jika sudah ada, database itu dihapus dan dibuat ulang. File Excel dan JSON yang dipakai ETL sudah tersedia di `data_source/`. Skrip ini juga menulis salinannya di folder utama, yang tidak dipakai ETL dan boleh dihapus.

**4. Jalankan ETL**

```bash
python -m etl.pipeline all --full --run-date 2026-01-31
```

**5. Buka dashboard**

```bash
streamlit run dashboard/app.py
```

Dashboard tersedia di <http://localhost:8501>.

### Menampilkan dashboard tanpa database

Jika PostgreSQL tidak terjangkau, misalnya di Streamlit Community Cloud, dashboard membaca snapshot data mart di `dashboard/snapshot/`. Header dashboard akan menampilkan keterangan "Snapshot data, tanpa koneksi database".

Perbarui snapshot setelah ETL menghasilkan data baru:

```bash
python dashboard/export_snapshot.py
```

Untuk memakai database lain, isi variabel `DW_HOST`, `DW_PORT`, `DW_DB`, `DW_USER`, dan `DW_PASSWORD`. Jika `DW_HOST` diisi, snapshot tidak dipakai dan kegagalan koneksi ditampilkan sebagai error.

### Menjalankan ETL lewat Airflow

Sebagai pengganti langkah 4, ETL bisa dijalankan dari Airflow:

1. Buka <http://localhost:8080>, lalu masuk dengan username `admin` dan password `admin`.
2. Aktifkan DAG `batagor_full_pipeline`.
3. Jalankan secara manual dengan `full_load` aktif dan `run_date` diisi `2026-01-31`.

DAG lain dijadwalkan dengan zona waktu Asia/Makassar dan nonaktif secara default:

| DAG | Jadwal |
|---|---|
| `batagor_extract_oltp` | Setiap hari 22.30 |
| `batagor_extract_files` | Setiap hari 23.00 |
| `batagor_extract_food_price` | Setiap hari 23.30 |
| `batagor_extract_weather` | Setiap hari 23.40 |
| `batagor_transform_load` | Setiap hari 00.00 |
| `batagor_refresh_mart` | Setiap hari 00.20 |
| `batagor_extract_routing` | Minggu 01.00 |

### Menghentikan layanan

```bash
docker compose down
```

Tambahkan opsi `-v` untuk sekaligus menghapus seluruh isi database.

## Halaman dashboard

| Halaman | Isi |
|---|---|
| Ringkasan Eksekutif | KPI semua divisi, gross margin harian, dan scorecard |
| Produksi | Rencana, hasil produksi, porsi terjual, dan efisiensi bahan |
| Distribusi | Porsi sisa per titik serta jarak terhadap biaya kirim |
| Penjualan & Titik | Gross margin per titik dan dampak cuaca terhadap penjualan |
| Pengadaan | Harga beli terhadap harga acuan dan belanja per supplier |
| Pipeline Data | Keberhasilan ETL, baris ditolak, dan catatan kualitas data |

## Struktur folder

```text
├── dags/                    # DAG Airflow
├── dashboard/               # Aplikasi Streamlit, grafik, dan perhitungan KPI
├── data_source/             # File Excel, API tiruan, dan data referensi
├── etl/                     # Kode extract, transform, load, dan refresh mart
├── sql/                     # Skema, role, star schema, staging, dan data mart
├── docker-compose.yml       # PostgreSQL dan Airflow
└── generate_dummy_data.py   # Pembuat data dummy
```

## Catatan keamanan

Password di repositori ini hanya contoh untuk lingkungan lokal. Ganti sebelum digunakan di lingkungan lain. Akses database dibagi per role: ETL memakai `etl_role`, sedangkan dashboard memakai `analyst_role` yang hanya bisa membaca data mart dan log audit.
