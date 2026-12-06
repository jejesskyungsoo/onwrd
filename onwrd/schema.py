from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Integer,
    Index, LargeBinary, MetaData, Numeric, String, Table, Text, UniqueConstraint,
)

metadata = MetaData(naming_convention={
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
})


def utcnow():
    return datetime.now(UTC)


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    kind: str
    required: bool = False
    default: object = None
    choices: tuple = ()
    ref: str | None = None
    editable: bool = True
    visible: bool = True
    unique: bool = False
    index: bool = False


@dataclass(frozen=True)
class Resource:
    table: Table
    title: str
    label: str
    fields: tuple
    readers: frozenset
    writers: frozenset
    period: str | None
    archive: bool


def f(name, label, kind="text", **options):
    return Field(name, label, kind, **options)


def ref(name, label, target, **options):
    return f(name, label, "reference", ref=target, index=True, **options)


def choice(name, label, options, **kwargs):
    return f(name, label, "select", choices=tuple(options.split("|")), **kwargs)


ALL = "admin manager coordinator pic reviewer finance bd"
RECORD_EXPORT_LIMIT = 20_000
OPS = "admin manager coordinator pic reviewer"
COORD = "admin coordinator"
EXEC = "admin coordinator pic"
FIN = "admin manager finance"
BD = "admin manager coordinator bd"
ADMIN = "admin"
ROLE_KEYS = tuple(ALL.split())
RESOURCES: dict[str, Resource] = {}
PORTFOLIOS = (
    ("PIK", "PIK"), ("LSI", "LSI"), ("KSP", "KSP"),
    ("BTBR", "Batu Bara"), ("MIN", "Mineral"),
)

TYPES = {
    "text": String(255), "memo": Text(), "select": String(80), "date": Date(),
    "datetime": DateTime(timezone=True), "number": Numeric(24, 6, asdecimal=True),
    "money": Numeric(24, 4, asdecimal=True), "integer": Integer(), "reference": Integer(),
    "boolean": Boolean(), "json": JSON(), "file": LargeBinary(),
}


def resource(name, title, label, fields, *, read=ALL, write=ADMIN, period=None, archive=True, unique=()):
    columns = [Column("id", Integer, primary_key=True)]
    for field in fields:
        fk = [ForeignKey(f"{field.ref}.id", ondelete="RESTRICT")] if field.ref else []
        columns.append(Column(
            field.name, TYPES[field.kind], *fk, nullable=not field.required,
            default=field.default, unique=field.unique, index=field.index,
        ))
    if archive:
        columns.append(Column("archived", Boolean, nullable=False, default=False))
    columns += [
        Column("created_at", DateTime(timezone=True), nullable=False, default=utcnow),
        Column("updated_at", DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow),
        Column("version", Integer, nullable=False, default=1),
    ]
    table = Table(name, metadata, *columns, *(UniqueConstraint(*keys) for keys in unique))
    RESOURCES[name] = Resource(
        table, title, label, tuple(fields), frozenset(read.split()), frozenset(write.split()), period, archive,
    )
    return table


