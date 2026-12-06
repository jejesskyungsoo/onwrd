# 01. Assessment sistem ONWRD

Baseline `a1cb7db` pada 6 Desember 2026. Branch pengembangan `codex/pengembangan-intelligence`. Penilaian mencakup source, migrasi, pengujian otomatis, dan inventaris sumber lokal. Status fitur berlaku untuk baseline.

| Area audit | Status | Bukti dan gap |
| --- | --- | --- |
| Struktur dan dependensi | FUNCTIONAL | React 19, Vite 8, FastAPI, SQLAlchemy, Alembic, PostgreSQL. Node, Python venv, dan lockfile tersedia. |
| Halaman, navigasi, route | PARTIALLY FUNCTIONAL | Tujuh kelompok dan rute hash berjalan. Executive, operasional, dan komersial belum memiliki dashboard tersendiri. |
| API dan modul backend | FUNCTIONAL | FastAPI REST, CRUD berbasis metadata, validasi khusus modul, pagination, aksi tercatat dalam audit. |
| Skema dan relasi | PARTIALLY FUNCTIONAL | Skema `0006` punya FK order, tim, hasil, PAD, invoice, dan pembayaran. Site pelanggan, siklus renewal, dan snapshot forecast masih diperlukan. |
| Alembic dan persistence | FUNCTIONAL | Rantai `0001–0006` lulus pada baseline SQLite. Rilis terakhir menerapkan skema `0006` pada Neon setelah validasi cadangan. |
| Order dan penugasan | FUNCTIONAL | Satu register, draf ke ERP, multi-personel, beberapa produk, ST, tahapan, arsip, dan rekam audit. |
| Portfolio dan jasa | PARTIALLY FUNCTIONAL | Master jasa, subportofolio, dan unit tersedia. Kode portofolio aktif dan pilihan dashboard masih tertanam di kode. |
| Workload dan kapasitas | PARTIALLY FUNCTIONAL | Jam aktual disetujui, distinct order, FTE, rencana harian, kalender dan ST tersedia. Estimasi aktivitas, pemerataan, dan kapasitas terproyeksi belum terpadu. |
| Personel dan kompetensi | PARTIALLY FUNCTIONAL | Syarat layanan dan validitas periode diuji ketika ST disetujui. Pelatihan dan brevet masih di satu register historis. |
| Sertifikat pelanggan | PARTIALLY FUNCTIONAL | Masa berlaku, bukti hasil, serta relasi order/produk tersedia. Renewal, penanggung jawab akun, dan riwayat siklus masih diperlukan. |
| Pelanggan dan peluang | PARTIALLY FUNCTIONAL | Master, kontak, prospek, SPH, tindak lanjut, Kanban dan konversi order tersedia. Customer 360°, geocoding tervalidasi, dan kelayakan jasa belum tersedia. |
| Analitik finance | PARTIALLY FUNCTIONAL | Ledger bertanda, pengakuan resmi, target, PAD, invoice, pembayaran dan snapshot prognosa tersedia. Forecast statistik, pipeline tertimbang, backlog dan biaya proyek perlu pengembangan. |
| Impor dan rekonsiliasi | PARTIALLY FUNCTIONAL | Excel browser mendukung tiga dataset, pemetaan dan preview transaksional. CLI terpisah menangani workbook historis dan LHU. Upsert browser dan perluasan template belum tersedia. |
| Auth, role, dan scope | PARTIALLY FUNCTIONAL | Argon2, cookie sesi, pembatasan login dan scope unit/portofolio/personel tersedia. Role berdasarkan definisi aplikasi. Perlu role minimum dan administrasi kebijakan. |
| Security | NEEDS VALIDATION | CRUD memakai parameter SQL. Akses file dan scope diuji. Perlu regresi otorisasi pada endpoint baru dan tinjauan paket sebelum rilis. |
| Data aktual | NEEDS VALIDATION | Enam workbook sumber terinventaris. Kesiapan lokasi, biaya, peluang, dan masa berlaku harus ditentukan dari sumber resmi per record. |
| Deployment | FUNCTIONAL | Vercel melayani React statis dan FastAPI pada satu origin. Prod sebelumnya terverifikasi pada rilis `a1cb7db`. Pengembangan ini memakai target lokal terpisah. |
| Bug dan risiko | PARTIALLY FUNCTIONAL | Cache shell lama pernah memberi layar putih setelah deploy. Rute frontend bisnis diuji secara terpisah dari health API. |
| Pengujian | FUNCTIONAL | Baseline build Vite berhasil. Pytest SQLite lulus 25 kasus mencakup persistence, otorisasi, finansial, impor dan workflow. Playwright lulus lima tes pada browser sementara. Dua kasus salinan PostgreSQL memakai mode tersendiri. |

Audit ini menggunakan repo yang dimiliki pengguna. Dataset produksi dan workbook sumber disimpan di lokasinya selama pengembangan ini.
