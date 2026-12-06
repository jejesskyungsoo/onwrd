import {
  Activity, Archive, BadgeCheck, BriefcaseBusiness, Building2, ChartColumnIncreasing, ChartNoAxesCombined,
  CircleDollarSign, ClipboardCheck, ClipboardList, Database, FileChartColumnIncreasing, FileCheck2, Files,
  Gauge, LayoutDashboard, ListTodo, Package, Receipt, Settings2, ShieldCheck, UsersRound,
} from "lucide-react";

export const groups = [
  { name: "Dashboard", pages: [
    ["dashboard", "Dashboard", LayoutDashboard, null, "Business, Operations & Resources"],
  ] },
  { name: "Order Pekerjaan", pages: [
    ["orders", "Order Management", ClipboardList, "orders", "Kelola draf, registrasi ERP, tim, alamat, dan target pekerjaan."],
    ["applications", "Permohonan SIINas", FileCheck2, "applications", "Pantau permohonan dan status regulator per order."],
    ["products", "Product Management", Package, "products", "Kelola lingkup produk, hasil TKDN, dan target penyelesaian."],
    ["tracking", "Project Tracking", ListTodo, "project_stages", "Lacak tahap, dependensi, target, dan riwayat pekerjaan."],
    ["documents", "Document Control", Files, "documents", "Tinjau checklist wajib dan simpan versi dokumen."],
    ["issues", "Issue & SLA", Activity, "issues", "Kelola tindakan, PIC, deadline, dan umur kendala."],
    ["certificates", "Certificate Monitoring", BadgeCheck, "certificates", "Pantau sertifikat, nilai TKDN, dan masa berlaku."],
  ] },
  { name: "Personel & Workload", pages: [
    ["personnel", "Personnel & Competency", UsersRound, "employees", "Cari personel dan periksa status pelatihan atau kompetensi."],
    ["assignments", "Assignment & ST", BriefcaseBusiness, "assignments", "Kelola penugasan, ST, kompetensi, dan benturan jadwal."],
    ["workload", "Workload Analysis", Gauge, "activities", "Pantau FTE aktual, akumulasi pekerjaan dan jadwal penugasan."],
  ] },
  { name: "Keuangan", pages: [
    ["pad", "PAD Monitoring", CircleDollarSign, "pad", "Kelola nilai potensial, prognosa, PAD aktual, dan persetujuan."],
    ["pad-forecast", "PAD Forecast", ChartNoAxesCombined, "pad_snapshots", "Pantau prognosa PAD per bulan dan simpan snapshot."],
    ["invoices", "Invoice & Payment", Receipt, "invoices", "Pantau tagihan, uang muka, pelunasan, dan saldo."],
    ["revenue", "Revenue Monitoring", ChartColumnIncreasing, "revenue_actuals", "Tinjau transaksi sumber, realisasi resmi, forecast, dan target RKAP."],
  ] },
  { name: "Pelanggan & Peluang", pages: [
    ["customers", "Customer Database", Building2, "customers", "Kelola profil, kontak, dan histori order per pelanggan."],
    ["prospects", "Prospect Pipeline", BriefcaseBusiness, "prospects", "Pantau peluang, SPH, dan tindak lanjut pelanggan."],
  ] },
  { name: "Laporan", pages: [
    ["reports", "Reports & Export", FileChartColumnIncreasing, null, "Tinjau ringkasan dan ekspor laporan sesuai filter."],
  ] },
  { name: "Administrasi", pages: [
    ["master", "Master Data", Database, "services", "Kelola layanan, versi workflow, checklist, kalender, dan parameter FTE."],
    ["users", "Users & Audit", ShieldCheck, "users", "Kelola akses pengguna dan telusuri riwayat perubahan."],
    ["imports", "Import & Demo Settings", Settings2, "import_runs", "Validasi pemetaan Excel, periksa riwayat impor, dan kelola database demo."],
  ] },
];

