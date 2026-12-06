# 05. Navigasi ONWRD

Navigasi mengikuti kolom menu pada sheet `rencana perbaikan` dalam workbook RENCANA PERBAIKAN SISTEM dan keputusan operasional sesudahnya.

| Menu utama | Isi |
| --- | --- |
| Dashboard | Ringkasan Cabang, Monitoring Operasional, dan Ringkasan Keuangan. |
| Order Pekerjaan | Daftar Order & Buat Order, Input Pelanggan & Peluang, Tim & Surat Tugas, Progres Pekerjaan, Sertifikat / Hasil Pekerjaan, dan Ringkasan Keuangan Order. |
| Personel & Workload | Data Personel, Kompetensi & Brevet, serta Beban Kerja & FTE. |
| Keuangan | Invoice & Pembayaran, serta Pendapatan & RKAP. |
| Pelanggan & Peluang | Pelanggan & Kontak, serta Pipeline & SPH untuk meninjau data. Gunakan Input Pelanggan & Peluang untuk pembaruan sesuai izin akun. |
| Laporan | Operasional, Personel, dan Keuangan dengan pilihan periode dan portofolio serta ekspor XLSX. |
| Administrasi | Master Layanan & Workflow, Standar Jam & Kalender, Pengguna & Hak Akses, Audit & Riwayat Impor, dan Pusat Upload Data. |

## Alur pekerjaan

- Draf mendapat nomor sementara dan tampil pada tabel yang memuat nomor, pelanggan, dan personel. Draf tanpa tanggal order mengikuti tanggal pembuatan dalam WIB. Edit order yang sama ketika nomor ERP tersedia. Order yang sudah tercatat ERP dan belum memiliki bukti pelaksanaan tampil pada kategori Open ERP, belum mulai.
- Pilih layanan, jenis pekerjaan, dan produk untuk melihat kartu rekomendasi PIC serta Assessor. Tambahkan persyaratan kompetensi khusus pada order bila diperlukan.
- Buka produk, dokumen, kendala, dan rincian keuangan dari detail order. Permohonan SIINas tersedia untuk pekerjaan TKDN yang memerlukan SIINas. Progres mengikuti versi workflow jasa. PIC/Admin dapat mencatat tahap melalui aksi, dengan unggah bukti opsional. Impor XLSX memperbarui tanggal, target, PIC atau catatan tahap berdasarkan ID dan versi tahap yang diekspor.
- Tim & Surat Tugas menampilkan jadwal berwarna per personel serta unggah dokumen ST. Target draf TKDN pada kalender berasal dari survei akhir ditambah lima hari kerja. Data Personel menggunakan persentase beban terukur. Beban Kerja & FTE menampilkan jam disetujui, FTE aktual, jumlah order unik, sisa jam standar dan rincian pekerjaan.
- Data Personel memakai roster BIU setelah workbook SDM diimpor. Filter jabatan, portofolio sumber SDM, dan jenis jasa mengikuti klasifikasi pegawai. Pada Beban Kerja & FTE, tab **FTE & Workload Workbook** menampilkan order unik per pegawai, jam sumber, dan FTE bulanan dari baris yang dapat direkonsiliasi.
- Register hasil menampilkan order, pelanggan, alamat, tanggal order, dan dokumen menurut tanggal kedaluwarsa terdekat. Hasil tanpa masa berlaku memakai status eksplisit. Unggah hasil dan edit data mengikuti izin akun.
- Ringkasan Keuangan Order memakai tahap dari Progres Pekerjaan. Data menunjukkan prognosa PAD, penerimaan pembayaran, piutang, dan klaim TKDN dari bukti terkait. Buka rincian untuk mengoreksi catatan. PAD yang mendekati enam bulan menampilkan sisa hari dan penanda tinjauan setelah tenggat.
- Tombol Upload Excel pada menu input dan Pusat Upload Data membuka proses pemetaan, preview, dan validasi yang sama. Ekspor daftar memakai batas 20.000 record. Laporan Personel UI dan ekspor XLSX membaca agregasi dan filter yang sama.

Tautan lama untuk produk, SIINas, dokumen, dan PAD tetap dapat dibuka. Administrator menentukan akses resource dan cakupan unit, portofolio, atau personel. Demo lokal menggunakan SQLite dan contoh data uji.
