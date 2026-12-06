# 15. Persiapan rilis dan pemulihan

## Verifikasi lokal

```bat
call npm.cmd ci
call npm.cmd run build
.venv\Scripts\python.exe -B -X utf8 -m pytest -q
npm.cmd run test:e2e
```

Gunakan interpreter project dan Microsoft Edge untuk Playwright. Fixture backend membuat database sementara. PostgreSQL integrasi menggunakan `ONWRD_TEST_PG_URL` dari server lokal loopback dan nama database uji berbeda. Demo memakai `start-intelligence-demo.cmd`. `GET /api/health` memverifikasi koneksi runtime. Lakukan migrasi hanya terhadap target yang telah ditetapkan.

## Persiapan Vercel dan Neon setelah persetujuan rilis

1. Konfirmasi environment, hostname, nama database, revisi Alembic dan akun migrasi. Simpan snapshot/cadangan database pada penyimpanan berwenang. Lakukan restore ke database pengujian dan verifikasi hitungan order, jurnal, sertifikat serta akun. Catat tolok ukur sebelum rilis.
2. Siapkan runtime dengan `DATABASE_URL` pooled dan TLS. Atur `DIRECT_DATABASE_URL` pada workstation atau CI migrasi. Pertahankan izin database runtime dan migrasi sesuai kebijakan organisasi. Jaga rahasia di environment variables. [Dokumentasi koneksi Neon](https://neon.com/docs/connect/connect-from-any-app).
3. Setelah target disetujui, pakai `.venv\Scripts\python.exe -m alembic current` untuk cek revisi, lalu `.venv\Scripts\python.exe -m alembic upgrade head` untuk menerapkan revisi terbaru. Jalankan cek revisi lagi dan cocokkan hitungan yang diambil sebelum migrasi. Gunakan lingkungan staging terlebih dahulu. Jalur rilis tidak bergantung pada migrasi atau impor otomatis saat startup.
4. Gunakan root repository dan FastAPI framework preset. `vercel.json` menjalankan build Vite yang menghasilkan `frontend/dist`. Pertahankan Output Directory pada default FastAPI agar runtime tetap mengemas fungsi Python. Entry point root `app.py` mengekspor ASGI. React dan API di origin sama. Halaman awal mengirim `Cache-Control: no-store` agar pergantian rilis memuat nama aset terbaru. [FastAPI di Vercel](https://vercel.com/docs/frameworks/backend/fastapi).
5. Periksa aturan paket dan otorisasi data sebelum deploy. Set `ONWRD_ENV=production`, `ONWRD_DATASET=production`, dan `ONWRD_ALLOW_REMOTE_IMPORT=false` pada runtime. Aktifkan impor jaringan hanya bila transfer tersebut telah diotorisasi. Preview terpisah memakai database persiapan, tanpa workbook atau data internal yang belum diizinkan. [Ketentuan Vercel](https://vercel.com/legal/terms).
6. Pada rilis yang disetujui, validasi build log, health, login, aset statis, pengujian hak akses per role, order lama, posisi proyek, dashboard dan rekonsiliasi. Catat revisi database, commit rilis, dan hasil uji.

Jika deployment gagal, kembalikan aplikasi ke versi yang sudah diverifikasi dan pertahankan catatan database. Untuk masalah data, hentikan penulisan sesuai prosedur perusahaan, pulihkan cadangan ke target uji terlebih dahulu dan rekonsiliasi transaksi setelah cut-off. Hindari downgrade yang menghapus tabel berisi data.
