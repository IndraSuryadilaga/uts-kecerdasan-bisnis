-- =====================================================================
-- Isi dim_date: 1 Jan 2024 - 31 Des 2030 (2.557 baris), nama hari/bulan Indonesia
-- Aman dijalankan ulang (ON CONFLICT DO NOTHING).
-- =====================================================================
INSERT INTO dw.dim_date (date_key, full_date, day, day_name, month, month_name, quarter, year)
SELECT
    to_char(d, 'YYYYMMDD')::INTEGER                                          AS date_key,
    d::DATE                                                                  AS full_date,
    EXTRACT(DAY     FROM d)::SMALLINT                                        AS day,
    (ARRAY['Senin','Selasa','Rabu','Kamis','Jumat','Sabtu','Minggu'])
        [EXTRACT(ISODOW FROM d)::INT]                                        AS day_name,
    EXTRACT(MONTH   FROM d)::SMALLINT                                        AS month,
    (ARRAY['Januari','Februari','Maret','April','Mei','Juni','Juli',
           'Agustus','September','Oktober','November','Desember'])
        [EXTRACT(MONTH FROM d)::INT]                                         AS month_name,
    EXTRACT(QUARTER FROM d)::SMALLINT                                        AS quarter,
    EXTRACT(YEAR    FROM d)::SMALLINT                                        AS year
FROM generate_series(DATE '2024-01-01', DATE '2030-12-31', INTERVAL '1 day') AS g(d)
ON CONFLICT (date_key) DO NOTHING;
