# 14. Panduan pengguna

## Memulai demo lokal

Dari CMD pada root repositori, jalankan `start-intelligence-demo.cmd` dan buka [ONWRD Demo](http://127.0.0.1:8022/). Nama pengguna `admin-demo-intel`. Baca kata sandi awal dari `.local/intelligence-demo-login.txt` pada workstation. Data berlabel DEMO dibuat satu kali pada `.local/intelligence-demo.sqlite`. Catatan approval, order, dan forecast selama evaluasi tersimpan. Hentikan server dengan Ctrl+C dari terminal yang menjalankannya.

## Order dan personel

1. Siapkan pelanggan, site, portofolio, layanan dan personel pada master. Isi nomor ERP resmi jika sudah tersedia. Order tanpa nomor memakai ID draf yang bisa ditautkan ke ERP kemudian.
2. Masukkan produk atau objek, jadwal, sumber, PIC dan Assessor melalui form order yang sama. Tinjau rekomendasi berdasarkan workload dan bukti kompetensi. Penanggung jawab tetap menentukan tim.
3. Buka Assignment & ST untuk mengatur peran dan jadwal. Persetujuan memeriksa kompetensi wajib, masa berlaku, benturan dan kapasitas.
4. Catat hasil aktivitas dan jam, lalu ajukan persetujuan. Untuk proyeksi, tambahkan estimasi aktivitas dan alokasikan jam ke ST. Durasi kalender dicatat terpisah dari jam kerja.
5. Pada Workload Analysis pilih rentang, personel, jasa, portofolio, unit atau koordinator. Baca jam aktual, estimasi, FTE, kapasitas, distribusi serta peta panas jam bulanan. Gunakan tab jadwal dan detail personel untuk menelusuri pekerjaan.

## Sertifikat dan pengguna jasa

1. Masukkan hasil yang terbit di Certificate Monitoring. Pilih tanggal masa berlaku sesuai dokumen atau pilihan Tanpa masa berlaku / Belum diketahui. Tambahkan bukti dan penanggung jawab bila tersedia.
2. Buka Kalender renewal. Tinjau sertifikat dan pilih Buat peluang renewal jika perlu. Tombol membuka peluang yang sama ketika sudah ada.
3. Catat faktual respons pelanggan dan tindakan berikutnya pada Prospect Pipeline. Simpan nilai/probabilitas jika dasar tersedia. Setelah menang, konversi memakai nomor order ERP resmi. Tautkan sertifikat pengganti saat terbit.
4. Buka Customer 360° melalui detail perusahaan. Site, layanan historis, kontak, hasil, tindak lanjut dan rencana akun mengikuti izin sesi. Gunakan Matriks jasa untuk review eligibility berikut bukti.
5. Site belum terverifikasi dapat dilengkapi dari master. Peta memakai site dengan koordinat sah. Laporan analitik pelanggan menelusuri continuity dan transaksi periode sepadan.

## Finance dan manajemen

1. Gunakan Revenue Monitoring untuk membandingkan target dengan aktual. Pertahankan basis ledger dan jurnal terpisah saat membaca laporan. PAD dan invoice memiliki bukti serta status sendiri.
2. Lengkapi nilai kontrak, jurnal, jadwal pengakuan backlog, biaya dan review kelengkapan. Kelola probabilitas pipeline dengan bukti asumsi.
3. Pada Model forecasting pilih bulan dan skenario, lalu bandingkan angka statistik dan bottom-up. Simpan snapshot dan buka record snapshot untuk evaluasi terhadap aktual.
4. Di Dashboard buka Early Warning & Action Center, perbarui daftar tindakan, tinjau record penyebab dan isi resolusi saat selesai. Data Quality terdapat di Import & Demo Settings.

## Impor Excel

Pilih dataset yang diizinkan, unduh template, isi ID referensi, baca kolom, pilih sheet dan kebijakan. Jalankan Validasi preview, tinjau penolakan, lalu Impor data setelah sesuai. Simpan ID batch. Detail per dataset tersedia pada [Pemetaan Excel](10_DATA_IMPORT_MAPPING.md).
