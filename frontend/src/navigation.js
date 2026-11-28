import {
  Activity, Archive, BadgeCheck, BriefcaseBusiness, Building2, ChartColumnIncreasing, ChartNoAxesCombined,
  CircleDollarSign, ClipboardCheck, ClipboardList, Database, FileChartColumnIncreasing, FileCheck2, Files,
  Gauge, LayoutDashboard, ListTodo, Package, Receipt, Settings2, ShieldCheck, UsersRound,
} from "lucide-react";

export const groups = [
  { name: "Overview", pages: [
    ["dashboard", "Dashboard", LayoutDashboard, null, "Business, Operations & Resources"],
  ] },
  { name: "Operations", pages: [
    ["orders", "Order Management", ClipboardList, "orders", "Kelola order ERP, pelanggan, layanan, dan target penyelesaian."],
    ["applications", "Permohonan SIINas", FileCheck2, "applications", "Pantau permohonan dan status regulator per order."],
    ["products", "Product Management", Package, "products", "Kelola lingkup produk, hasil TKDN, dan target penyelesaian."],
    ["tracking", "Project Tracking", ListTodo, "project_stages", "Lacak tahap, dependensi, target, dan riwayat pekerjaan."],
    ["documents", "Document Control", Files, "documents", "Tinjau checklist wajib dan simpan versi dokumen."],
    ["issues", "Issue & SLA", Activity, "issues", "Kelola tindakan, PIC, deadline, dan umur kendala."],
    ["certificates", "Certificate Monitoring", BadgeCheck, "certificates", "Pantau sertifikat, nilai TKDN, dan masa berlaku."],
  ] },
  { name: "Resources", pages: [
    ["personnel", "Personnel & Competency", UsersRound, "employees", "Cari personel dan periksa status pelatihan atau kompetensi."],
    ["assignments", "Assignment & ST", BriefcaseBusiness, "assignments", "Kelola penugasan, ST, kompetensi, dan benturan jadwal."],
    ["workload", "Workload Analysis", Gauge, "workload_plans", "Bandingkan jam rencana, aktual disetujui, dan kapasitas."],
  ] },
  { name: "Financial", pages: [
    ["pad", "PAD Monitoring", CircleDollarSign, "pad", "Kelola nilai potensial, prognosa, PAD aktual, dan persetujuan."],
    ["pad-forecast", "PAD Forecast", ChartNoAxesCombined, "pad_snapshots", "Pantau prognosa PAD per bulan dan simpan snapshot."],
    ["invoices", "Invoice & Payment", Receipt, "invoices", "Pantau tagihan, uang muka, pelunasan, dan saldo."],
    ["revenue", "Revenue Monitoring", ChartColumnIncreasing, "revenue_actuals", "Tinjau transaksi sumber, realisasi resmi, forecast, dan target RKAP."],
  ] },
  { name: "Business", pages: [
    ["customers", "Customer Database", Building2, "customers", "Kelola profil, kontak, dan histori order per pelanggan."],
    ["prospects", "Prospect Pipeline", BriefcaseBusiness, "prospects", "Pantau peluang, SPH, dan tindak lanjut pelanggan."],
  ] },
  { name: "Reports", pages: [
    ["reports", "Reports & Export", FileChartColumnIncreasing, null, "Tinjau ringkasan dan ekspor laporan sesuai filter."],
  ] },
  { name: "Admin", pages: [
    ["master", "Master Data", Database, "services", "Kelola layanan, versi workflow, checklist, kalender, dan parameter FTE."],
    ["users", "Users & Audit", ShieldCheck, "users", "Kelola akses pengguna dan telusuri riwayat perubahan."],
    ["imports", "Import & Demo Settings", Settings2, "import_runs", "Validasi pemetaan Excel, periksa riwayat impor, dan kelola database demo."],
  ] },
];

export const tabsFor = {
  personnel: [["employees", "Personel"], ["competencies", "Kompetensi & pelatihan"]],
  assignments: [["assignments", "Penugasan"], ["availability", "Cuti & tugas lain"]],
  tracking: [["project_stages", "Tahap pekerjaan"], ["stage_history", "Riwayat perubahan"]],
  documents: [["documents", "Checklist"], ["document_revisions", "Versi dokumen"]],
  certificates: [["certificates", "Sertifikat"], ["certificate_files", "Lampiran"]],
  invoices: [["invoices", "Tagihan"], ["payments", "Pembayaran"], ["invoice_allocations", "Alokasi PAD"]],
  pad: [["pad", "Daftar PAD"], ["pad_history", "Riwayat"]],
  customers: [["customers", "Pelanggan"], ["contacts", "Kontak"]],
  prospects: [["prospects", "Peluang"], ["followups", "Tindak lanjut"], ["quotations", "SPH"]],
  master: [
    ["services", "Layanan"], ["workflows", "Workflow"], ["workflow_steps", "Tahap workflow"],
    ["document_templates", "Template dokumen"], ["calendar_days", "Kalender"],
    ["service_requirements", "Syarat kompetensi"], ["fte_parameters", "Parameter FTE"], ["portfolios", "Portofolio"],
  ],
  users: [["users", "Pengguna"], ["audit_events", "Log audit"]],
  imports: [["import_runs", "Riwayat impor"], ["source_references", "Referensi workbook"]],
  workload: [["workload_plans", "Rencana kerja"], ["activities", "Aktivitas aktual"], ["workload_reference", "Baseline sumber"]],
  revenue: [
    ["revenue_ledger", "Transaksi sumber"], ["revenue_actuals", "Aktual resmi"], ["revenue_targets", "Target RKAP"],
    ["revenue_forecasts", "Forecast"], ["account_mappings", "Pemetaan akun"], ["ledger_reviews", "Review transaksi"],
  ],
};

export const roleNames = {
  admin: "Administrator", manager: "Manager", coordinator: "Koordinator",
  pic: "PIC", reviewer: "Reviewer", finance: "Finance", bd: "Business Development",
};

export const portfolioNames = { PIK: "PIK", LSI: "LSI", KSP: "KSP", BTBR: "Batu Bara", MIN: "Mineral" };

export function visibleGroup(group, resources, role) {
  return group.pages.filter(([page, , , source]) => {
    if (page === "reports") return ["admin", "manager", "coordinator", "finance"].includes(role);
    if (page === "master") return role === "admin";
    return !source || Boolean(resources[source]) || tabsFor[page]?.some(([key]) => resources[key]);
  });
}
