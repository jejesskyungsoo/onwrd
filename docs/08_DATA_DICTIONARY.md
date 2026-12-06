# 08. Kamus data

Definisi lengkap tipe, pilihan, required, visibilitas dan referensi tersedia pada `onwrd/schema.py` dan metadata `GET /api/records/meta` untuk role yang memiliki akses. PK `id` memakai ID internal. Tanggal tanpa jam berupa `YYYY-MM-DD`. Cut-off harian laporan mengikuti Asia/Jakarta. Nominal IDR menggunakan desimal. Ledger sumber tetap menyimpan currency asal.

| Resource | Kunci/referensi | Definisi dan bukti |
| --- | --- | --- |
| `orders`, `products`, `order_team` | ERP unik saat ada, draf internal, customer/site/jasa/unit/porto, child order dan personel | Alamat perusahaan berbeda dari lokasi proyek. Tim penanggung jawab berbeda dari bukti ST dan jam. |
| `customer_sites`, `industry_sectors` | Nama site unik dalam customer, kode sektor unik | Kantor/pabrik/cabang/site, alamat, provinsi, kota, lintang/bujur berpasangan. Status tervalidasi membutuhkan bukti. |
| `assignments`, `activities`, `workload_plans` | Order, personel, peran, ST, hari dan jam | Aktivitas aktual berstatus disetujui. Rencana jam adalah input terpisah. Histori ST berakhir tetap tersedia. |
| `workload_estimates`, `workload_allocations` | Order dan aktivitas, assignment pada order yang sama | `person_hours` kebutuhan jam, `elapsed_days` durasi kalender, `basis` asumsi atau histori. Batas alokasi mengacu person-hours. |
| `employees`, `availability`, `calendar_days` | NPP jika tersedia, exception menurut personel/hari | Jam harian standar, tanggal pengecualian, kalender hari kerja. Jam tidak tersedia punya alasan. Ketidaklengkapan mengikuti hasil validasi. |
| `competencies`, `training_records`, `service_requirements` | Personel, jasa, tipe/persyaratan per pekerjaan/produk/peran | Validasi bukti, penerbit, nomor, masa berlaku dan kebutuhan wajib. Pelatihan menggunakan status dan periode sendiri. |
| `certificates`, `expiry_rules` | Nomor hasil unik, order/produk, sertifikat sebelumnya | Jenis hasil, penerbit, tanggal, masa berlaku, bukti dan alasan pencabutan. Ambang `days` unik. |
| `prospects`, `followups`, `account_plans` | Customer/site/jasa, PIC, order hasil dan sertifikat | Tahap, sumber peluang, nilai, dasar probabilitas, periode pengakuan dan tindakan. |
| `service_eligibility`, `customer_service_reviews` | Jasa/sektor/lifecycle, customer/aturan | Kebutuhan, kecocokan, kewenangan, konflik, kesiapan, bukti dan bobot penilaian. Review manusia menentukan eligibilitas. |
| `revenue_targets`, `revenue_actuals`, `revenue_ledger` | Porto/bulan, nomor jurnal, hash/nomor baris sumber | RKAP, jurnal diakui dan ledger ditampilkan sebagai basis berbeda. Koreksi bertanda dipertahankan. |
| `pad`, `invoices`, `payments`, `invoice_allocations` | Order dan referensi unik, payment → invoice, pasangan PAD–invoice | Prognosa dan aktual PAD, bukti penerbitan, tagihan, tanggal jatuh tempo dan pembayaran aktual. |
| `project_costs`, `project_cost_reviews` | Referensi biaya unik, order/bulan | Jenis langsung atau operasi, status validasi dan kelengkapan sebelum kontribusi/laba dihitung. |
| `backlog_recognition`, `forecast_scenarios`, `forecast_snapshots` | Order, nama skenario, pembuat dan bulan snapshot | Periode, bagian, dasar Finance, pengali risiko dan hasil berjejak cakupan. |
| `role_policies`, `action_items`, `intelligence_settings` | Peran/resource, rule key, parameter | Pembatasan akses, jenis alert, entitas, tanggal, pemilik, status dan resolusi. |
| `import_runs`, `import_rows`, `audit_events` | Dataset/hash, batch/baris, event + pelaku | Ringkasan impor, kolom yang dipetakan, tipe mutasi dan nilai hasil simpan. Sumber asli tetap tersedia di lokasi yang berwenang. |

Record generik menggunakan `created_at`, `updated_at` dan `version`. Resource baru berisiko tinggi menambahkan `source_ref`, `created_by` dan `updated_by`. Untuk tabel lama tanpa kolom aktor atau acuan per record, gunakan event audit dan referensi workbook/dokumen. Data lama yang acuan buktinya kosong memerlukan validasi, termasuk klasifikasi layanan dan bukti kompetensi.
