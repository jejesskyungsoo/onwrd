# 07. ERD dan migrasi

Diagram merangkum hubungan utama. Foreign key, nullable, indeks dan batas unik per kolom ditetapkan oleh `onwrd/schema.py` serta revisi Alembic.

~~~mermaid
erDiagram
  PORTFOLIOS ||--o{ SUBPORTFOLIOS : mempunyai
  PORTFOLIOS ||--o{ SERVICES : mencakup
  INDUSTRY_SECTORS ||--o{ CUSTOMERS : mengklasifikasi
  CUSTOMERS ||--o{ CUSTOMER_SITES : mempunyai
  CUSTOMERS ||--o{ ORDERS : memesan
  CUSTOMER_SITES o|--o{ ORDERS : lokasi
  ORG_UNITS o|--o{ ORDERS : mengelola
  SERVICES ||--o{ ORDERS : layanan
  ORDERS ||--o{ PRODUCTS : lingkup
  ORDERS ||--o{ ORDER_TEAM : tim
  EMPLOYEES ||--o{ ORDER_TEAM : peran
  ORDERS ||--o{ ASSIGNMENTS : ST
  EMPLOYEES ||--o{ ASSIGNMENTS : penugasan
  ASSIGNMENTS ||--o{ ACTIVITIES : mencatat
  ASSIGNMENTS ||--o{ WORKLOAD_ALLOCATIONS : menerima
  ORDERS ||--o{ WORKLOAD_ESTIMATES : estimasi
  WORKLOAD_ESTIMATES ||--o{ WORKLOAD_ALLOCATIONS : dibagi
  EMPLOYEES ||--o{ TRAINING_RECORDS : mengikuti
  EMPLOYEES ||--o{ COMPETENCIES : memiliki
  SERVICES ||--o{ SERVICE_REQUIREMENTS : mensyaratkan
  ORDERS o|--o{ CERTIFICATES : menghasilkan
  CERTIFICATES o|--o{ CERTIFICATES : diperbarui
  CERTIFICATES o|--o{ PROSPECTS : sumber_renewal
  CUSTOMERS ||--o{ PROSPECTS : potensi
  PROSPECTS ||--o{ FOLLOWUPS : ditindaklanjuti
  ORDERS o|--o| PROSPECTS : konversi
  ORDERS ||--o{ PAD : bukti_PAD
  ORDERS ||--o{ INVOICES : ditagihkan
  INVOICES ||--o{ PAYMENTS : dibayar
  ORDERS o|--o{ REVENUE_ACTUALS : pengakuan
  ORDERS ||--o{ PROJECT_COSTS : biaya
  ORDERS ||--o| BACKLOG_RECOGNITION : dijadwalkan
  USERS ||--o{ FORECAST_SNAPSHOTS : menyimpan
  IMPORT_RUNS ||--o{ IMPORT_ROWS : jejak
~~~

| Revisi | Perubahan aditif | Batas integritas |
| --- | --- | --- |
| 0007 | Sektor, lokasi, pelatihan, estimasi/alokasi jam, jejak impor. Referensi/site pada order, pelanggan dan bukti brevet. | Site milik perusahaan order, satu alokasi per aktivitas/ST/hari, satu baris per batch/nomor. Kode portofolio memakai FK existing. |
| 0008 | Ambang expiry, sumber/tautan renewal dan field peluang, account plan, review identitas. | Satu peluang per sertifikat/siklus, nomor ERP existing, review pasangan pelanggan serta bukti masa berlaku. |
| 0009 | Aturan kelayakan jasa dan review kelayakan per pelanggan. | Aturan unik per jasa/sektor/lifecycle, satu review per pelanggan/aturan. |
| 0010 | Transaksi dan kelengkapan biaya, rencana pengakuan backlog, skenario dan snapshot forecast. | Referensi biaya unik, kelengkapan per order/bulan, satu jadwal backlog aktif per order, snapshot immutable. |
| 0011 | Pembatasan peran/resource, ambang peringatan dan action items. | Satu policy per peran/resource, satu alert per rule key. Referensi alert divalidasi melalui resource dan ID terkait. |

Kolom tambahan untuk record lama umumnya dapat kosong agar aplikasi bisa meminta pelengkapan secara bertahap. Tidak ada pengosongan tabel existing atau penggantian transaksi. Seed revisi berisi konfigurasi awal yang dapat ditinjau. Rollback rilis lebih dulu memulihkan versi aplikasi atau melakukan perbaikan maju. Pemulihan database dilakukan dari cadangan terverifikasi setelah menentukan dampak terhadap transaksi pascarilis. Lihat [Panduan deployment](15_DEPLOYMENT_GUIDE.md).