portfolio = resource("portfolios", "Portofolio", "code", [
    f("code", "Kode", required=True, unique=True, editable=False),
    f("name", "Nama portofolio", required=True, editable=False),
], write="", archive=False)
unit = resource("org_units", "Unit organisasi", "name", [
    f("code", "Kode unit", required=True, unique=True),
    f("name", "Nama unit", required=True, unique=True),
    choice("kind", "Jenis unit", "cabang|up", required=True),
])
subportfolio = resource("subportfolios", "Subportofolio", "name", [
    ref("portfolio_id", "Portofolio", "portfolios", required=True),
    f("code", "Kode subportofolio", required=True),
    f("name", "Nama subportofolio", required=True),
], unique=(("portfolio_id", "code"),))
customer = resource("customers", "Pelanggan", "name", [
    f("name", "Nama pelanggan", required=True, index=True),
    f("identity_key", "Identitas sumber", unique=True, editable=False, visible=False),
    f("sector", "Sektor"), f("location", "Alamat perusahaan"), f("notes", "Catatan", "memo"),
    ref("unit_id", "Unit pelanggan", "org_units"),
], write="admin bd")
contact = resource("contacts", "Kontak pelanggan", "name", [
    ref("customer_id", "Pelanggan", "customers", required=True),
    f("name", "Nama", required=True), f("email", "Email"), f("phone", "Telepon"),
    f("position", "Jabatan"),
], read=BD, write="admin bd")
employee = resource("employees", "Personel", "name", [
    f("npp", "NPP", unique=True), f("name", "Nama personel", required=True, index=True),
    f("unit", "Bagian / unit kerja sumber"), f("position", "Jabatan"),
    ref("unit_id", "Unit organisasi", "org_units"),
    ref("portfolio_id", "Portofolio utama", "portfolios"),
    f("daily_hours", "Jam kerja per hari", "number"),
    f("workload_capacity", "Kapasitas workload (poin)", "number"),
    f("source_key", "Identitas sumber", unique=True, editable=False, visible=False),
], read=OPS+" finance", write=COORD)
competency = resource("competencies", "Kompetensi dan pelatihan", "name", [
    ref("employee_id", "Personel", "employees", required=True),
    f("name", "Kompetensi / pelatihan", required=True, index=True), f("category", "Kategori"),
    f("issuer", "Lembaga"), f("certificate_no", "Nomor sertifikat"),
    f("issued_on", "Tanggal pelatihan / terbit", "date", index=True),
    f("expires_on", "Berlaku sampai", "date"), f("source_status", "Status sumber"),
    f("source_key", "Identitas sumber", unique=True, editable=False, visible=False),
], read=OPS, write=COORD, period="issued_on")
service = resource("services", "Layanan", "name", [
    ref("portfolio_id", "Portofolio", "portfolios", required=True),
    ref("subportfolio_id", "Subportofolio", "subportfolios"),
    f("name", "Layanan", required=True), f("code", "Kode layanan", required=True, unique=True),
    f("requires_application", "Menggunakan SIINas", "boolean", required=True, default=False),
    f("description", "Deskripsi", "memo"),
], write=ADMIN)
work_catalog = resource("work_catalog", "Klasifikasi pekerjaan dan produk", "name", [
    ref("service_id", "Layanan", "services", required=True),
    choice("kind", "Klasifikasi", "jenis pekerjaan|produk", required=True),
    f("name", "Nama", required=True, index=True),
    f("group_name", "Kelompok produk"),
], read=OPS, unique=(("service_id", "kind", "name"),))
service_requirement = resource("service_requirements", "Syarat kompetensi", "name", [
    ref("service_id", "Layanan", "services", required=True),
    f("name", "Nama kompetensi yang wajib", required=True),
    f("assignment_role", "Peran penugasan"),
    ref("work_type_id", "Jenis pekerjaan", "work_catalog"),
    ref("catalog_product_id", "Produk katalog", "work_catalog"),
    f("certificate_required", "Sertifikat berlaku wajib", "boolean", required=True, default=True),
], read=OPS, unique=(("service_id", "name", "assignment_role", "work_type_id", "catalog_product_id"),))
workflow = resource("workflows", "Versi workflow", "name", [
    ref("service_id", "Layanan", "services", required=True),
    f("name", "Nama workflow", required=True),
    f("revision", "Versi", "integer", required=True),
    choice("status", "Status", "draf|aktif|digantikan", required=True, default="draf", editable=False),
    f("source_notes", "Catatan", "memo"),
], read=OPS, unique=(("service_id", "revision"),))
workflow_step = resource("workflow_steps", "Tahap workflow", "name", [
    ref("workflow_id", "Workflow", "workflows", required=True),
    f("sequence", "Urutan", "integer", required=True), f("name", "Tahap", required=True),
    ref("predecessor_id", "Tahap pendahulu", "workflow_steps"),
    f("sla_days", "SLA hari kerja", "integer"), f("sla_verified", "SLA terverifikasi", "boolean", required=True, default=False),
    f("annotation", "Catatan sumber", "memo"),
    f("optional", "Tahap opsional", "boolean", required=True, default=False),
    choice("milestone", "Fungsi tahap",
           "umum|open_order|persiapan|pelaksanaan|draft_report|final_result|siap_unggah|unggah_siinas|invoicing|close_order",
           required=True, default="umum"),
], read=OPS, unique=(("workflow_id", "sequence"),))
document_master = resource("document_templates", "Template dokumen", "name", [
    ref("workflow_id", "Versi workflow", "workflows", required=True),
    f("name", "Jenis dokumen", required=True),
    choice("scope", "Lingkup", "order|produk", required=True, default="order"),
    f("required", "Wajib", "boolean", required=True, default=True),
], read=OPS, unique=(("workflow_id", "name", "scope"),))
calendar = resource("calendar_days", "Kalender kerja", "description", [
    f("day", "Tanggal", "date", required=True, unique=True),
    f("is_workday", "Hari kerja", "boolean", required=True, default=True),
    f("description", "Keterangan", required=True),
], read=OPS, period="day")
fte_setting = resource("fte_parameters", "Parameter FTE", "name", [
    f("name", "Nama parameter", required=True), f("month", "Awal bulan", "date", required=True, unique=True),
    f("monthly_hours", "Jam / 1 FTE", "number", required=True), f("notes", "Dasar validasi", "memo", required=True),
], read=OPS, period="month")

