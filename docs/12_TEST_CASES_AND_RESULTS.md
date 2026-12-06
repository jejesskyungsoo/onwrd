# 12. Pengujian dan hasil

Pengujian memakai database sementara, fixture QA, dan demo sintetis pada 6 Desember 2026. Koneksi PostgreSQL integrasi memakai loopback. Berkas dan basis data produksi berada di luar pengujian ini.

## Ringkasan yang dijalankan

| Pemeriksaan | Hasil |
| --- | --- |
| Baseline sebelum transformasi | 25 tes API SQLite lulus. Build React berhasil. Playwright 5 lulus dan 2 dilewati pada profil disposable. |
| Backend SQLite | 34 lulus pada rangkaian penuh. Dua uji Commercial lulus setelah penambahan umur peluang dan nilai per jasa. |
| Backend PostgreSQL | 33 lulus saat integrasi fase 0–5. Lima uji regresi Excel, kapasitas dan governance serta dua uji Commercial lulus setelah penyempurnaan terkait. |
| Upgrade PostgreSQL berisi record lama | Dari `0006` ke `0011` pada database sementara. Order ERP selesai, jurnal negatif, dan akun fixture bertahan. Konfigurasi ambang sertifikat tersedia. |
| Vite | Build produksi berhasil. `frontend/dist` menyajikan React dan aset statis pada origin FastAPI. |
| Playwright Edge akhir | 6 skenario lulus termasuk satu pengulangan yang lulus. Pengujian mengunjungi 21 halaman dan menguji mobile, pencarian/ekspor, multi-PIC/Assessor, ERP, Customer 360°, umur peluang per jasa, peta kosong, snapshot dan kualitas data. Dua skenario dilewati karena memerlukan snapshot workbook aktual lokal. |
| Demo | Boot migrasi dan seed terisolasi berhasil. Health SQLite, halaman dan aset, login, order unik contoh, jam/FTE dua personel, sertifikat renewal, pipeline, benchmark statistik dan kualitas data diverifikasi melalui HTTP loopback. |

## Skenario dan bukti

| Area | Alur teruji | Bukti |
| --- | --- | --- |
| Order dan workflow | Draf menjadi ERP pada ID yang sama, validasi dependensi, produk, dokumen opsional, pembatalan sesuai role, request konkuren, edit dengan version. | `test_onwrd.py`, `test_operational_review.py`, `test_personnel.py`, browser. |
| Workforce | Tim multi-peran, rekonsiliasi alokasi, FTE aktual/estimasi, jam rencana, hari kerja, overlap exception, periode, sensitivitas dan kompetensi wajib. | `test_intelligence_core.py`, `test_fte_workload.py`, `test_operational_review.py`, browser. |
| Sertifikat dan kompetensi | Kalender expiry, masa berlaku, pembuatan renewal unik, konversi ke ERP existing, riwayat sertifikat dan perbedaan bukti training/brevet. | `test_business_continuity.py`, `test_intelligence_core.py`, `test_onwrd.py`. |
| Customer dan Commercial | Profil, bukti kelayakan dan hard requirement, customer cohort, koordinat tervalidasi, konversi, umur peluang dan nilai peluang tertimbang per jasa. | `test_business_continuity.py`, `test_commercial_intelligence.py`, browser. |
| Finance | PAD, invoice dan pembayaran, jurnal bertanda, rekonsiliasi RKAP bulanan/tahunan, backlog tanpa hitung ganda, benchmark tanpa target bocor, WAPE denominator nol, biaya berkondisi dan penyimpanan snapshot. | `test_onwrd.py`, `test_biu.py`, `test_forecast_intelligence.py`, browser. |
| Impor dan keamanan | Template XLSX, preview rollback, duplicate dalam workbook, batch yang dapat diulang, kunci bisnis, lineage, nilai negatif, Viewer, cakupan API dan pembatasan resource turunan. | `test_onwrd.py`, `test_intelligence_core.py`, `test_intelligence_governance.py`. |
| Action Center | Deduplikasi rule key, resolusi memerlukan catatan, peran terbatas dan tautan entitas. | `test_intelligence_governance.py`, browser. |

Regresi yang ditemukan selama verifikasi mencakup fixture Excel yang membuat arsip ZIP baru saat menguji file identik, selector label sektor yang menjadi ambigu, tombol untuk membuka detail snapshot, dan fixture nama penanggung jawab pada demo. Fixture dan skenario diperbaiki lalu diverifikasi ulang. Skenario multi-PIC melampaui timeout 30 detik pada satu rangkaian dan lulus dalam 17,6 detik saat diulang dengan batas 60 detik. Backend mengeluarkan satu peringatan deprecation dari Starlette TestClient/httpx. Tidak ada dependency runtime baru yang diperlukan oleh fitur intelligence.

Validasi acceptance dengan data resmi, pemeriksaan kapasitas dan biaya oleh pemilik proses, serta smoke test deployment Vercel tetap menjadi tahap rilis lanjutan.


## Perombakan menu sesuai rencana perbaikan

Vite berhasil membangun React. SQLite lulus 38 tes backend. Tiga tes terfokus lulus pada PostgreSQL loopback dengan migrasi aditif `0012`, meliputi lampiran Surat Tugas/brevet, impor progres berversi, register hasil, H+5 TKDN, dan laporan Excel.

Playwright Edge lulus tujuh skenario, meliputi 19 tujuan navigasi, rute produk kontekstual, form pelanggan, draf ERP, multi-PIC/Assessor, register hasil, kalender dan unduhan Excel. Dua skenario berbasis snapshot workbook aktual dilewati. Demo lokal di port 8022 menerapkan `0012` pada SQLite, melanjutkan akun dan data demo yang sudah ada.
