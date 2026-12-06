# Revisi operasional ONWRD

## Draf, registrasi ERP, dan Project Tracking

Order baru tanpa nomor ERP memperoleh nomor sementara `DRAFT-xxxxxx`. Edit order untuk mencatat ERP yang terbit. ID order, tim, produk, dokumen, dan histori tetap tertaut. Form menyimpan alamat perusahaan dan lokasi proyek secara terpisah. Jumlah jenis produk menghitung nama katalog atau nama produk yang dinormalisasi pada setiap order.

Dashboard draf menampilkan nomor sementara, pelanggan, dan personel. Status **Open ERP, belum mulai** memakai nomor ERP yang sudah dicatat selama pelaksanaan belum dimulai. Pekerjaan aktif memiliki bukti operasional berupa tanggal mulai atau selesai tahap pelaksanaan atau hasil. PIC menandai tanggal tersebut dengan aksi tahap. Lampiran bukti dapat diunggah melalui Dokumen bukti tahap. Order sumber yang tidak memiliki pencatatan operasional tetap tersedia pada kategori historis.

Workflow non-TKDN memakai urutan Open ERP, SPH, penentuan personel, pelaksanaan, draf hasil, hasil terbit, proforma opsional, PAD atau invoice, lalu tutup order. Aksi **Lanjut tahap** menyelesaikan tahap berjalan dan membuka tahap wajib berikutnya dalam satu transaksi. Proforma dapat dimulai atau dilewati dengan alasan. Tahap terbit memerlukan nomor dan tanggal dokumen hasil. Riwayat order yang telah terikat pada versi workflow lama tetap bisa dibuka.

