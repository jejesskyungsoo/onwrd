# 03. Rencana implementasi

| Fase | Pekerjaan | Pemeriksaan penerimaan |
| --- | --- | --- |
| 0 · Audit | Inventaris repo dan workbook, branch pengembangan, baseline, rencana cadangan | Build React, SQLite sementara, pengujian UI, pemeriksaan target database. |
| 1 · Penguatan inti | Master portofolio, site, register order, kompetensi, estimasi aktivitas, Excel dan navigasi | Migrasi aditif, CRUD dengan FK dan scope, FTE dihitung dari hari dan jam seperiode, reimport tanpa duplikasi. |
| 2 · Business continuity | Customer 360°, lifecycle sertifikat, kalender expiry, tindak lanjut | Renewal unik, nomor sertifikat dan order dapat ditelusuri, histori lama dapat dibuka. |
| 3 · Commercial intelligence | Pipeline, pengembangan akun, aturan eligibility dan pemetaan wilayah | Transisi teruji, peluang tanpa bukti diberi status, koordinat tervalidasi, denominasi pasar kosong jika sumber belum ada. |
| 4 · Financial intelligence | Backlog, biaya, forecast statistik dan bottom-up, skenario dan snapshot | Periode dan currency konsisten, nilai koreksi bertanda, tidak menghitung ganda order/pipeline, backtest tanpa leakage. |
| 5 · Integrasi | Dashboard, action center, role, rekonsiliasi, dokumentasi | Hak akses backend diuji, alert terdeduplikasi, laporan interoperabel, build dan browser lokal lulus. |

Gunakan revision baru setelah `0006`, jalankan migrasi dan tes pada database sementara. Untuk rilis kemudian, ambil snapshot dan verifikasi revisi serta hitungan record. Cadangan harus dapat dipulihkan pada database uji sebelum digunakan untuk pemulihan production. Persetujuan rilis diberikan terpisah.

Sumber utama order adalah sistem operasional, pendapatan dan invoice dari Finance, personel dari SDM, dan masa berlaku dari dokumen penerbit. Data asumsi workload, tindak lanjut, serta peluang disimpan pada ONWRD dengan jejak pencatatan. Pemeriksaan sumber dilakukan secara lokal.