WORKLOAD_DEFAULTS = {
    "light": 1, "medium": 2, "complex": 3,
    "low_points": 2, "high_points": 5, "low_percent": 40, "high_percent": 80,
    "availability_weight": 40, "experience_weight": 35, "competence_weight": 25,
    "experience_target": 3, "allocation": "merata", "allow_dual_role": False,
}
COMPLEXITIES = ("ringan", "sedang", "kompleks")
TEAM_ROLES = ("PIC", "Assessor")

workload_policy = resource("workload_policy", "Kebijakan workload personel", "name", [
    f("name", "Kebijakan", required=True, editable=False),
    f("light", "Bobot ringan", "number", required=True, default=1),
    f("medium", "Bobot sedang", "number", required=True, default=2),
    f("complex", "Bobot kompleks", "number", required=True, default=3),
    f("low_points", "Batas rendah ke sedang (poin)", "number", required=True, default=2),
    f("high_points", "Batas sedang ke tinggi (poin)", "number", required=True, default=5),
    f("low_percent", "Batas rendah ke sedang (% kapasitas)", "number", required=True, default=40),
    f("high_percent", "Batas sedang ke tinggi (% kapasitas)", "number", required=True, default=80),
    f("availability_weight", "Bobot ketersediaan (%)", "integer", required=True, default=40),
    f("experience_weight", "Bobot pengalaman (%)", "integer", required=True, default=35),
    f("competence_weight", "Bobot kompetensi (%)", "integer", required=True, default=25),
    f("experience_target", "Target pengalaman setara untuk skor penuh", "integer", required=True, default=3),
    choice("allocation", "Metode alokasi", "merata|kontribusi", required=True, default="merata"),
    f("allow_dual_role", "Izinkan PIC sekaligus Assessor", "boolean", required=True, default=False),
], read=OPS, archive=False)

order = resource("orders", "Order", "erp_no", [
    f("erp_no", "Nomor order ERP", unique=True),
    f("draft_no", "Nomor sementara", unique=True, editable=False),
    f("erp_registered_on", "Tanggal pencatatan ERP", "date", editable=False),
    ref("customer_id", "Pelanggan", "customers", required=True),
    ref("service_id", "Layanan", "services", required=True),
    ref("portfolio_id", "Portofolio", "portfolios", required=True),
    ref("subportfolio_id", "Subportofolio", "subportfolios"),
    ref("unit_id", "Unit pekerjaan", "org_units"),
    f("company_address", "Alamat perusahaan"),
    f("project_address", "Lokasi proyek"),
    ref("workflow_id", "Versi workflow", "workflows", editable=False),
    ref("pic_id", "PIC utama", "employees"), f("title", "Pekerjaan", required=True),
    ref("work_type_id", "Jenis pekerjaan", "work_catalog"),
    ref("catalog_product_id", "Produk katalog", "work_catalog"),
    choice("complexity", "Kompleksitas", "ringan|sedang|kompleks"),
    f("quotation_no", "Nomor SPH"), f("contract_value", "Nilai order (IDR)", "money"),
    f("received_on", "Tanggal masuk", "date", index=True), f("target_on", "Target selesai", "date"),
    choice("status", "Status", "baru|berjalan|selesai|batal", required=True, default="baru"),
    f("source_origin", "Sumber", editable=False), f("notes", "Catatan", "memo"),
    f("source_seen_on", "Bukti transaksi pertama", "date", editable=False, index=True),
    f("meeting_on", "Rencana opening meeting", "date"),
    f("execution_start_on", "Rencana mulai pelaksanaan", "date"),
    f("execution_end_on", "Rencana akhir pelaksanaan", "date"),
    f("survey_end_planned_on", "Rencana survei akhir", "date"),
    f("survey_end_actual_on", "Tanggal aktual survei akhir", "date"),
    f("documents_ready_on", "Dokumen siap unggah SIINas", "date"),
    f("report_ready_on", "Draf siap cetak", "date", editable=False),
], write=COORD, period="received_on")

