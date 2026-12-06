# 17. Changelog transformasi ONWRD

Branch `codex/pengembangan-intelligence` dari baseline `a1cb7db`. Implementasi incremental pada repositori existing.

| Fase | Implementasi | Migrasi dan bukti |
| --- | --- | --- |
| 0 | Audit CLI, data, UI, skema, akses dan baseline. | `01–03`, baseline UI dan API. |
| 1 | Portofolio configurable, site, training, alokasi, kapasitas, Excel berjejak. | `0007`, `capacity.py`, `import_catalog.py`, `test_intelligence_core.py`. |
| 2 | Customer 360°, ambang expiry, renewal, pengembangan akun dan review customer. | `0008`, `continuity.py`, `continuity.jsx`, `test_business_continuity.py`. |
| 3 | Eligibility, lifecycle, pipeline, matched periods dan peta lokasi. | `0009`, `commercial.py`, `commercial.jsx`, `test_commercial_intelligence.py`. |
| 4 | Backlog, biaya, kontribusi, dua forecast, skenario dan evaluasi snapshot. | `0010`, `forecast.py`, `forecast.jsx`, `test_forecast_intelligence.py`. |
| 5 | Empat dashboard, Action Center, data quality, kebijakan akses, demo lokal dan dokumen. | `0011`, `governance.py`, `governance.jsx`, `test_intelligence_governance.py`, Playwright. |

## Kapabilitas yang memerlukan kelanjutan

- Mapping master layanan, customer sites dan bukti tetap perlu disahkan pemilik data. Market penetration dan market share membutuhkan denominator resmi. Peta yang tersedia adalah plot koordinat tervalidasi dengan filter lokal. Basemap/cakupan wilayah rinci memerlukan pemilihan sumber yang diizinkan.
- Kalender dan aturan kapasitas tersedia. Baseline TKDN dan jam standar layanan harus ditetapkan dari studi waktu atau histori sah. Pemakaian personel di luar ONWRD dan jarak perjalanan belum menjadi bobot peringkat. Matriks gap kompetensi lintas seluruh jasa dan pengelompokan training lanjutan belum menjadi panel tersendiri.
- Revenue model memakai empat kandidat statistik. Holt dan Holt-Winters masih tahap lanjut. Probabilitas peluang, jadwal pengakuan, kesesuaian klasifikasi biaya dan definisi PAD memerlukan validasi Finance. Model keuangan resmi memakai IDR. Perluasan invoice ke multi-currency, credit note eksplisit dan beberapa jendela pengakuan per order merupakan kelanjutan skema.
- Pipeline memuat delapan tahap, rekap konversi, umur peluang terbuka dan distribusi per jasa. Segmentasi pemasaran yang lebih rinci masih perlu pengembangan. Menetapkan bukti dan penyelesaian alert dilakukan melalui UI. Refresh tersedia dengan aksi pengguna, sedangkan scheduler/email belum dipasang.
- Impor workbook besar memakai jalur CLI. Akun, audit, lampiran, snapshot dan aksi pengakuan resmi memakai workflow khusus. Integrasi API ERP/Finance/SDM menunggu akses dan spesifikasi resmi.
- Status uji dan deployment dicatat pada [Catatan tes](12_TEST_CASES_AND_RESULTS.md) dan [Panduan deployment](15_DEPLOYMENT_GUIDE.md).
