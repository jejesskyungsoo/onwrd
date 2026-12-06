import {
  Activity, Archive, BadgeCheck, BriefcaseBusiness, Building2, ChartColumnIncreasing,
  ChartNoAxesCombined, CircleDollarSign, ClipboardList, Database, FileChartColumnIncreasing,
  FileCheck2, Files, Gauge, LayoutDashboard, ListTodo, Package, Receipt, Settings2,
  ShieldCheck, Upload, UsersRound,
} from "lucide-react";

export const groups = [
  { name: "Dashboard", pages: [
    ["dashboard", "Dashboard", LayoutDashboard, "orders", "Pantau pekerjaan, kapasitas personel, dan realisasi Cabang Semarang."],
  ] },
  { name: "Order Pekerjaan", pages: [
    ["orders", "Daftar Order & Buat Order", ClipboardList, "orders", "Kelola draf, nomor ERP, layanan, pelanggan, dan produk."],
    ["order-commercial", "Input Pelanggan & Peluang", Building2, "customers", "Catat perusahaan, kontak, peluang, dan SPH sebelum atau selama pembukaan order."],
    ["assignments", "Tim & Surat Tugas", BriefcaseBusiness, "assignments", "Pilih personel, catat Surat Tugas, dan lihat jadwal pekerjaan."],
    ["tracking", "Progres Pekerjaan", ListTodo, "project_stages", "Perbarui tahapan pekerjaan, pantau tenggat, dan tindak lanjuti kendala."],
    ["certificates", "Sertifikat / Hasil Pekerjaan", BadgeCheck, "certificates", "Lihat dokumen hasil, tanggal terbit, dan masa berlaku."],
    ["order-finance", "Ringkasan Keuangan Order", CircleDollarSign, "invoices", "Tinjau kesiapan tagih, PAD, dan pembayaran per order."],
  ] },
  { name: "Personel & Workload", pages: [
    ["personnel", "Data Personel", UsersRound, "employees", "Direktori pegawai, unit kerja, dan persentase beban yang tercatat."],
    ["competency", "Kompetensi & Brevet", BadgeCheck, "competencies", "Kelola kompetensi, bukti brevet, dan masa berlaku."],
    ["workload", "Beban Kerja & FTE", Gauge, "activities", "Tinjau jam disetujui, FTE aktual, dan jumlah pekerjaan per personel."],
  ] },
  { name: "Keuangan", pages: [
    ["invoices", "Invoice & Pembayaran", Receipt, "invoices", "Catat tagihan, DP, pelunasan, dan alokasi PAD."],
    ["revenue", "Pendapatan & RKAP", ChartColumnIncreasing, "revenue_actuals", "Tinjau transaksi sumber, realisasi resmi, biaya, dan selisih dari RKAP."],
  ] },
  { name: "Pelanggan & Peluang", pages: [
    ["customers", "Pelanggan & Kontak", Building2, "customers", "Telusuri profil, kontak, dan histori order pelanggan."],
    ["prospects", "Pipeline & SPH", BriefcaseBusiness, "prospects", "Tinjau peluang, penawaran, tindak lanjut, dan resertifikasi."],
  ] },
  { name: "Laporan", pages: [
    ["reports", "Laporan", FileChartColumnIncreasing, "orders", "Tinjau dan unduh laporan operasional, personel, dan keuangan."],
  ] },
  { name: "Administrasi", pages: [
    ["master", "Master Layanan & Workflow", Database, "services", "Atur portofolio, subportofolio, jasa, tahapan, dan persyaratan."],
    ["standards", "Standar Jam & Kalender", Settings2, "calendar_days", "Atur hari kerja, standar jam jasa, dan parameter kapasitas."],
    ["users", "Pengguna & Hak Akses", ShieldCheck, "users", "Kelola akun, peran, status akses, dan cakupan data."],
    ["audit", "Audit & Riwayat Impor", Archive, "audit_events", "Tinjau perubahan data, riwayat unggah, dan hasil validasi."],
    ["imports", "Pusat Upload Data", Upload, "import_runs", "Pilih dataset, petakan kolom, dan validasi workbook sebelum mengimpor."],
  ] },
];

const contextual = [
  ["applications", "Permohonan SIINas", FileCheck2, "applications", "Kelola permohonan regulator yang terkait dengan order."],
  ["products", "Produk Order", Package, "products", "Kelola jenis produk dalam lingkup pekerjaan."],
  ["documents", "Dokumen Order", Files, "documents", "Tinjau checklist dan versi dokumen pekerjaan."],
  ["issues", "Kendala & SLA", Activity, "issues", "Tinjau kendala dan tindak lanjut pekerjaan."],
  ["pad", "Catatan PAD", CircleDollarSign, "pad", "Tinjau serta koreksi bukti PAD pada order terkait."],
  ["pad-forecast", "Prognosa PAD", ChartNoAxesCombined, "pad", "Tinjau prognosa bulanan dan snapshot PAD."],
];

