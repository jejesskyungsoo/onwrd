# Audit dan perbaikan workload personel ONWRD

Revisi skema 0006 dan aturan FTE aktual dijelaskan pada [Revisi operasional ONWRD](REVISI_OPERASIONAL.md). Catatan di bawah ini mendokumentasikan implementasi skema 0005.

## Temuan

- Order hanya menyimpan satu `orders.pic_id`. PIC tahap berada pada `project_stages` dan berfungsi sebagai penanggung jawab tahap. Penugasan & ST sudah mendukung banyak orang beserta perannya, tetapi form order tidak mengisi daftar tim.
- Ringkasan sebelumnya menjumlah jam rencana dan aktivitas disetujui lewat ST. FTE TKDN berasal dari workbook. Kedua sumber dipertahankan untuk pengukuran waktu. Tanggung jawab aktif memerlukan perhitungan yang mengikuti penugasan dan status order.
- Status order sudah tersedia sebagai baru, berjalan, selesai, dan batal. Riwayat ST sudah memiliki persetujuan dan tanggal. Sebagian besar order hasil impor memiliki bukti Invoicing, yang belum membuktikan order selesai atau siapa pelaksana resminya.
- Kompetensi personel tercatat pada master personel. Syarat kompetensi tersedia per layanan dan peran. Produk pada Product Management adalah lingkup satu order, sehingga diperlukan katalog untuk memilih produk pada order baru dan menautkan produk lintas pekerjaan.
- Snapshot production setelah impor BIU mencatat 101 personel, 180 kompetensi atau pelatihan, 21 lingkup produk, dan 545 baris workbook FTE. Saat snapshot dibuat, tabel ST, syarat kompetensi, dan aktivitas aktual masih kosong.

## Referensi SERCO

Source ZIP SERCO memperlihatkan rincian nilai rekomendasi, indikator kapasitas, peringatan validitas sertifikat, dan rincian penugasan per orang. ONWRD menerapkan pola informasi ini pada form order dan dashboard dengan ID relasional, status order, serta bobot yang diminta. Situs referensi menolak login yang diberikan. Kajian modul memakai source ZIP secara baca saja.

## Struktur dan penugasan

Migration Alembic `0005` menambah katalog klasifikasi pekerjaan dan produk, kapasitas poin opsional pada personel, parameter workload, serta relasi `order_team`. Katalog dan syarat kompetensi dapat dikelola lewat Master Data. Layanan tetap menjadi identitas workflow yang sudah berjalan. Jenis pekerjaan dan produk katalog dapat diperbarui untuk menyegarkan pencocokan.

Tim per order, PIC utama, dan audit disimpan dalam satu transaksi. Personel pertama pada daftar PIC menjadi PIC utama untuk modul lama. Perubahan memakai versi order dan kunci transaksi. Indeks unik membatasi satu orang per peran aktif pada order yang sama. Anggota yang dilepas tersimpan sebagai histori. Peran ganda dapat diizinkan di Kebijakan workload dan secara awal dinonaktifkan. ST resmi tetap mengikuti persetujuan, pengecekan jadwal, dan pencatatan jam yang sudah ada. Penggantian tim order tidak mengakhiri ST yang masih disetujui.

Riwayat yang dinilai memakai order selesai dengan tim yang masih tercatat, ST disetujui atau berakhir, dan PIC order lama. Anggota tim yang dilepas sebelum selesai masih dapat ditelusuri melalui detail order. Hubungan estimasi workbook FTE tetap tersedia pada tab FTE TKDN.

## Perhitungan workload

Order baru dan berjalan menyumbang bobot jika seseorang tercatat pada tim, PIC lama, atau ST aktif berstatus disetujui. Satu orang dihitung sekali per order meski memegang beberapa peran atau memiliki beberapa ST. Order selesai dan batal dikeluarkan dari workload aktif.

- Bobot awal ringan 1, sedang 2, dan kompleks 3. Order tanpa klasifikasi menggunakan bobot sedang bawaan yang diberi label.
- Alokasi merata membagi poin order dengan jumlah orang yang bertanggung jawab. Alokasi kontribusi membagi bobot sesuai proporsi kontribusi setiap orang jika semua orang memilikinya. Pembagian merata berlaku jika kontribusi belum lengkap.
- Dengan kapasitas poin, status memakai persentase poin aktif terhadap kapasitas. Batas awal rendah ke sedang 40% dan sedang ke tinggi 80%. Tanpa kapasitas poin, gunakan batas awal 2 dan 5 poin. Jam harian dan FTE workbook tetap mengikuti satuan aslinya.
- Penyaring periode memakai tanggal penugasan dan target atau akhir ST. PIC lama tanpa tanggal penugasan memakai tanggal order sebagai acuan filter. Pembagian poin dihitung terhadap tim utuh sebelum filter.
- Tab Beban penugasan menampilkan distribusi poin, pekerjaan aktif, order selesai, pengalaman produk dan jenis pekerjaan, serta kompetensi. Tab Beban personel membuka perhitungan FTE bulanan, dengan data mentah pada tab FTE TKDN.

## Dashboard FTE dari workbook

Beban personel membuka bulan terbaru yang memiliki nilai FTE. Pengguna dapat mengetik nama atau bulan, atau membuka bulan pada grafik. Perhitungan memakai hari-orang dibagi hari efektif pada setiap catatan dan dijumlahkan per orang per bulan. Identitas yang sudah tertaut digabung berdasarkan ID pegawai. Nama workbook yang belum tertaut dikelompokkan berdasarkan ejaan sumber dan ditandai perlu verifikasi.

