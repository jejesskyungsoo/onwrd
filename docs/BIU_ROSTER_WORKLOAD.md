# Impor roster dan workload BIU

Buka **Personel & Workload → Data Personel** untuk melihat jabatan, portofolio sumber SDM, dan jenis jasa. Roster memakai baris organisasi Bidang Inspeksi Umum Cabang Semarang di sheet ORGANIK. Sheet REGULER mencocokkan NPP dan melengkapi kolom yang kosong. Klasifikasi sumber tetap terlihat ketika nomenklatur aplikasi belum dipetakan.

Tab **FTE & Workload Workbook** membaca batch terbaru dan menjadi tampilan awal setelah impor. Satu durasi dari workbook diambil satu kali walaupun baris memuat dua nomor order. Rekap order menghitung setiap nomor ERP unik sekali per pegawai. Waktu per unit, jumlah unit, total menit, dan FTE harus cocok dengan hasil formula tersimpan. Sumber kapasitas adalah nilai cache Asumsi!C11. Catatan yang belum memiliki bulan atau durasi tetap terlacak. FTE aktual ONWRD menggunakan jam aktivitas yang disetujui dan kalender kerja.

Pelatihan dicocokkan menggunakan NPP. Register menyimpan nama kegiatan, periode, penyelenggara, dan status sertifikat yang tercatat. Kompetensi untuk pemeriksaan Surat Tugas mengikuti register kompetensi. Proses impor membaca kolom terpilih dari ketiga workbook dan menggunakan transaksi tunggal.

## Menjalankan di database uji lokal

Terapkan migrasi `0014` pada database uji. Dari CMD dengan venv aktif, set `ONWRD_STAFF_DB_URL` ke URL database uji yang telah diperiksa, lalu jalankan perintah berikut menggunakan path file yang sesuai.

```bat
python -m scripts.run_biu_staff_import --fte "FTE.xlsx" --organik "Data Pegawai dan Pelatihan Organik Okt (for Mbak Hana) (1).xlsx" --komposisi "KOMPOSISI PEGAWAI 2026.xlsx"
```

Perintah menampilkan dry run dan mengembalikan transaksi. Tambahkan `--apply` untuk menyimpan batch ke database uji. Ulangi dengan berkas identik untuk memeriksa idempotensi. Cadangan lokal dan laporan yang memuat data internal disimpan pada area `.local` proyek.