export const tabsFor = {
  applications: [["applications", "Permohonan SIINas"], ["source_references", "Rekap pengajuan"]],
  issues: [["issues", "Kendala"], ["source_references", "Catatan penagihan sumber"]],
  personnel: [["employees", "Data Personel"]],
  competency: [["competencies", "Register kompetensi"], ["training_records", "Pelatihan"]],
  assignments: [["assignments", "Surat Tugas"], ["task_letters", "Surat Tugas TKDN"], ["personnel_workload", "Tim order"], ["personnel_schedule", "Kalender jadwal"]],
  tracking: [["project_positions", "Posisi order"], ["project_stages", "Tahap pekerjaan"], ["issues", "Kendala"], ["stage_history", "Riwayat"]],
  documents: [["documents", "Checklist"], ["document_revisions", "Versi dokumen"], ["source_references", "Rekap dokumen TKDN"]],
  certificates: [["results_register", "Register hasil"], ["certificates", "Data dokumen"], ["certificate_calendar", "Kalender resertifikasi"], ["certificate_files", "Lampiran"], ["source_references", "Rekap penerbitan"]],
  "order-finance": [["order_billing", "Ringkasan per order"], ["pad", "Data PAD"], ["pad_history", "Riwayat PAD"]],
  invoices: [["invoices", "Tagihan"], ["payments", "Pembayaran"], ["invoice_allocations", "Alokasi PAD"], ["revenue_ledger", "Invoice sumber BIU"]],
  pad: [["pad", "Data PAD"], ["pad_history", "Riwayat"], ["revenue_ledger", "Ledger PAD BIU"]],
  customers: [["customers", "Perusahaan"], ["contacts", "Kontak"], ["customer_360", "Profil & histori"], ["customer_sites", "Lokasi"], ["customer_legal_documents", "File legalitas"],
    ["account_plans", "Pengembangan akun"], ["customer_analytics", "Analitik pelanggan"], ["service_matrix", "Matriks jasa"], ["customer_service_reviews", "Review kelayakan"], ["market_map", "Peta pasar"], ["identity_review", "Kandidat duplikasi"], ["customer_identity_reviews", "Review identitas"]],
  prospects: [["prospects", "Peluang"], ["quotations", "SPH"], ["followups", "Tindak lanjut"], ["certificate_calendar", "Resertifikasi"]],
  "order-commercial": [
    ["customers", "Perusahaan"], ["contacts", "Kontak"], ["customer_sites", "Lokasi"], ["customer_legal_documents", "File legalitas"],
    ["prospects", "Peluang"], ["quotations", "SPH"], ["followups", "Tindak lanjut"],
    ["certificate_calendar", "Resertifikasi"], ["account_plans", "Pengembangan akun"],
    ["customer_service_reviews", "Review kelayakan"], ["customer_identity_reviews", "Review identitas"],
  ],
  master: [
    ["services", "Jasa"], ["subportfolios", "Subportofolio"], ["portfolios", "Portofolio"], ["org_units", "Unit organisasi"],
    ["workflows", "Workflow"], ["workflow_steps", "Tahapan & SLA"], ["document_templates", "Checklist dokumen"],
    ["service_requirements", "Persyaratan kompetensi"], ["work_catalog", "Katalog jenis pekerjaan & produk"],
    ["industry_sectors", "Sektor industri"], ["service_eligibility", "Kelayakan jasa"], ["expiry_rules", "Ambang sertifikat"],
    ["intelligence_settings", "Parameter peringatan"],
  ],
  standards: [["calendar_days", "Kalender kerja"], ["fte_parameters", "Standar jam jasa & tahap"], ["workload_policy", "Parameter kapasitas"], ["workload_reference", "Referensi beban"]],
  users: [["users", "Pengguna"], ["role_policies", "Hak akses per peran"]],
  audit: [["audit_events", "Log audit"], ["import_runs", "Riwayat impor"], ["import_rows", "Jejak baris"], ["data_quality", "Kualitas data"]],
  imports: [["source_references", "Referensi workbook"]],
  workload: [["actual_workload", "FTE aktual"], ["personnel_schedule", "Kalender jadwal"], ["activities", "Log jam aktual"],
    ["staff_assignments", "Beban penugasan"], ["source_workload", "FTE & Workload Workbook"], ["fte_observations", "Rekap sumber TKDN"]],
  revenue: [
    ["revenue_ledger", "Transaksi sumber"], ["revenue_actuals", "Aktual resmi"], ["revenue_targets", "RKAP bulanan"], ["annual_revenue_targets", "RKAP tahunan"],
    ["project_costs", "Biaya proyek"], ["project_finance", "Backlog & kontribusi"], ["project_cost_reviews", "Kelengkapan biaya"],
    ["revenue_forecasts", "Forecast resmi"], ["forecast_models", "Model forecasting"], ["forecast_snapshots", "Snapshot forecast"],
    ["forecast_scenarios", "Skenario"], ["backlog_recognition", "Jadwal pengakuan"], ["account_mappings", "Pemetaan akun"], ["ledger_reviews", "Review transaksi"],
  ],
};

export const roleNames = {
  admin: "Administrator", manager: "Manajemen Cabang", coordinator: "Koordinator", viewer: "Viewer",
  pic: "PIC", reviewer: "Reviewer", finance: "Finance", bd: "Business Development",
  berlaku_sampai: "Berlaku sampai tanggal", tanpa_masa_berlaku: "Tanpa masa berlaku", belum_diketahui: "Belum diketahui",
};

export const portfolioNames = { PIK: "PIK", LSI: "LSI", KSP: "KSP", BTBR: "Batu Bara", MIN: "Mineral" };

export function visibleGroup(group, resources, role) {
  return group.pages.filter(([page, , , source]) => {
    if (page === "reports") return Boolean(resources.orders) && ["admin", "manager", "coordinator", "finance"].includes(role);
    if (["master", "standards", "audit", "imports"].includes(page)) return role === "admin" && Boolean(resources[source]);
    if (page === "dashboard") return true;
    if (page === "order-commercial") return tabsFor[page].some(([key]) => resources[key]?.writable);
    return Boolean(resources[source]) || (page !== "order-finance" && tabsFor[page]?.some(([key]) => resources[key]));
  });
}

export function contextualPage(page, resources, role) {
  return visibleGroup({ pages: contextual }, resources, role).find(([id]) => id === page);
}
