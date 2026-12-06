# 11. Kualitas data dan rekonsiliasi

Dashboard Kualitas data membaca draf tanpa ERP, order tanpa site, site yang perlu validasi, sertifikat tanpa informasi masa berlaku, ST dikerjakan tanpa jam disetujui dan kandidat duplikasi ledger. Laporan memperlihatkan jumlah serta total ledger bertanda per mata uang.

| Kontrol | Cara membaca hasil | Pemilik validasi |
| --- | --- | --- |
| Nomor ERP dan relasi | Record lama tanpa ERP dipantau sebagai draf atau historis berdasarkan sumbernya. Pelanggan/site, jasa/porto dan referensi child harus cocok. | Operasional dan administrator master |
| Workload | Rekonsiliasi jam alokasi terhadap estimasi. Jam aktual memerlukan aktivitas sah. Periksa kapasitas dan rasio tanpa denominator. | Koordinator dan SDM |
| Sertifikat dan kompetensi | Masa berlaku berasal dari dokumen. Periksa tanggal terbit, berakhir, bukti pencabutan dan masa berlaku ST. | Pemilik sertifikat dan SDM |
| Customer dan wilayah | Normalisasi nama memunculkan kandidat review. Lengkapi NPP/ID resmi, alamat dan koordinat yang dapat dibuktikan. | Administrator dan Commercial |
| Ledger dan revenue | Bandingkan jumlah baris dan jumlah bertanda per unit/periode/currency. Status koreksi serta review duplikasi disimpan. Jurnal diakui mempunyai referensi Finance. | Finance |
| Forecast dan backlog | Uji kunci order sumber, jadwal, tanggal cut-off, nilai sudah diakui dan peluang sudah dikonversi. Nilai yang kosong dilaporkan sebagai ketidaklengkapan. | Finance dan Commercial |

Preview Excel memakai savepoint dan membatalkan percobaan. Apply bersifat atomik per batch. File dan pemetaan yang sama mengembalikan batch sebelumnya. Bandingkan jumlah `valid`, `inserted`, `updated` dan `rejected`, beserta rekonsiliasi signed total untuk kolom IDR. Untuk sumber resmi yang berubah, periksa kandidat duplikasi dan versi sebelum import. Ketidaksesuaian dicatat di log review atau Action Center dengan entitas, tindakan dan bukti penyelesaian.

Sebelum rilis, pengelola merekam jumlah order, personel, sertifikat, jurnal dan pembayaran serta total menurut unit, periode dan currency pada database persiapan. Bandingkan tolok ukur sebelum/sesudah migrasi dan jalankan uji akses per role. Proses ini menggunakan database uji lokal pada perubahan ini.
