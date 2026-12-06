# 10. Pemetaan data Excel

Audit lokal membaca seluruh worksheet dari enam workbook yang tersedia di `FILES`. File lock `~$` dilewati. Temuan struktur dan mapping ini tidak menyertakan nama personel, pelanggan atau nominal internal dari baris sumber.

| Workbook | Sheet, header dan isi | Kunci dan perlakuan |
| --- | --- | --- |
| PENDAPATAN NOMER ORDER 2021-2026.xlsx | `Sheet1`, header pertama, 79.472 baris dari 26 unit, periode 2021–2026. Kolom order, invoice, tipe transaksi, tanggal, mata uang, nilai, unit dan kode perkiraan. | `revenue_ledger` dengan batch, baris dan fingerprint. 79.463 IDR, 9 USD, 6.426 negatif, 9 tanpa nomor order dan 5.012 kandidat persamaan persis. Kandidat perlu review. Akun dan jenis transaksi perlu mapping Finance. |
| WORKLOAD FTE.xlsx | `Sheet1`, 8 baris berisi termasuk header, 14 kolom. Personil, Order, Klien, Pekerjaan, Porto dan kolom bantuan. | `workload_reference` atau referensi terhadap order/personel setelah review. Nomor dan nama perlu dipadankan ke ID. Bukti durasi masih perlu sumber yang sah. |
| DAFTAR BREVET DARI MBA NURRINA.xlsx | `Sheet2`/`Sheet4`/`Sheet5` berisi data utama kompetensi dengan header pada baris 2/3 dan periode 2023–2026. `Sheet6` berisi register pelatihan/NPP dengan 121 baris termasuk header. `Sheet3` berisi 10 baris penghargaan. `Sheet1` berisi 3 baris ringkasan. | NPP/ID personel menjadi acuan. `competencies` memakai validitas, bukti dan mapping jasa. `training_records` terpisah. Penghargaan dan ringkasan sebagai acuan, belum menjadi dasar persetujuan ST. |
| LHU TEMPLATE NOV 02.12.26 06.45.xlsx | `ORC SOLO`, `ORC KDS`, `ORC SMG`, `ORC PARENT KONS`, `LKU SOLO`, `LKU KDS`, `LKU SMG`, `LKU KONSOLIDASI`, `ANGGARAN`, `orc biaya gab`, `progres Prognosa`, `catatan`, `BIAYA`, `KOMISARIS`, `Rekap`, `Sheet1`–`Sheet4`, `Sheet6`. Header/struktur per sheet. | Adapter `onwrd/lhu_import.py` memetakan laporan ORC bertingkat. Pilih cakupan unit atau konsolidasi, rekonsiliasi bulan/akun terhadap laporan Finance, dan pisahkan anggaran, biaya, aktual dan formula ringkasan. |
| TAHAPAN PROGRESS.xlsx | `Sheet1`, 3 baris berisi, 32 kolom. Tahapan pekerjaan dan referensi konfigurasi. | Referensi workflow sebelum validasi coordinator. |
| DESKRIPSI FITUR APLIKASI.xlsx | `Sheet1`, 22 baris berisi, 9 kolom. Kebutuhan menu dan alur. | `source_references` dan audit kebutuhan. |

Jenis sumber seperti SIMONIK, register sertifikat pelanggan, dan transaksi biaya proyek belum terlihat sebagai sumber independen pada inventaris ini. File yang mengisi profil/riwayat produksi perlu dipadankan dengan kunci resmi terlebih dahulu. Pemeriksaan lokal terbaru tidak mengimpor ulang workbook asli.

## Jalur impor

- Administrasi atau tab resource menyediakan template untuk 41 dataset yang memiliki jalur input umum. Daftar dan kunci lengkap ada di `onwrd/import_catalog.py`. Ledger sumber skala besar memakai adapter lokal. Akun, audit, status aksi resmi, snapshot, dan lampiran mengikuti workflow bertujuan khusus.
- Unduh template, isi referensi ID ONWRD, unggah `.xlsx`, pilih sheet, petakan kolom, validasi preview dan konfirmasi. Workbook browser dibatasi 3,5 MB, 5.000 baris dan 100 kolom per sheet. Error preview menampilkan hingga 40 rincian dan jumlah semua penolakan.
- Untuk upsert, isi seluruh kunci bisnis. ERP, nomor sertifikat, NPP, referensi jurnal atau kombinasi master tertentu dapat digunakan jika unik. Nama customer dan penugasan tanpa kunci resmi mengikuti insert dan review. Jangan mengisi bagian kosong upsert untuk menghapus nilai, gunakan edit terotorisasi.
- Jejak batch menyimpan checksum kombinasi file, sheet, mapping dan kebijakan. Jejak baris menyimpan nilai awal dari kolom yang dipetakan, hasil mapping, serta nilai record hasil. Workbook asli menyimpan formula dan kolom di luar mapping. Riwayat nominal memisahkan total sumber, hasil dan selisih per field IDR.
- Muat master sebelum child. Urutan umum unit/sektor/porto/jasa → customer/site/personel → order/produk/ST → aktivitas/hasil → Finance dan pipeline. Review penolakan dan hubungan antartabel sebelum impor ulang.
