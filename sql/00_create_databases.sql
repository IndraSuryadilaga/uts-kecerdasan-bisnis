-- Dijalankan otomatis saat container PostgreSQL pertama kali dibuat.
-- Database utama (batagor_dw) sudah dibuat lewat POSTGRES_DB.
-- Di sini dibuat database terpisah untuk metadata Airflow.

CREATE ROLE airflow_user LOGIN PASSWORD 'airflow_pass';
CREATE DATABASE airflow OWNER airflow_user;
