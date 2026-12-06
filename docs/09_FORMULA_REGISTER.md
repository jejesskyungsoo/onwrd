# 09. Register formula

## Workforce dan kompetensi

| Indikator | Formula dan basis |
| --- | --- |
| Estimasi pekerjaan | Jumlah person-hours persiapan, survei, perjalanan, pelaporan, QC, rework dan aktivitas lain yang dicatat. Durasi survei atau H+5 laporan adalah elapsed time yang dikelola terpisah. |
| Jam estimasi personel | Jumlah alokasi aktivitas pada ST personel untuk hari dalam periode. Alokasi tidak boleh melebihi estimasi aktivitas. Sisa estimasi memakai alokasi setelah cut-off. |
| Jam rencana / jam aktual | Jam rencana dari `workload_plans`. Jam aktual dari aktivitas disetujui hingga cut-off pada ST disetujui atau berakhir. Jumlah kerja dihitung dari order berbeda yang memiliki bukti kerja personel. |
| FTE estimasi / FTE aktual | Jam estimasi dibagi jam full-time standar dalam seluruh periode. Jam aktual dibagi jam full-time standar hingga cut-off. Standar 8 jam × hari kerja kalender pada periode yang sama. |
| Kapasitas bersih | Jumlah maksimum dari 0 dan jam harian dikurangi jam tidak tersedia pada hari kerja. Tumpang tindih exception satu hari memakai nilai terbesar. Bila aktivitas terpisah, catat jumlah jam tidak tersedia yang sudah direkonsiliasi. |
| Projected load | Jam estimasi × faktor sensitivitas ÷ kapasitas tersedia × 100%. Utilisasi menggunakan jam aktual ÷ kapasitas aktual sampai cut-off × 100%. |
| Ketimpangan | CV = simpangan baku populasi ÷ mean load. Gini = sum((2i − n − 1) × load_i) ÷ (n × sum(load)). Urutkan load menaik dan catat jumlah personel sebanding. |
| Cakupan kompetensi | ST memenuhi seluruh persyaratan wajib dan valid untuk periode ST ÷ ST dengan persyaratan wajib × 100%. Syarat belum dipetakan dan bukti belum lengkap ditandai. |

Nilai rasio kosong jika numerator belum tercatat atau denominator nol/tidak diketahui. Kapasitas berasumsi 8 jam jika jam personel belum diisi dan ditandai pada baris. Rekap perorangan dan penilaian kompetensi menggunakan bukti yang relevan dengan tanggal dan cakupan. Poin rekomendasi penugasan tetap dihitung terpisah dari FTE aktual. Brevet wajib diperiksa saat persetujuan ST.

## Pelanggan dan komersial

- Hari tersisa sertifikat = tanggal berakhir − tanggal evaluasi. Pencabutan, tanpa masa berlaku dan belum diketahui punya status sendiri. Nilai ambang merupakan kebijakan tindak lanjut yang dapat diedit.
- Continuity = jumlah pelanggan dengan net positif pada kedua periode ÷ jumlah dengan net positif pada periode dasar × 100%. Periode dasar dibatasi pada tanggal yang sepadan. Cohort menjadi positif/nonpositif perlu tindak lanjut manusia.
- CR5/CR10 = jumlah net positif dari 5/10 pelanggan teratas ÷ total net bertanda untuk pelanggan yang terhubung × 100%. Koreksi negatif dapat menyebabkan persentase di atas 100%.
- Skor peluang memakai bobot kriteria kebutuhan, kedekatan expiry, hubungan historis, nilai ekonomi dan kesiapan. Hard eligibility dan review diperiksa lebih dahulu. Skor tidak digunakan langsung sebagai probabilitas.
- Pipeline tertimbang = jumlah nilai peluang × probabilitas terdokumentasi untuk peluang terbuka. Conversion rate = menang ÷ (menang + kalah). Umur peluang terbuka dihitung dalam hari kalender sejak dicatat di ONWRD, dengan kelompok 0–30, 31–60, 61–90 dan lebih dari 90 hari. Kontribusi geografis = net IDR pada site ÷ net IDR seluruh site dalam cakupan yang sama. Market share dan penetrasi membutuhkan denominator pasar yang sah.

## Keuangan dan forecast

- Capaian RKAP = realisasi ÷ target × 100% jika target positif. Selisih = realisasi − target. Ledger sumber terpetakan dan jurnal resmi adalah basis yang dipilih secara eksplisit. USD dipertahankan pada ledger.
- Backlog = max(0, nilai ERP − jurnal bertanda diakui hingga cut-off). Retur/koreksi mengubah net. Order batal dan draf ERP dikeluarkan. Nilai kontrak kosong masuk hitungan ketidaklengkapan.
- Kontribusi langsung = pendapatan jurnal − biaya langsung tervalidasi. Laba operasi = pendapatan jurnal − biaya operasi tervalidasi sesuai bukti kelengkapan biaya. Setiap margin dibagi pendapatan positif dan dikalikan 100%. Finance perlu menyepakati klasifikasi biaya operasi yang mencakup seluruh beban terkait.
- PAD prognosa, PAD aktual disetujui, invoice terbit dan pembayaran memiliki record masing-masing. Alokasi invoice–PAD mengikat bukti. Saldo invoice terbit memakai nilai tagihan dikurangi pembayaran yang memenuhi cut-off.
- Forecast statistik memakai histori resmi yang berurutan, paling sedikit 6 bulan, dengan 60 bulan sebagai batas data yang dibaca. Kandidat Naive, Moving Average 3, Exponential Smoothing dengan alpha 0,4, dan Seasonal Naive saat ada minimal 15 bulan. Rolling-origin melatih setiap prediksi hanya dari bulan sebelumnya. Model terpilih berdasarkan MAE, kemudian RMSE. Bias = rata-rata prediksi − aktual. WAPE = total galat absolut ÷ total |aktual| × 100%.
- Forecast bottom-up = aktual diakui periode target + sisa backlog yang direncanakan Finance + peluang terbuka tertimbang. Bagian periode dihitung sebagai hari irisan target dibanding hari tersisa pada jendela pengakuan. Backlog memakai bagian tervalidasi dan faktor skenario. Pipeline memakai nilai × probabilitas terdokumentasi × bagian pengakuan dengan probabilitas hasil skenario dibatasi 100%. Peluang yang sudah menjadi order dikeluarkan.
- Skenario bawaan berstatus asumsi usulan. Snapshot merekam cut-off, pengguna, cakupan, asumsi dan hasil. Selisih terhadap aktual tersedia setelah bulan ditutup. Benchmark statistik dan bottom-up ditampilkan terpisah agar bisa dibandingkan pada bulan yang sama.