Cakupan workbook saat ini adalah pekerjaan TKDN pada PIK. FTE aktual dan estimasi tampil terpisah. Baris tanpa bulan atau hari efektif yang sah tidak menyumbang nilai FTE, dan rincian sumber tetap dapat ditelusuri. Pada salinan BIU, Oktober 2026 memuat tujuh nama dengan total 1,082888 FTE estimasi. Dua pegawai tertaut menyumbang 0,120321 FTE. Hitungan poin untuk penugasan aktif tersedia melalui tab Beban penugasan.

Pembaruan dashboard lulus build Vite dan 20 tes backend. Suite Playwright lulus empat tes dengan satu tes mode PostgreSQL dilewati. Uji browser terpisah pada salinan BIU memeriksa pembukaan otomatis, ketik bulan dan nama, penelusuran ke baris sumber, serta tampilan mobile.

## Rekomendasi di form order

Pemilihan layanan, jenis pekerjaan, produk, dan periode meminta rekomendasi ulang dari API. Pengguna tetap memilih orangnya. Form mendukung beberapa PIC dan Assessor, penggantian sebelum simpan, alasan opsional, dan proyeksi poin setelah tim disusun.

- Ketersediaan sama dengan 100 × maksimum(0, 1 − poin aktif ÷ kapasitas). Batas poin tinggi menjadi acuan jika kapasitas personel belum tersedia.
- Nilai pengalaman berasal dari order selesai yang unik. Kecocokan jenis pekerjaan bernilai 1 untuk tipe sama dan 0,5 untuk layanan sama dengan tipe berbeda. Jika produk dipilih, nilai tersebut dirata-ratakan dengan 1 untuk produk sama, 0,5 untuk kelompok sama, atau 0 untuk sisanya. Skor mencapai 100 saat jumlah relevansi mencapai ambang pengalaman yang dikonfigurasi. Nilai awal ambang adalah 3.
- Kompetensi memakai persentase syarat yang terverifikasi pada periode order. Syarat bisa dibatasi menurut jenis pekerjaan, produk, dan peran. Syarat sertifikat mengikuti tanggal terbit, masa berlaku, dan nomor sertifikat. Syarat pelatihan dapat dikonfigurasi oleh admin. Nilai total ditampilkan sebagai belum tersedia ketika bukti pemetaan atau kompetensi tidak memadai.
- Bobot awal skor total ialah 40% ketersediaan, 35% pengalaman, dan 25% kompetensi. Skor alternatif dibatasi sampai 49 bila kapasitas masuk kategori tinggi atau kompetensi belum memenuhi seluruh syarat. Peringatan dan rincian komponennya terlihat pada form.

## Data yang perlu dilengkapi

Isi syarat kompetensi per layanan dan peran, klasifikasi produk yang terverifikasi, serta kapasitas dalam poin jika sudah ditetapkan. Riwayat pengalaman bertambah ketika penugasan resmi ditautkan ke order selesai. FTE estimasi dan bukti invoice tetap tampil sebagai bukti sumber masing-masing.

## Berkas utama

- `onwrd/personnel.py` untuk penggabungan penugasan, alokasi, histori, dan ranking.
- `onwrd/schema.py` dan `migrations/versions/0005_personnel_workload.py` untuk model dan migration.
- `onwrd/records.py`, `onwrd/operations.py`, dan `onwrd/app.py` untuk integrasi CRUD, validasi ST, dan route.
- `frontend/src/personnel.jsx`, `modules.jsx`, `analytics.jsx`, `navigation.js`, `ui.jsx`, dan `styles.css` untuk tampilan ONWRD.

## Hasil verifikasi

- Build Vite lulus. Pengujian SQLite mencatat 19 tes lulus. Empat tes personel yang sama lulus pada PostgreSQL terisolasi.
- Suite Playwright mencatat empat tes lulus dan satu tes khusus dashboard PostgreSQL dilewati pada mode database sementara. Pemeriksaan browser terpisah pada salinan PostgreSQL membuka FTE TKDN, Beban personel, dan rekomendasi pada form order.
- Migration PostgreSQL dari `0004` ke `0005` mempertahankan jumlah baris pada 51 tabel yang sudah tersedia. Salinan aktual memuat 36.281 order, 101 personel, 180 kompetensi, dan 545 baris FTE TKDN.
- Salinan aktual belum memiliki PIC utama pada order, ST disetujui, order selesai, atau syarat kompetensi. API memuat 101 kandidat dan menampilkan skor kompetensi sebagai belum tersedia. Kondisi ini terlihat pada pratinjau browser.

| Skenario | Pemeriksaan |
| --- | --- |
| Kompetensi sesuai dengan beban rendah | Masuk prioritas utama. |
| Beban rendah dengan kompetensi di luar syarat | Masuk alternatif. |
| Pengalaman relevan dengan kapasitas padat | Masuk alternatif bersama peringatan beban. |
| Dua PIC dan dua Assessor | Tersimpan pada satu order. PIC pertama tetap tersedia sebagai PIC utama. |
| Selesai, penggantian PIC, dan batal | Beban aktif mengikuti status dan tim. Pengalaman order selesai serta histori penggantian tersimpan. |
| Dua pengguna menyimpan bersamaan | Kedua order menyumbang poin. Pada satu order yang diedit serentak, satu perubahan diterima dan versi usang mendapat respons 409. |

Filter PIC pada Project Tracking dan analitik juga menemukan PIC tambahan. Tab Tim order pada Assignment & ST membuka distribusi yang sama dengan tab Beban personel. Pengujian otomatis berada di `tests/test_personnel.py` dan `tests/browser/onwrd.spec.js`.

Status rilis saat pemeriksaan adalah implementasi lokal. Pratinjau memakai salinan database BIU. Rilis production memerlukan migration `0005` dan deploy kode melalui GitHub/Vercel.