Tenggat draf TKDN memakai H+5 hari kerja setelah survei akhir. Tanggal aktual menggantikan tanggal rencana ketika tersedia. Tenggat unggah SIINas memakai H+5 sejak dokumen siap unggah. Hari kerja mencakup Senin sampai Jumat dengan pengecualian libur nasional dan cuti bersama. Jadwal bawaan tersedia untuk 2026 dan 2027 sesuai [SKB 2026](https://kemenkopmk.go.id/node/5862) dan [SKB 2027](https://data-jdih.menpan.go.id/dokumen/2026skb002.pdf#page=4).

## Kesiapan tagih dan aging

Posisi pekerjaan mengikuti Project Tracking. Bukti invoice formal atau transaksi sumber dapat dibuka dari order yang sama. Ringkasan kesiapan tagih muncul sejak tahap draf hasil. Laporan dan sertifikat dapat diberi status **Tanpa masa berlaku**, **Berlaku sampai tanggal**, atau **Belum diketahui** sesuai dokumen.

DP dihitung dari pembayaran yang tercatat pada tagihan DP. Sisa kontrak = nilai kontrak dikurangi seluruh pembayaran yang tercatat. Perhitungan piutang non-TKDN membutuhkan tahap invoice dan invoice terbit, mulai satu hari kalender setelah penerbitan. Klaim TKDN tersedia saat sertifikat terbit. Umur piutang mengikuti tanggal invoice terbit dan umur PAD mengikuti tanggal PAD terbit. Finance dapat mencatat atau mengoreksi tanggal terbit pada PAD yang sudah disetujui.

Kelompok usia adalah 0–<3 bulan, 3–<6 bulan, 6–<12 bulan, 1–<2 tahun, 2–3 tahun, dan >3 tahun. PAD disetujui yang sudah berumur enam bulan ditandai untuk ditinjau. Menu keuangan membuka record terkait order yang sama untuk koreksi. Nilai transaksi historis dipertahankan sebagai bukti sumber, termasuk koreksi negatif.

## FTE aktual dan penugasan

**FTE aktual per personel = jam aktivitas yang disetujui ÷ (8 × hari kerja pada periode filter).** Periode dengan hari kerja yang belum dapat ditentukan menampilkan FTE kosong. Aktivitas yang belum disetujui tidak menyumbang jam. Order yang memiliki bukti dikerjakan dihitung satu kali per orang pada periode, meski personel memiliki beberapa ST atau aktivitas pada order itu. Konfirmasi pelaksanaan ST atau log aktivitas memberi bukti partisipasi. Jumlah order dengan jam belum lengkap tersedia di samping FTE.

Workload menampilkan FTE aktual dan detail per order, jadwal penugasan, aktivitas aktual, poin penugasan, serta ringkasan sumber TKDN. Filter workload aktual diisi dengan mengetik. Ketika draf siap cetak, alokasi beban aktif dilepas. Jam yang sudah disetujui dan histori penugasan tetap tersedia. Ringkasan FTE sumber TKDN mengikuti kolom aktual atau estimasi pada workbook. Poin alokasi aktif, pengalaman, dan syarat kompetensi tetap menjadi komponen rekomendasi. Form juga menampilkan FTE aktual bulan berjalan dan akumulasi jumlah pekerjaan.

## Form order dan rekomendasi personel

Kartu PIC dan Assessor menggabungkan poin alokasi aktif, histori pekerjaan selesai, dan kompetensi yang tercatat. Default bobot rekomendasi adalah 40% ketersediaan, 35% pengalaman, dan 25% kompetensi. Poin order baru memakai bobot sedang dari kebijakan workload. FTE aktual bulan berjalan tetap menunjukkan jam yang disetujui dibandingkan dengan jam standar.

Persyaratan master mengikuti jasa, jenis pekerjaan, produk, dan peran. Tambahan dalam form disimpan pada order melalui migrasi aditif `0013` dan dipakai saat validasi Surat Tugas serta penilaian cakupan kompetensi. Prioritas utama memerlukan beban tercatat yang masih memungkinkan, kompetensi sesuai, dan produk yang dipetakan. Kartu menandai rekam data yang belum tersedia. Pemilihan PIC dan Assessor dilakukan oleh pengguna.

Pelanggan, peluang, dan SPH dikelola dari Order Pekerjaan melalui Input Pelanggan & Peluang sesuai hak akses. Pelanggan & Peluang menampilkan data komersial dari sumber yang sama.

## Navigasi dan bukti pekerjaan

Struktur tujuh menu mengikuti workbook rencana perbaikan dan penyesuaian yang disepakati. Detail order membuka produk, permohonan SIINas, dokumen, dan riwayat terkait. Kalender personel menampilkan rencana dari order dan Surat Tugas, serta target draf TKDN H+5 bila tanggal dan kalender tersedia. Migrasi aditif `0012` menyimpan lampiran ST dan bukti kompetensi dengan hubungan ke record induk dan pembatasan akses yang sama.

Beban Kerja & FTE memakai jam aktual disetujui. Kartu pegawai menunjukkan persentase kapasitas, akumulasi pekerjaan, dan sisa jam standar. Data Personel menampilkan persentase untuk bulan berjalan. Cuti personel dan FTE rencana berada di luar tampilan kerja yang disepakati.

Pusat Upload Data dan tombol Upload Excel pada menu input berbagi validasi yang sama. Ekspor tahap memuat ID dan versi tahap untuk memperbarui tanggal, target, PIC, atau catatan tanpa membuat tahapan baru. Perubahan status tetap mengikuti workflow melalui aksi tahap. Demo SQLite menerima workbook uji melalui browser, sementara importer workbook sumber tetap memakai dataset utama sesuai pengaturan akses.

## Master, akses, dan penerapan

Master layanan memakai portofolio, subportofolio, dan jasa. Unit bertipe Cabang atau UP dan mencakup Cabang Semarang, UP Kudus, serta UP Surakarta. Akses akun dapat dibatasi berdasarkan unit, portofolio, dan personel terkait. Tetapkan cakupan sesuai master personel dan order yang sudah diverifikasi. Daftar dan ekspor memakai batas 20.000 record per file.

Migration Alembic `0006` menambah struktur tanpa mengosongkan data, mengubah akun, atau menjadwalkan impor. Tabel lokasi sumber dan nilai finansial historis dipertahankan. Pemetaan nomenklatur PIK, personel dan kompetensi terbaru, pengelompokan order UP, serta histori jam aktual memerlukan sumber yang disahkan. Ketiadaan data pendukung terlihat pada menu terkait.

Uji lokal memakai database sementara dan salinan evaluasi PostgreSQL yang terpisah. Migrasi production dan pengosongan data di Neon adalah dua operasi terpisah. Skrip pengosongan memerlukan penyesuaian terhadap skema akhir serta persetujuan eksekusi tersendiri.

## Hasil pengujian

Build Vite berhasil. Suite backend lulus 25 tes pada SQLite dan 25 tes pada PostgreSQL sementara. Pengujian terfokus diulang setelah penautan sertifikat lama ke rincian order. Playwright lulus lima skenario pada database browser sementara dan dua skenario pada salinan evaluasi PostgreSQL. Skenario browser meliputi 21 rute menu, layout mobile, ekspor, multi-PIC dan Assessor, registrasi draf, dashboard historis, serta drill-down FTE aktual.

Migrasi salinan evaluasi dari `0005` ke `0006` mempertahankan jumlah order (36.301), akun (1), personel (109), transaksi sumber (79.472), dan penugasan (38). Pratinjau lokal memakai FastAPI dan React yang sudah dibangun dengan satu origin. Migrasi Neon production dari 0005 ke 0006 diverifikasi pada 6 Desember 2026. Jumlah record utama dan nilai ledger cocok dengan cadangan sebelum migrasi.