order_team = Table(
    "order_team", metadata,
    Column("id", Integer, primary_key=True),
    Column("order_id", ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, index=True),
    Column("employee_id", ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True),
    Column("role", String(80), nullable=False),
    Column("sequence", Integer, nullable=False),
    Column("contribution", Numeric(24, 6)),
    Column("reason", Text),
    Column("assigned_on", Date, nullable=False),
    Column("released_on", Date),
    CheckConstraint("role IN ('PIC', 'Assessor')", name="role"),
    CheckConstraint("contribution > 0", name="contribution"),
)
active_team = order_team.c.released_on.is_(None)
Index("uq_order_team_active", order_team.c.order_id, order_team.c.employee_id, order_team.c.role,
      unique=True, postgresql_where=active_team, sqlite_where=active_team)

application = resource("applications", "Permohonan SIINas", "number", [
    ref("order_id", "Order", "orders", required=True),
    f("number", "Nomor SIINas", required=True, unique=True),
    f("received_on", "Tanggal terima", "date", index=True),
    f("uploaded_on", "Tanggal unggah", "date"),
    f("regulator_status", "Status regulator", required=True),
    f("target_on", "Target terverifikasi", "date"), f("notes", "Catatan", "memo"),
], read=OPS, write=EXEC, period="received_on")
product = resource("products", "Produk", "name", [
    ref("order_id", "Order", "orders", required=True),
    ref("application_id", "Permohonan SIINas", "applications"),
    f("name", "Nama produk", required=True, index=True), f("brand", "Merek"), f("model", "Model"),
    ref("catalog_product_id", "Produk katalog", "work_catalog"),
    f("location", "Lokasi"), f("target_tkdn", "Target TKDN (%)", "number"),
    f("actual_tkdn", "Hasil TKDN (%)", "number"), f("target_on", "Target selesai", "date"),
    choice("status", "Status", "baru|berjalan|selesai|batal", required=True, default="baru"),
], read=OPS, write=EXEC, period="target_on")
stage = resource("project_stages", "Tahap pekerjaan", "name", [
    ref("order_id", "Order", "orders", required=True, editable=False),
    ref("step_id", "Tahap master", "workflow_steps", required=True, visible=False, editable=False),
    f("name", "Tahap", required=True, editable=False),
    f("sequence", "Urutan", "integer", required=True, editable=False),
    ref("pic_id", "PIC", "employees"), f("started_on", "Mulai", "date"),
    f("completed_on", "Selesai", "date"), f("target_on", "Target", "date", index=True),
    f("evidence", "Referensi bukti"), f("notes", "Catatan", "memo"),
    choice("status", "Status", "menunggu|berjalan|selesai|dilewati", required=True, default="menunggu", editable=False),
    f("optional", "Tahap opsional", "boolean", required=True, default=False, editable=False),
], read=OPS, write=EXEC, period="target_on", archive=False, unique=(("order_id", "step_id"),))
document = resource("documents", "Checklist dokumen", "name", [
    ref("order_id", "Order", "orders", required=True),
    ref("product_id", "Produk", "products"),
    ref("template_id", "Template", "document_templates", editable=False, visible=False),
    ref("stage_id", "Tahap terkait", "project_stages"),
    f("name", "Jenis dokumen", required=True),
    f("required", "Wajib", "boolean", required=True, default=True),
    f("applicable", "Berlaku", "boolean", required=True, default=True),
    f("requested_on", "Diminta pada", "date"), f("due_on", "Jatuh tempo", "date", index=True),
    f("received_on", "Diterima pada", "date"), ref("reviewer_id", "Reviewer", "employees"),
    choice("status", "Status", "diminta|diterima|disetujui|revisi", required=True, default="diminta", editable=False),
], read=OPS, write=EXEC+" reviewer", period="due_on")
revision = resource("document_revisions", "Versi dokumen", "filename", [
    ref("document_id", "Dokumen", "documents", required=True, editable=False),
    f("revision", "Versi", "integer", required=True, editable=False),
    f("filename", "Nama file", required=True, editable=False),
    f("content", "Isi file", "file", required=True, editable=False, visible=False),
    f("size", "Ukuran", "integer", required=True, editable=False),
    f("sha256", "SHA-256", required=True, editable=False),
], read=OPS, write="", archive=False, unique=(("document_id", "revision"),))
issue = resource("issues", "Kendala & SLA", "title", [
    ref("order_id", "Order", "orders", required=True), ref("stage_id", "Tahap", "project_stages"),
    ref("pic_id", "PIC", "employees"), f("title", "Kendala", required=True),
    f("category", "Kategori"), f("cause", "Penyebab", "memo"), f("action", "Tindakan", "memo"),
    f("opened_on", "Dibuka pada", "date", required=True), f("due_on", "Deadline", "date", index=True),
    f("closed_on", "Ditutup pada", "date", editable=False),
    choice("status", "Status", "terbuka|ditutup", required=True, default="terbuka", editable=False),
], read=OPS, write=EXEC, period="due_on")
certificate = resource("certificates", "Sertifikat", "number", [
    ref("order_id", "Order hasil pekerjaan", "orders"),
    ref("product_id", "Produk", "products"),
    choice("result_type", "Jenis hasil", "sertifikat|laporan", required=True, default="sertifikat"),
    f("number", "Nomor hasil pekerjaan", required=True, unique=True),
    f("tkdn", "Nilai TKDN (%)", "number"), f("issued_on", "Tanggal terbit", "date", required=True),
    f("expires_on", "Berlaku sampai", "date", index=True),
    choice("validity", "Masa berlaku", "berlaku_sampai|tanpa_masa_berlaku|belum_diketahui",
           required=True, default="belum_diketahui"),
    f("evidence", "Referensi file"),
], read=OPS, write="admin pic coordinator", period="expires_on")