export const tabsFor = {
  applications: [["source_references", "Rekap pengajuan"], ["applications", "Permohonan SIINas"]],
  issues: [["source_references", "Catatan penagihan sumber"], ["issues", "Kendala & SLA"]],
  personnel: [["employees", "Personel"], ["competencies", "Kompetensi & pelatihan"]],
  assignments: [["assignments", "Penugasan"], ["personnel_workload", "Tim order"], ["fte_observations", "Tim workbook TKDN"], ["source_references", "Tim Dokumen Pusat"]],
  tracking: [["project_stages", "Tahap pekerjaan"], ["stage_history", "Riwayat perubahan"]],
  documents: [["source_references", "Rekap dokumen TKDN"], ["documents", "Checklist"], ["document_revisions", "Versi dokumen"]],
  certificates: [["source_references", "Rekap penerbitan"], ["certificates", "Laporan & sertifikat"], ["certificate_files", "Lampiran"]],
  invoices: [["revenue_ledger", "Invoice sumber BIU"], ["invoices", "Tagihan"], ["payments", "Pembayaran"], ["invoice_allocations", "Alokasi PAD"], ["source_references", "Catatan penagihan sumber"]],
  pad: [["revenue_ledger", "Ledger PAD BIU"], ["pad", "Daftar PAD"], ["pad_history", "Riwayat"]],
  customers: [["customers", "Pelanggan"], ["contacts", "Kontak"]],
  prospects: [["prospects", "Peluang"], ["followups", "Tindak lanjut"], ["quotations", "SPH"]],
  master: [
    ["services", "Layanan"], ["subportfolios", "Subportofolio"], ["org_units", "Unit organisasi"], ["workflows", "Workflow"], ["workflow_steps", "Tahap workflow"],
    ["document_templates", "Template dokumen"], ["calendar_days", "Kalender"],
    ["service_requirements", "Syarat kompetensi"], ["fte_parameters", "Parameter FTE"], ["portfolios", "Portofolio"],
    ["work_catalog", "Klasifikasi pekerjaan dan produk"], ["workload_policy", "Kebijakan workload"],
  ],
  users: [["users", "Pengguna"], ["audit_events", "Log audit"]],
  imports: [["import_runs", "Riwayat impor"], ["source_references", "Referensi workbook"]],
  workload: [["actual_workload", "Beban personel"], ["personnel_schedule", "Jadwal personel"], ["activities", "Aktivitas aktual"],
    ["staff_assignments", "Beban penugasan"], ["source_workload", "Ringkasan workbook TKDN"],
    ["fte_observations", "FTE TKDN sumber"], ["workload_reference", "Baseline awal"]],
  revenue: [
    ["revenue_ledger", "Transaksi sumber"], ["revenue_actuals", "Aktual resmi"], ["revenue_targets", "RKAP bulanan"], ["annual_revenue_targets", "RKAP tahunan"],
    ["revenue_forecasts", "Forecast"], ["account_mappings", "Pemetaan akun"], ["ledger_reviews", "Review transaksi"],
  ],
};

export const roleNames = {
  admin: "Administrator", manager: "Manager", coordinator: "Koordinator",
  pic: "PIC", reviewer: "Reviewer", finance: "Finance", bd: "Business Development",
  berlaku_sampai: "Berlaku sampai tanggal", tanpa_masa_berlaku: "Tanpa masa berlaku", belum_diketahui: "Belum diketahui",
};

export const portfolioNames = { PIK: "PIK", LSI: "LSI", KSP: "KSP", BTBR: "Batu Bara", MIN: "Mineral" };

export function visibleGroup(group, resources, role) {
  return group.pages.filter(([page, , , source]) => {
    if (page === "reports") return ["admin", "manager", "coordinator", "finance"].includes(role);
    if (page === "master") return role === "admin";
    return !source || Boolean(resources[source]) || tabsFor[page]?.some(([key]) => resources[key]);
  });
}
