# Implementasi dan validasi ONWRD

## Pemetaan workbook

| Sumber | Granularitas dan pemetaan |
| --- | --- |
| PENDAPATAN NOMER ORDER 2021-2026 | Satu sheet dengan detail transaksi per baris. Simpan nilai bertanda, mata uang, kurs, kode akun, tipe, unit, nomor invoice, nomor order sumber, dan ID pelanggan. Gunakan tanggal invoice untuk tren sumber. Kode order placeholder dan nomor yang tidak dapat dicocokkan tetap sebagai referensi sumber. |
| WORKLOAD FTE | Satu baris per personel dan pekerjaan pada bulan order. Mengisi baseline sumber, katalog TKDN PIK, pelanggan terkait, dan order yang memang tercantum. Bulan tidak diubah menjadi tanggal diterima. Alias personel baru terhubung ke NPP setelah verifikasi. |
| TAHAPAN PROGRESS | Satu sheet dengan 19 entri dalam baris 3. Simpan seluruh entri sebagai draf TKDN PIK dan referensinya. Dokumen fitur menyebut 17 tahap. Penetapan milestone dan anotasi memerlukan validasi sebelum publikasi. |
| DAFTAR BREVET DARI MBA NURRINA | File tersedia dengan nama tanpa akhiran (2). Tiga sheet pelatihan memuat NPP, unit, status, dan detail ketika tersedia. Catatan penghargaan serta sheet berformula disimpan sebagai referensi. Tanggal kedaluwarsa dan nomor sertifikat harus ditambahkan dari sumber yang sah. |
| DESKRIPSI FITUR APLIKASI | Satu sheet dengan 21 menu, aksi, filter, proses, hasil, tabel, dan peran. Disimpan sebagai referensi kebutuhan pengguna. |

## Aturan penghitungan

- **Pendapatan** menggunakan nilai bertanda. Semua baris sumber tersimpan, termasuk kandidat identik. Setelah kemunculan pertama, baris identik dikeluarkan dari statistik yang telah disaring sampai Finance menyelesaikan review. Jumlah sumber asli tetap tersedia untuk rekonsiliasi. Rekam klasifikasi per kombinasi kode perkiraan dan tipe transaksi sebelum menggunakan basis historis terpetakan. Basis jurnal dan basis historis ditampilkan terpisah agar jurnal atau pasangan PAD dan invoice tidak dijumlahkan dua kali. Statistik IDR dan USD dipisahkan. Kurs historis disimpan. Konversi memerlukan metode dan validasi Finance.
- **RKAP** bersumber dari target per portofolio dan awal bulan. Persentase dan selisih ditampilkan saat target dalam cakupan lengkap. Penghitungan laba memerlukan biaya untuk setiap jurnal dalam lingkup. Pertumbuhan jurnal memakai periode kalender tahun sebelumnya bila pembanding tersedia.
- **Pelanggan** dihubungkan menggunakan ID. Impor menggunakan kesamaan nama yang dinormalisasi spasi dan kapitalisasi. Variasi nama legal memerlukan pemetaan manual. Nomor order pada ledger menyokong drill-down dan filter. Workbook transaksi tidak menyatakan status ERP order, produk, atau progres, sehingga record tersebut berasal dari workbook operasional atau input aplikasi.
- **Workflow** versi terbit disalin ke order melalui referensi versi tetap. Tahap dan checklist yang dihasilkan mengikuti template versi tersebut. Langkah pendahulu harus selesai sebelum langkah berikutnya. Publikasi mencatat referensi persetujuan. SLA otomatis memerlukan jumlah hari terverifikasi dan kalender eksplisit tanpa tanggal kosong. Target SIINas diisi setelah pemicu regulator dikonfirmasi.
- **Personel** kompetensi wajib yang dikonfigurasi memerlukan nomor sertifikat dan masa berlaku yang mencakup penugasan. Konflik atau kapasitas yang diketahui kurang memerlukan alasan persetujuan. Jam aktual analitik hanya berasal dari aktivitas disetujui. Kapasitas berasal dari kalender dan jam personel dikurangi cuti/tugas lain. FTE operasional menggunakan parameter bulanan. Baseline sumber dan FTE yang tercatat tetap dilaporkan terpisah.
- **PAD dan tagihan** alur pengajuan, review, persetujuan, dan pengembalian tercatat. Prognosa mencakup pengajuan aktif tanpa tanggal aktual. Snapshot menyimpan cakupan filter. Pembayaran dan alokasi divalidasi terhadap tagihan serta PAD terkait. Uang muka memiliki jenis tagihan sendiri. PAD tidak menerbitkan jurnal pendapatan.
- **Demo** memakai database terpisah dengan akun dan master portofolionya sendiri. Data uji bisa diisi oleh pengguna untuk demonstrasi. Reset memerlukan kata konfirmasi, mempertahankan audit, dan tidak tersedia pada profile utama.

## Cakupan fitur dan pengujian

Semua menu memiliki pemeriksaan navigasi di Playwright. Tabel berikut menjelaskan pemeriksaan otomatis yang bermakna dan data yang masih menunggu input bisnis.