assignment = resource("assignments", "Penugasan & ST", "letter_no", [
    ref("order_id", "Order", "orders", required=True), ref("product_id", "Produk", "products"),
    ref("employee_id", "Personel", "employees", required=True),
    f("assignment_role", "Peran", required=True), f("letter_no", "Nomor ST"),
    f("start_on", "Tanggal mulai", "date", required=True, index=True),
    f("end_on", "Tanggal berakhir", "date", required=True),
    f("estimated_hours", "Estimasi jam", "number"),
    f("worked_on", "Mulai dikerjakan secara aktual", "date", editable=False, index=True),
    choice("status", "Status", "draf|disetujui|berakhir", required=True, default="draf", editable=False),
], read=OPS, write=COORD, period="start_on")
availability = resource("availability", "Cuti dan tugas lain", "reason", [
    ref("employee_id", "Personel", "employees", required=True),
    f("day", "Tanggal", "date", required=True, index=True),
    f("unavailable_hours", "Jam tidak tersedia", "number", required=True),
    f("reason", "Alasan", required=True),
], read=OPS, write=COORD, period="day")
workload_plan = resource("workload_plans", "Rencana beban kerja", "work_day", [
    ref("assignment_id", "Penugasan", "assignments", required=True),
    f("work_day", "Hari kerja", "date", required=True, index=True),
    f("hours", "Jam rencana", "number", required=True),
    f("notes", "Catatan", "memo"),
], read=OPS, write=EXEC, period="work_day", unique=(("assignment_id", "work_day"),))
activity = resource("activities", "Aktivitas kerja", "description", [
    ref("assignment_id", "Penugasan", "assignments", required=True),
    f("work_day", "Tanggal aktivitas", "date", required=True, index=True),
    f("hours", "Jam aktual", "number", required=True), f("description", "Aktivitas", required=True),
    choice("status", "Status", "diajukan|disetujui|dikembalikan", required=True, default="diajukan", editable=False),
], read=OPS, write=EXEC, period="work_day")

