# ONWRD · Business Continuity & Operational Intelligence

ONWRD menghubungkan order, pekerjaan, personel, lifecycle pelanggan, pipeline dan keuangan untuk Bidang Inspeksi Umum PT SUCOFINDO Cabang Semarang. Master memuat PIK, LSI, KSP, Batu Bara dan Mineral serta mendukung penambahan portofolio. TKDN termasuk hierarki jasa.

## Evaluasi transformasi dengan CMD

Jalankan dari root ONWRD yang sudah memakai `.venv` dan dependensi npm.

```bat
start-intelligence-demo.cmd
```

Buka [ONWRD Demo](http://127.0.0.1:8022/) dan masuk sebagai `admin-demo-intel`. Kata sandi awal dibuat pada `.local/intelligence-demo-login.txt`. Database `.local/intelligence-demo.sqlite` berisi contoh berlabel DEMO. Launcher memakai build React dan FastAPI pada origin yang sama. Hentikan melalui Ctrl+C.

Panduan lengkap tersedia di [Navigasi](docs/05_APPLICATION_NAVIGATION.md), [Formula](docs/09_FORMULA_REGISTER.md), [Hasil uji](docs/12_TEST_CASES_AND_RESULTS.md), [Panduan pengguna](docs/14_USER_GUIDE.md) dan [Deployment](docs/15_DEPLOYMENT_GUIDE.md).

## Menjalankan pada Windows

Gunakan PowerShell dari root proyek. Prasyaratnya Python 3.12, Node.js 22.12 atau lebih baru, npm, dan Git. Microsoft Edge diperlukan untuk rangkaian uji browser.

~~~powershell
.\setup.ps1 -ImportSources
.\start.ps1
~~~

Buka **http://127.0.0.1:8000**. Bila belum ada admin lokal, kredensial awal tersedia di **.local/first-login.txt**. Gunakan menu akun untuk mengganti kata sandi. Tutup server dengan Ctrl+C. Instalasi yang sudah disiapkan dapat langsung menggunakan **.\start.ps1**.

- **.\start.ps1 -Dev** menjalankan Vite pada port 5173 dan FastAPI pada port 8000. Vite memproksi **/api** ke backend.
- **.\start.ps1 -Port 8001** mengubah port HTTP.
- **.\start.ps1 -Demo -Port 8001** memakai database demo terpisah. Gunakan kredensial di **.local/demo-first-login.txt**. Reset demo memerlukan konfirmasi dan mempertahankan akun, portofolio, serta audit.
- **.\start.ps1 -Sqlite** menyediakan opsi offline dengan SQLite. Kredensial berada di **.local/sqlite-first-login.txt**. Data yang diimpor ke PostgreSQL menggunakan penyimpanan yang berbeda.
- Jika Python 3.12 tersedia di path khusus, gunakan **.\setup.ps1 -Python312 'C:\...\python.exe'**. Skrip menggunakan interpreter dari **.venv**. Bila PowerShell membatasi aktivasi, gunakan **.\.venv\Scripts\python.exe** atau jalankan skrip dengan izin proses sesuai kebijakan workstation.

Secara default skrip menjalankan PostgreSQL embedded pada loopback. Database, log, dan kredensial lokal tersimpan di **.local/**. Gunakan **npm.cmd run db:local** pada terminal terpisah jika ingin mempertahankan PostgreSQL saat menjalankan perintah administrasi dari terminal lain. Embedded PostgreSQL tersedia melalui paket npm opsional. Untuk instalasi PostgreSQL sendiri, isi **DATABASE_URL** pada **.env**.

## Sumber data dan impor

Default **ONWRD_SOURCE_DIR** adalah **../FILES**. Importer membaca XLSX asli secara read-only. Direktori sumber dapat ditentukan di **.env**. Contoh dari root proyek dengan PostgreSQL lokal berjalan.

~~~powershell
.\start.ps1 -PrepareOnly -ImportSources
~~~

Dengan **DATABASE_URL** telah dimuat atau diatur di PowerShell, impor dataset tertentu atau lakukan preview.

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m onwrd.cli import-sources --dataset revenue --preview
.\.venv\Scripts\python.exe -X utf8 -m onwrd.cli import-sources --dataset revenue
~~~

Impor resmi mencatat hash dan ringkasan validasi per file. Workbook dengan byte identik aman dijalankan ulang. Pergantian versi file resmi meminta rekonsiliasi terlebih dahulu agar transaksi koreksi dan kandidat duplikasi tidak menumpuk. Urutan impor pada dataset lengkap adalah pendapatan, kebutuhan fitur, workflow, kompetensi, lalu workload. Impor browser mendukung master dan transaksi yang ditentukan pada katalog Excel. Gunakan template dari menu, pilihan sheet, ID referensi, pemetaan kolom, preview dan apply atomik. Dataset dengan kunci stabil mendukung upsert. Riwayat batch menyimpan jejak baris serta rekonsiliasi IDR.

## Arsitektur dan perilaku data

- **frontend/** berisi React/Vite dengan navigasi, form, drill-down, dan laporan.
- **onwrd/** berisi FastAPI, aturan domain, analitik, impor, dan skema SQLAlchemy. **migrations/** menyimpan migrasi Alembic.
- **/api/records/meta** mendeskripsikan field dan hak akses untuk sesi aktif. **/api/records/{resource}** mendukung daftar berhalaman, sort, filter, detail, dan mutasi sesuai peran. Aksi domain, analitik, dan Excel berada di endpoint khusus.
- Sesi menggunakan cookie HttpOnly dengan token dari server. Kata sandi disimpan sebagai hash Argon2id. RBAC divalidasi di API. Versi record mendeteksi edit bersamaan. Aksi yang mengubah status dan peristiwa impor dicatat ke log audit append-only.
- Dashboard menggunakan laporan historis bertanda yang dipisahkan per mata uang. Jurnal yang diakui dan transaksi sumber yang telah diklasifikasi adalah basis realisasi terpisah. Forecast tervalidasi, target RKAP, PAD, pembayaran, dan transaksi ledger memiliki tabel serta perhitungan sendiri.
- Rincian mapping, aturan bisnis yang masih terbuka, dan cakupan pengujian tersedia di [docs/IMPLEMENTASI.md](docs/IMPLEMENTASI.md).

## Pengujian

~~~powershell
.\test.ps1
# Lakukan sebelum pengujian PostgreSQL bila belum ada server lokal aktif.
npm.cmd run db:local
# Jalankan pada terminal lain saat database lokal aktif.
.\test.ps1 -Postgres -ReconcileSources
~~~

Pengujian API standar menggunakan database SQLite sementara. Opsi PostgreSQL membuat database uji yang terisolasi pada loopback. Rekonsiliasi membaca file asli dan membandingkan jumlah baris, mata uang, tanda transaksi, total bertanda, dan kandidat duplikasi dengan database lokal. Playwright memulai server sendiri untuk alur yang menulis data uji.

Untuk uji browser read-only terhadap impor aktual, jalankan ONWRD, lalu set **ONWRD_UI_REAL_URL** pada terminal pengujian ke URL loopback aplikasi dan jalankan **npm.cmd run test:e2e**. Pengujian aktual memakai akun bootstrap lokal selama kata sandi awal masih aktif.

## Neon PostgreSQL dan Vercel

1. Setelah persetujuan perusahaan, buat database dan role pada Neon. Salin **.env.example** menjadi **.env** untuk konfigurasi lokal. Atur **DATABASE_URL** ke endpoint pooled dengan TLS dan **DIRECT_DATABASE_URL** ke endpoint langsung untuk migrasi. Untuk demo gunakan koneksi terpisah.
2. Jalankan migrasi melalui **.\.venv\Scripts\python.exe -m alembic upgrade head**, lalu buat admin awal secara interaktif dengan **.\.venv\Scripts\python.exe -m onwrd.cli bootstrap**. Workstation dapat memakai **postgresql+pg8000://** dengan validasi sertifikat TLS bila driver native psycopg diblokir. Untuk URL yang mewajibkan channel binding, gunakan psycopg.
3. **Gunakan root repositori sebagai Root Directory dan FastAPI sebagai Framework Preset.** **vercel.json** menjalankan build Vite ke **frontend/dist**. **app.py** mengekspor aplikasi FastAPI yang menyajikan build statis di **/** dan REST API di **/api/** pada origin yang sama. Biarkan Output Directory Vercel mengikuti preset FastAPI. Vite hanya diperlukan saat pengembangan dan build. Atur variabel database pada pengaturan Vercel. Runtime cloud menggunakan koneksi **NullPool** dengan endpoint pooled. Bootstrap akun dan migrasi dilakukan dari workstation atau proses CI terotorisasi.
4. Impor file internal ke server jarak jauh membutuhkan persetujuan transfer. Bila disetujui, aktifkan **ONWRD_ALLOW_REMOTE_IMPORT** untuk proses impor workstation. Workbook, database lokal, rahasia, dan artefak build diabaikan Git.

Vercel Hobby dibatasi untuk penggunaan pribadi atau nonkomersial. Penggunaan operasional perusahaan membutuhkan validasi kelayakan paket dan persetujuan pengelolaan data internal. Konfigurasi deployment dipertahankan. Perubahan transformasi ini masih berada di branch pengembangan lokal. Rilis dan migrasi skema terbaru mengikuti panduan persetujuan.

- [Vercel Terms of Service](https://vercel.com/legal/terms)
- [FastAPI on Vercel](https://vercel.com/docs/frameworks/backend/fastapi)
- [FastAPI frontends and static files](https://vercel.com/changelog/fastapi-frontends-and-static-files-served-from-the-cdn)
- [Neon connection strings](https://neon.com/docs/connect/connect-from-any-app)
- [Neon plans](https://neon.com/docs/introduction/plans)

## Legalitas pelanggan dan Surat Tugas TKDN

Dari **Pelanggan & Kontak**, gunakan **Edit profil**, **Alamat**, dan **File legalitas** pada baris perusahaan. Admin dan Business Development dapat menyimpan beberapa alamat per pelanggan dan mengelola register NIB, NPWP, akta, serta dokumen lainnya. Unggah PDF, JPG, atau PNG maksimal 2 MiB sebelum menandai dokumen sebagai terverifikasi. Unggahan baru menyimpan versi terdahulu dan mengembalikan status verifikasi.

Dari order TKDN atau **Tim & Surat Tugas**, buka **Surat Tugas TKDN**. Admin dan Koordinator dapat mencatat satu surat untuk Opening Meeting dan satu untuk Verifikasi Lapangan pada setiap order. Tambahkan verifikator dari penugasan Assessor atau Verifikator pada order yang sama. Jam aktual dan FTE tetap dicatat melalui penugasan dan log aktivitas. Gunakan lampiran untuk menyimpan surat dari format resmi yang berlaku.

Fitur ini memerlukan migrasi skema `0015`.

## Demo evaluasi menu

Demo evaluasi memakai salinan snapshot BIU di PostgreSQL lokal dan contoh berlabel **DEMO**. Nilai order contoh memakai median nilai bersih invoice IDR yang tersedia per layanan, dengan median portofolio sebagai cadangan. Data historis dan sumber FTE berasal dari snapshot BIU. Akun evaluasi dibuat khusus untuk mode demo.

1. Dari CMD pertama di root ONWRD, jalankan PostgreSQL lokal dengan `node scripts\local-postgres.mjs`.
2. Dari CMD kedua, siapkan salinan dan skenario dengan `.venv\Scripts\python.exe -m scripts.evaluation_demo seed`. Skrip memakai cadangan skema 0004 terbaru di `.local/biu` dan juga menerima `--snapshot <file.zip>`. Pengulangan perintah mempertahankan data evaluasi yang sudah ada.
3. Pastikan `npm run build` sudah menghasilkan file React. Jalankan `start-evaluation.cmd` dan buka `http://127.0.0.1:8018/`. Kredensial admin ada di `.local/demo-evaluasi/login.txt`.

Cari `DEMO-PIK-TKDN-02` untuk contoh order Invoicing dan `DEMO-PIK-TKDN-03` untuk tim multi-PIC dan multi-Assessor. Sampel tambahan mencakup PIK non-TKDN, KSP, BTBR, MIN, dan LSI. Ringkasan dan ID order tersedia di `.local/demo-evaluasi/ringkasan.json`.