| Menu | Pemeriksaan fungsional dan data yang diperlukan |
| --- | --- |
| Dashboard | Health PostgreSQL, periode dan drill-down transaksi, pemisahan nilai sumber dari jurnal, KPI operasional, dan ekspor tanpa duplikasi. |
| Order Management | Relasi pelanggan/layanan, duplikasi ERP, edit versi, pembentukan tahap/checklist, dan impor ulang. |
| Permohonan SIINas | Validasi relasi dan layanan, input tanggal, arsip, serta status SLA. |
| Product Management | Validasi lingkup order/permohonan serta pencegahan duplikasi produk. Produk aktual menunggu input yang sah. |
| Project Tracking | Pendahulu, mulai/selesai/buka kembali, histori, SLA kalender, dan revisi workflow. |
| Document Control | Lampiran, unduh, approval, revisi baru, dan penghitungan checklist wajib. |
| Issue & SLA | Umur kendala dan penutupan. Hari kerja memerlukan data kalender. |
| Certificate Monitoring | Nilai dan tanggal, lampiran, serta expiry kosong. Pengingat tersedia di halaman sertifikat. |
| Personnel & Competency | Pencarian relasi personel, persyaratan kompetensi, masa berlaku, dan status pelatihan sumber. |
| Assignment & ST | Penugasan dan approval setelah syarat kompetensi terpenuhi. Peringatan konflik/kapasitas muncul bila data tersedia. |
| Workload Analysis | Jam rencana, actual approval, cuti, kapasitas, overload, dan FTE. |
| PAD Monitoring | Hak peran, alur persetujuan, histori, dan nilai forecast/aktual terpisah. |
| PAD Forecast | Agregasi per bulan dan penyimpanan snapshot untuk perbandingan. |
| Invoice & Payment | DP, alokasi, pembayaran, saldo, serta penolakan kelebihan/void ketika ada transaksi aktif. |
| Revenue Monitoring | Review duplikasi, klasifikasi, mata uang, forecast dan rekonsiliasi jurnal, target, selisih, serta biaya. |
| Customer Database | Form, pencarian, edit, histori order, kontak, dan ekspor. |
| Prospect Pipeline | Peluang tertimbang, tindak lanjut, SPH, serta konversi sekali. |
| Reports & Export | XLSX dari API sesuai hak akses dan filter. Nilai teks disimpan sebagai teks untuk ekspor yang aman. |
| Master Data | Publikasi/salinan workflow, kalender, master kompetensi, FTE, dan portofolio. |
| Users & Audit | Login/logout, penggantian kata sandi, penonaktifan akun, RBAC, dan audit append-only. |
| Import & Demo Settings | Pemetaan workbook, preview, rollback, impor ulang, dan reset database demo terisolasi. |

## Keterbatasan dan keputusan yang menunggu validasi

- Konfirmasi Finance diperlukan untuk klasifikasi akun, aturan konversi USD, duplikasi yang sah, dan pemuatan RKAP serta biaya resmi. Status transaksi aktual yang tersedia berasal dari workbook, sedangkan jurnal resmi memerlukan pengakuan Finance.
- Konfirmasi proses diperlukan untuk 17 tahap TKDN, dokumen wajib, pemicu SLA regulator, kalender hari kerja, dan workflow layanan portofolio lain.
- Baseline pilot belum menetapkan parameter jam FTE resmi atau persamaan alias dan NPP. Analitik yang bergantung pada data tersebut menampilkan status yang sesuai ketika belum tersedia.
- Lampiran tersimpan dalam database dengan batas 2 MiB per file. Batas paket, anggaran penyimpanan, dan kebijakan retensi harus ditinjau sebelum penggunaan cloud. Sediakan penyimpanan objek yang disetujui bila volume melampaui kebutuhan awal.
- Jalur Vercel dan Neon disiapkan sebagai konfigurasi. Pengujian lokal tidak menggantikan uji staging cloud, persetujuan perusahaan, atau penilaian ketentuan platform.


## Hasil uji lokal 29 November 2026

- Python 3.12.14 dari .venv lolos pemeriksaan dependensi pip. Build produksi Vite berhasil. Setup PowerShell berhasil menyalakan ulang PostgreSQL, memverifikasi migrasi, dan mengenali kelima impor sebelumnya.
- Sebelas pengujian Python lulus pada SQLite dan sebelas pada PostgreSQL lokal. Alembic berada pada revisi 0003 dan pemeriksaan skema tidak mendeteksi migrasi yang tertinggal.
- Playwright pada Microsoft Edge lulus untuk navigasi 21 menu, login dan logout, formulir dan ekspor pelanggan, serta tampilan seluler. Pada database aktual, rangkaian browser juga memverifikasi filter tahun, KPI order, dan drill-down transaksi. Skenario yang menulis data hanya dijalankan pada database uji.
- Rekonsiliasi independen menyamakan 79.472 baris sumber dengan PostgreSQL, termasuk 6.426 nilai negatif, dua mata uang, serta 5.012 kemunculan tambahan identik. Pengulangan kelima impor melaporkan file yang sama telah diimpor.
- Runtime Neon dan Vercel masih memerlukan uji staging setelah akses dan persetujuan tersedia.