pad = resource("pad", "Monitoring PAD", "reference", [
    ref("order_id", "Order", "orders", required=True),
    f("reference", "Referensi PAD", required=True, unique=True),
    f("potential", "Nilai potensial (IDR)", "money"),
    f("forecast_amount", "Prognosa (IDR)", "money"), f("forecast_on", "Tanggal prognosa", "date", index=True),
    f("actual_amount", "PAD aktual (IDR)", "money"), f("actual_on", "Tanggal aktual", "date", index=True),
    f("issued_on", "Tanggal PAD terbit", "date", index=True),
    f("evidence", "Referensi bukti"),
    choice("status", "Status", "draf|diajukan|ditinjau|disetujui|dikembalikan", required=True, default="draf", editable=False),
], read=FIN+" coordinator", write="admin finance coordinator", period="forecast_on")
pad_snapshot = resource("pad_snapshots", "Snapshot prognosa", "name", [
    f("name", "Nama snapshot", required=True, editable=False),
    f("start_on", "Mulai", "date", required=True, editable=False),
    f("end_on", "Sampai", "date", required=True, editable=False),
    f("snapshot", "Snapshot", "json", required=True, editable=False),
], read=FIN, write="", archive=False)
invoice = resource("invoices", "Tagihan", "number", [
    ref("order_id", "Order", "orders", required=True), f("number", "Nomor invoice", required=True, unique=True),
    choice("kind", "Jenis", "dp|termin|pelunasan", required=True),
    f("amount", "Nilai tagihan (IDR)", "money", required=True),
    f("issued_on", "Tanggal tagihan", "date", required=True, index=True),
    f("due_on", "Jatuh tempo", "date"),
    choice("status", "Status", "terbit|void", required=True, default="terbit", editable=False),
], read=FIN, write="admin finance", period="issued_on", archive=False)
allocation = resource("invoice_allocations", "Alokasi PAD", "amount", [
    ref("invoice_id", "Tagihan", "invoices", required=True), ref("pad_id", "PAD", "pad", required=True),
    f("amount", "Alokasi (IDR)", "money", required=True),
], read=FIN, write="admin finance", unique=(("invoice_id", "pad_id"),))
payment = resource("payments", "Pembayaran", "reference", [
    ref("invoice_id", "Tagihan", "invoices", required=True),
    f("reference", "Referensi pembayaran", required=True, unique=True),
    f("amount", "Pembayaran (IDR)", "money", required=True),
    f("paid_on", "Tanggal bayar", "date", required=True, index=True),
    f("notes", "Catatan rekonsiliasi", "memo"),
], read=FIN, write="admin finance", period="paid_on")
account = resource("account_mappings", "Pemetaan akun pendapatan", "account_code", [
    f("account_code", "Kode perkiraan", required=True, index=True),
    f("source_type", "Tipe transaksi sumber", required=True),
    ref("portfolio_id", "Portofolio", "portfolios"),
    f("recognized_revenue", "Diakui sebagai pendapatan", "boolean", required=True),
    f("evidence", "Referensi persetujuan Finance", required=True),
], read=FIN, write="admin finance", unique=(("account_code", "source_type"),))
revenue_target = resource("revenue_targets", "Target RKAP", "month", [
    ref("portfolio_id", "Portofolio", "portfolios", required=True),
    f("month", "Awal bulan", "date", required=True, index=True),
    f("amount", "Target RKAP (IDR)", "money", required=True),
    f("source_reference", "Referensi RKAP", required=True),
], read=FIN, write="admin finance", period="month", unique=(("portfolio_id", "month"),))
annual_target = resource("annual_revenue_targets", "RKAP tahunan", "year", [
    ref("portfolio_id", "Portofolio", "portfolios", required=True),
    f("year", "Tahun", "integer", required=True, index=True),
    f("amount", "Target RKAP (IDR)", "money", required=True),
    f("source_reference", "Referensi RKAP", required=True),
], read=FIN, write="admin finance", unique=(("portfolio_id", "year"),))
revenue_actual = resource("revenue_actuals", "Realisasi pendapatan resmi", "reference", [
    ref("portfolio_id", "Portofolio", "portfolios", required=True),
    ref("order_id", "Order", "orders"),
    f("reference", "Referensi jurnal", required=True, unique=True),
    f("recognized_on", "Tanggal pengakuan", "date", required=True, index=True),
    f("amount", "Pendapatan (IDR)", "money", required=True),
    f("cost_amount", "Biaya terkait (IDR)", "money"),
    f("evidence", "Referensi bukti", required=True),
    choice("status", "Status", "draf|diakui", required=True, default="draf", editable=False),
], read=FIN, write="admin finance", period="recognized_on")
revenue_forecast = resource("revenue_forecasts", "Forecast pendapatan", "reference", [
    ref("portfolio_id", "Portofolio", "portfolios", required=True),
    ref("order_id", "Order", "orders"), ref("pad_id", "PAD terkait", "pad"),
    f("reference", "Referensi forecast", required=True, unique=True),
    f("forecast_on", "Tanggal forecast", "date", required=True, index=True),
    f("amount", "Forecast (IDR)", "money", required=True),
    f("evidence", "Bukti validasi"),
    choice("status", "Status", "draf|divalidasi|terealisasi", required=True, default="draf", editable=False),
    ref("actual_id", "Realisasi terkait", "revenue_actuals", editable=False),
], read=FIN, write="admin finance", period="forecast_on")

