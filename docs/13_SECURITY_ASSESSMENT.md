# 13. Penilaian keamanan

| Kontrol | Implementasi dan status |
| --- | --- |
| Identitas | Password Argon2id, rate limit login, token sesi acak dengan digest disimpan di server. Cookie HttpOnly, SameSite dan Secure pada Vercel/production. |
| Peran | Viewer minimum untuk akun baru. PIC melayani operasional, BD menangani Commercial, Finance mengelola keuangan, Coordinator mengendalikan penugasan, Manager untuk manajemen, Administrator untuk administrasi. Reviewer dipertahankan untuk alur lama. |
| Pembatasan | Aturan role bawaan dan cakupan unit/portofolio/personel diterapkan oleh API. Policy tambahan bisa membatasi baca/tulis per resource. Administrator mempertahankan akses pemulihan. |
| Integritas mutasi | SQLAlchemy memakai parametrisasi. Foreign key, kolom unik, transaksi dan versi record mengendalikan relasi serta konflik edit. Pengakuan revenue dan status penting mengikuti aksi otorisasi. |
| Excel | Validasi format `.xlsx`, ukuran file dan isi terkompresi, batas baris/kolom, validasi tipe/FK dan savepoint. Jalur ekspor menetralkan formula yang berasal dari teks. File internal membutuhkan otorisasi transfer untuk database jaringan. |
| Audit | Perubahan record, perubahan status, bootstrap, impor, snapshot dan refresh peringatan dicatat. Event audit append-only. Akses jejak baris workbook dibatasi ke administrator. |
| PII dan lokasi | Endpoint informasi pelanggan/personel/keuangan memerlukan sesi. Peta menggambar titik yang sudah tersedia dari database sendiri. Alamat tidak dikirim ke penyedia geocoding. |
| Demo | SQLite tersendiri pada loopback, akun dan kredensial lokal tersendiri, data contoh berlabel DEMO. File `.env`, workbook, snapshot, log dan kredensial dikecualikan dari Git. |

## Sebelum penggunaan produksi

Verifikasi akses hosting, role database runtime versus migrasi, TLS, rotasi kredensial dan retensi sesi bersama pemilik sistem. Lakukan restore drill pada database uji, selesaikan pemeriksaan dependensi sesuai kebijakan perusahaan, cek kuota dan konfigurasi hosting, dan uji ulang role serta upload pada deployment yang terotorisasi. Hasil pengujian lokal tersedia pada [Catatan tes](12_TEST_CASES_AND_RESULTS.md).

Audit ini mencakup fungsi yang diuji di repositori. Penetration test eksternal, verifikasi retensi dan persetujuan corporate hosting memerlukan prosedur dan akses layanan yang sesuai.
