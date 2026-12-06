# 06. Arsitektur sistem

~~~mermaid
flowchart LR
  U[Browser React dan Vite build] -->|HTTPS dan cookie sesi| A[FastAPI /api]
  W[Workbook di workstation] -->|Preview dan validasi| A
  A --> R[Records dan workflow]
  A --> I[Capacity, Continuity, Commercial, Forecast dan Governance]
  R --> D[(SQLAlchemy dan PostgreSQL)]
  I --> D
  A -->|Aset statis pada origin yang sama| U
  T[Test dan demo lokal] --> S[(SQLite terpisah)]
~~~

FastAPI menyajikan build React dari `frontend/dist`. Vite memproksi `/api` saat mode pengembangan. `onwrd/app.py` merakit router tanpa menjalankan migrasi atau seed otomatis pada startup. Repository memakai `onwrd/schema.py` untuk kontrak resource, `onwrd/access.py` untuk cakupan record, `onwrd/operations.py` untuk validasi antar-data, dan `onwrd/actions.py` untuk transisi. Visual menggunakan API dan isi database sesi.

Runtime Vercel tetap memakai FastAPI dan endpoint PostgreSQL pooled dengan SQLAlchemy `NullPool`. Migrasi tersendiri memakai koneksi langsung. Vercel, Neon dan integrasi internal memerlukan otorisasi pengelola data saat rilis.

## Pertukaran data dan kepemilikan

| Sumber otoritatif | Record ONWRD | Aturan pertukaran |
| --- | --- | --- |
| Sistem order resmi | Order, layanan, pekerjaan, dokumen dan tahap | Impor persetujuan atau input bukti. Erp unik dan status historis terpisah dari bukti pelaksanaan. |
| Finance | RKAP, ledger, jurnal, PAD, invoice, pembayaran, biaya | Rekonsiliasi nilai bertanda dan periode. Pengakuan melalui aksi Finance setelah impor draf jurnal. |
| SDM dan penerbit brevet | Personel, sertifikat kompetensi, pelatihan | Identitas NPP dan bukti. Sertifikat pelanggan mengikuti register penerbit. |
| ONWRD | Estimasi, alokasi, review, follow-up, peluang, asumsi forecast | Berasal dari form, workflow atau template dengan audit. |

Adapter lokal terpisah tersedia dalam `imports.py`, `lhu_import.py`, `biu.py` dan `import_catalog.py`. Integrasi API ERP/Finance/SDM dapat menggunakan adapter baru setelah skema, autentikasi, dan izin resmi tersedia. Tidak ada koneksi API resmi yang diprovisikan pada perubahan ini.