prospect = resource("prospects", "Pipeline prospek", "title", [
    ref("customer_id", "Pelanggan", "customers", required=True),
    ref("service_id", "Layanan", "services", required=True),
    ref("pic_id", "PIC", "employees"), f("title", "Peluang", required=True),
    f("amount", "Nilai peluang (IDR)", "money"), f("probability", "Probabilitas (%)", "number"),
    f("follow_up_on", "Tindak lanjut", "date", index=True),
    choice("status", "Tahap", "prospek|penawaran|negosiasi|menang|kalah", required=True, default="prospek"),
    ref("converted_order_id", "Order hasil konversi", "orders", editable=False, unique=True),
], read=BD, write="admin bd", period="follow_up_on")
followup = resource("followups", "Riwayat tindak lanjut", "description", [
    ref("prospect_id", "Prospek", "prospects", required=True), f("day", "Tanggal", "date", required=True, index=True),
    f("description", "Tindak lanjut", "memo", required=True),
], read=BD, write="admin bd", period="day")
quotation = resource("quotations", "Surat penawaran", "number", [
    ref("prospect_id", "Prospek", "prospects", required=True),
    f("number", "Nomor SPH", required=True, unique=True), f("day", "Tanggal", "date", required=True, index=True),
    f("amount", "Nilai penawaran (IDR)", "money"), f("evidence", "Referensi file"),
], read=BD, write="admin bd", period="day")

users = resource("users", "Akun pengguna", "username", [
    f("username", "Nama pengguna", required=True, unique=True), f("name", "Nama lengkap", required=True),
    choice("role", "Peran", "|".join(ROLE_KEYS), required=True),
    ref("employee_id", "Personel terkait", "employees"),
    f("active", "Aktif", "boolean", required=True, default=True),
    ref("scope_unit_id", "Cakupan unit", "org_units"),
    ref("scope_portfolio_id", "Cakupan portofolio", "portfolios"),
    f("scope_personal", "Hanya data personel terkait", "boolean", required=True, default=False),
    f("password_hash", "Password hash", required=True, editable=False, visible=False),
], read=ADMIN, write=ADMIN, archive=False)
sessions = Table(
    "sessions", metadata, Column("token_hash", String(64), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("expires_at", DateTime(timezone=True), nullable=False, index=True),
)
audit = resource("audit_events", "Log audit", "action", [
    f("actor", "Aktor", required=True, editable=False),
    f("action", "Aksi", required=True, editable=False, index=True),
    f("entity", "Entitas", required=True, editable=False),
    f("record_id", "ID record", "integer", editable=False),
    f("reason", "Alasan", "memo", editable=False), f("detail", "Perubahan", "json", editable=False),
], read=ADMIN, write="", archive=False)
stage_history = resource("stage_history", "Riwayat tahap", "status", [
    ref("stage_id", "Tahap", "project_stages", required=True, editable=False),
    f("status", "Status", required=True, editable=False), f("actor", "Aktor", required=True, editable=False),
    f("reason", "Alasan", "memo", editable=False),
], read=OPS, write="", archive=False)
pad_history = resource("pad_history", "Riwayat PAD", "status", [
    ref("pad_id", "PAD", "pad", required=True, editable=False),
    f("status", "Status", required=True, editable=False),
    f("forecast_on", "Tanggal prognosa", "date", editable=False),
    f("amount", "Prognosa (IDR)", "money", editable=False),
    f("actor", "Aktor", required=True, editable=False), f("reason", "Alasan", "memo", editable=False),
], read=FIN+" coordinator", write="", archive=False)

imports = resource("import_runs", "Riwayat impor", "filename", [
    f("dataset", "Dataset", required=True, editable=False),
    f("filename", "File", required=True, editable=False),
    f("sha256", "SHA-256", required=True, editable=False),
    f("summary", "Hasil validasi", "json", required=True, editable=False),
], read=ADMIN, write="", archive=False, unique=(("dataset", "sha256"),))
ledger = resource("revenue_ledger", "Transaksi pendapatan sumber", "invoice_no", [
    ref("unit_id", "Unit organisasi", "org_units", editable=False),
    f("source_key", "Identitas baris", required=True, unique=True, editable=False, visible=False),
    ref("import_id", "Impor", "import_runs", required=True, editable=False, visible=False),
    f("source_row", "Baris sumber", "integer", required=True, editable=False),
    f("order_no", "Nomor order sumber", editable=False, index=True),
    f("invoice_no", "Nomor invoice", required=True, editable=False, index=True),
    ref("customer_id", "Pelanggan", "customers", editable=False),
    f("kind", "Tipe transaksi", required=True, editable=False),
    f("invoice_on", "Tanggal invoice", "date", required=True, editable=False, index=True),
    f("currency", "Mata uang", required=True, editable=False, index=True),
    f("exchange_rate", "Kurs sumber", "number", editable=False),
    f("amount", "Nilai asli", "money", required=True, editable=False),
    f("account_code", "Kode perkiraan", required=True, editable=False, index=True),
    f("unit", "Unit kerja", required=True, editable=False),
    f("duplicate_candidate", "Kandidat duplikasi", "boolean", required=True, editable=False, default=False),
], read=FIN, write="", archive=False, period="invoice_on")
ledger_review = resource("ledger_reviews", "Review baris transaksi", "decision", [
    ref("ledger_id", "Baris transaksi", "revenue_ledger", required=True),
    choice("decision", "Keputusan", "masukkan|keluarkan", required=True),
    f("reason", "Bukti hasil rekonsiliasi", "memo", required=True),
], read=FIN, write="admin finance", archive=False, unique=(("ledger_id",),))
workload_reference = resource("workload_reference", "Baseline FTE sumber", "source_person", [
    f("source_key", "Identitas sumber", required=True, unique=True, editable=False, visible=False),
    f("source_person", "Nama sumber", required=True, editable=False),
    ref("order_id", "Order", "orders", required=True, editable=False),
    ref("employee_id", "Personel terverifikasi", "employees"),
    f("month", "Bulan order", "date", required=True, editable=False, index=True),
    f("team_size", "Jumlah personel", "integer", editable=False),
    f("sampling", "Titik sampling", "integer", editable=False),
    f("reported_hours", "Jam sumber", "number", editable=False),
    f("reported_fte", "FTE sumber", "number", editable=False),
], read=OPS, write=COORD, period="month", archive=False)
fte_observation = resource("fte_observations", "FTE TKDN sumber", "source_person", [
    f("source_key", "Identitas sumber", required=True, unique=True, editable=False, visible=False),
    ref("import_id", "Impor", "import_runs", required=True, editable=False, visible=False),
    f("source_row", "Baris Input Hari", "integer", required=True, editable=False),
    f("source_person", "Personel sumber", required=True, editable=False),
    ref("employee_id", "Personel terverifikasi", "employees"),
    f("month", "Bulan pelaksanaan", "date", editable=False, index=True),
    f("source_orders", "Nomor order sumber", "memo", editable=False),
    f("source_customer", "Pelanggan sumber", editable=False),
    f("work", "Lingkup pekerjaan sumber", "memo", editable=False),
    f("work_type", "Jenis pekerjaan", editable=False),
    f("quantity", "Jumlah produk sumber", "number", editable=False),
    choice("basis", "Dasar waktu", "aktual|estimasi|belum tersedia", required=True, editable=False),
    f("person_days", "Hari-orang", "number", editable=False),
    f("effective_days", "Hari efektif bulan", "number", editable=False),
    f("hours", "Jam sumber", "number", editable=False),
    f("fte", "FTE sumber", "number", editable=False),
], read=OPS, write=COORD, period="month", archive=False)
fte_order_link = Table(
    "fte_order_links", metadata,
    Column("observation_id", ForeignKey("fte_observations.id", ondelete="RESTRICT"), primary_key=True),
    Column("order_id", ForeignKey("orders.id", ondelete="RESTRICT"), primary_key=True, index=True),
)
source_reference = resource("source_references", "Referensi workbook", "label", [
    f("source_key", "Identitas", required=True, unique=True, editable=False, visible=False),
    f("dataset", "Dataset", required=True, editable=False),
    f("sheet", "Sheet", required=True, editable=False), f("row_no", "Baris", "integer", required=True, editable=False),
    f("label", "Referensi", required=True, editable=False),
    f("source_data", "Isi sumber", "json", required=True, editable=False),
], read=ADMIN, write="", archive=False)


login_limits = Table(
    "login_limits", metadata, Column("key", String(64), primary_key=True),
    Column("count", Integer, nullable=False), Column("until", DateTime(timezone=True), nullable=False, index=True),
)


certificate_file = resource("certificate_files", "Lampiran sertifikat", "filename", [
    ref("certificate_id", "Sertifikat", "certificates", required=True, editable=False),
    f("filename", "Nama file", required=True, editable=False),
    f("size", "Ukuran", "integer", required=True, editable=False),
    f("sha256", "SHA-256", required=True, editable=False),
    f("content", "Isi file", "file", required=True, editable=False, visible=False),
], read=OPS, write="", archive=False)
