import { useEffect, useMemo, useState } from "react";
import {
  Archive, ArrowDownToLine, ArrowRight, CalendarDays, ChevronLeft, ChevronRight, ClipboardList, FileUp,
  Filter, LayoutGrid, List, MoreHorizontal, Plus, Search, Upload, X,
} from "lucide-react";
import { api, date, link, money, month, number, query, today, useRequest } from "./api";
import { roleNames, tabsFor } from "./navigation";
import { catalogFilters, OrderTeamEditor, PersonnelWorkload, requirementPayload, teamPayload } from "./personnel";
import { Banner, Dialog, Download, Empty, Field, formatCell, Loading, PersonLoad, Reference, Tag } from "./ui";
import { OrderBilling, PersonnelSchedule, TkdnTargets, registrationLabels } from "./work-display";
import { CustomerProfile, CustomerRecordActions, IdentityReview, RenewalCalendar } from "./continuity";
import { CustomerAnalytics, MarketMap, PipelineSummary, ServiceMatrix } from "./commercial";
import { DataQuality } from "./governance";
import { OrderFinanceOverview, ResultsRegister, SupportingFiles } from "./order-views";
import { TaskLetterVerifiers } from "./task-letters";
import { PersonnelFteHistory } from "./fte-workload";

const columns = {
  action_items: ["alert_type", "reason", "priority", "owner_id", "due_on", "status"],
  orders: ["erp_no", "title", "customer_id", "portfolio_id", "unit_id", "received_on", "target_on", "status"],
  applications: ["number", "order_id", "regulator_status", "received_on", "uploaded_on", "target_on"],
  products: ["name", "brand", "model", "order_id", "actual_tkdn", "status"],
  project_stages: ["sequence", "name", "order_id", "pic_id", "target_on", "status"],
  documents: ["name", "order_id", "required", "applicable", "due_on", "status"],
  issues: ["title", "order_id", "pic_id", "category", "due_on", "status"],
  assignments: ["letter_no", "employee_id", "order_id", "assignment_role", "start_on", "end_on", "status"],
  pad: ["reference", "order_id", "forecast_amount", "forecast_on", "actual_amount", "issued_on", "status"],
  certificates: ["number", "order_id", "result_type", "issued_on", "expires_on", "expiry_status"],
  employees: ["npp", "name", "position", "staff_portfolio", "service_area", "unit_id", "employee_state", "fte_order_history", "actual_load"],
  competencies: ["employee_id", "name", "category", "issued_on", "expires_on", "source_status"],
  workload_reference: ["source_person", "order_id", "employee_id", "month", "reported_hours", "reported_fte"],
  fte_observations: ["source_person", "employee_id", "source_orders", "month", "basis", "person_days", "hours", "fte"],
  annual_revenue_targets: ["year", "portfolio_id", "amount", "source_reference"],
  customers: ["name", "sector", "location"],
  customer_legal_documents: ["title", "customer_id", "kind", "issued_on", "status"],
  task_letters: ["letter_no", "phase", "order_id", "subject", "start_on", "end_on"],
  prospects: ["title", "customer_id", "amount", "probability", "follow_up_on", "status"],
  invoices: ["number", "order_id", "kind", "amount", "issued_on", "status"],
  revenue_ledger: ["invoice_no", "order_no", "invoice_on", "kind", "currency", "amount", "duplicate_candidate"],
  workflows: ["name", "service_id", "revision", "status"],
  audit_events: ["created_at", "actor", "action", "entity", "record_id"],
  source_references: ["label", "sheet", "row_no"],
  import_runs: ["created_at", "dataset", "filename", "sha256"],
};
const FIELDS = {
  created_at: { name: "created_at", label: "Waktu", kind: "datetime" },
  expiry_status: { name: "expiry_status", label: "Status berlaku", kind: "select" },
  employee_state: { name: "employee_state", label: "Status personel" },
  actual_load: { name: "actual_load", label: "Beban aktual bulan ini" },
  fte_order_history: { name: "fte_order_history", label: "Riwayat order FTE" },
};
const links = {
  orders: [
    ["applications", "applications", "order_id", "Permohonan SIINas"],
    ["products", "products", "order_id", "Produk"],
    ["tracking", "project_stages", "order_id", "Tahap pekerjaan"],
    ["documents", "documents", "order_id", "Checklist"],
    ["certificates", "certificates", "order_id", "Laporan & sertifikat"],
    ["tracking", "issues", "order_id", "Kendala"],
    ["assignments", "assignments", "order_id", "Penugasan"],
    ["pad", "pad", "order_id", "PAD"],
    ["invoices", "invoices", "order_id", "Tagihan"],
  ],
  customers: [["orders", "orders", "customer_id", "Histori order"], ["customers", "contacts", "customer_id", "Kontak"], ["revenue", "revenue_ledger", "customer_id", "Transaksi sumber"]],
  employees: [["competency", "competencies", "employee_id", "Kompetensi"], ["assignments", "assignments", "employee_id", "Penugasan"]],
  invoices: [["invoices", "payments", "invoice_id", "Pembayaran"], ["invoices", "invoice_allocations", "invoice_id", "Alokasi PAD"]],
  project_stages: [["tracking", "stage_history", "stage_id", "Riwayat perubahan"],
    ["documents", "documents", "stage_id", "Dokumen bukti tahap"]],
  workflows: [["master", "workflow_steps", "workflow_id", "Tahap workflow"], ["master", "document_templates", "workflow_id", "Template dokumen"]],
  prospects: [["prospects", "followups", "prospect_id", "Tindak lanjut"], ["prospects", "quotations", "prospect_id", "Surat penawaran"]],
  documents: [["documents", "document_revisions", "document_id", "Versi dokumen"]],
  certificates: [["certificates", "certificate_files", "certificate_id", "Lampiran sertifikat"]],
  applications: [["products", "products", "application_id", "Produk permohonan"]],
  products: [["certificates", "certificates", "product_id", "Sertifikat produk"]],
  pad: [["pad", "pad_history", "pad_id", "Riwayat PAD"]],
};
const titles = Object.fromEntries([
  ["start", "Mulai tahap"], ["complete", "Selesaikan tahap"], ["next", "Lanjut tahap"],
  ["confirm-work", "Konfirmasi sudah dikerjakan"], ["issue", "Catat atau koreksi PAD terbit"], ["reopen", "Buka kembali"], ["skip", "Lewati tahap opsional"],
  ["approve", "Setujui"], ["request-revision", "Minta revisi"], ["close", "Tutup kendala"], ["end", "Akhiri penugasan"],
  ["publish", "Publikasikan workflow"], ["clone", "Salin menjadi draf"], ["submit", "Ajukan"], ["review", "Tandai ditinjau"],
  ["return", "Kembalikan"], ["void", "Batalkan tagihan"], ["recognize", "Akui pendapatan"],
  ["validate", "Validasi forecast"], ["reconcile", "Tautkan realisasi"], ["convert", "Konversi ke order"],
  ["archive", "Arsipkan"], ["upload", "Unggah revisi"], ["upload-cert", "Unggah sertifikat"], ["download", "Unduh file"],
]);
const actionRoles = {
  workflows: ["admin"], project_stages: ["admin", "coordinator", "pic"],
  documents: ["admin", "reviewer"], issues: ["admin", "coordinator", "pic"], assignments: ["admin", "coordinator", "pic"],
  activities: ["admin", "coordinator"], pad: ["admin", "finance", "coordinator"], invoices: ["admin", "finance"],
  revenue_actuals: ["admin", "finance"], revenue_forecasts: ["admin", "finance"], prospects: ["admin", "bd"],
};
const stateActions = {
  workflows: { draf: ["publish", "clone"], aktif: ["clone"], digantikan: ["clone"] },
  project_stages: { menunggu: ["start"], berjalan: ["next", "complete"], selesai: ["reopen"], dilewati: ["reopen"] },
  documents: { diterima: ["approve", "request-revision"], disetujui: ["request-revision"] },
  issues: { terbuka: ["close"] }, assignments: { draf: ["approve"], disetujui: ["confirm-work", "end"], berakhir: ["confirm-work"] },
  activities: { diajukan: ["approve", "return"], disetujui: ["return"], dikembalikan: ["approve"] },
  pad: { draf: ["submit"], diajukan: ["review", "return"], ditinjau: ["approve", "return"], disetujui: ["issue", "return"], dikembalikan: ["submit"] },
  invoices: { terbit: ["void"] }, revenue_actuals: { draf: ["recognize"] },
  revenue_forecasts: { draf: ["validate"], divalidasi: ["reconcile"] },
  prospects: { menang: ["convert"] },
};
const reasonActions = ["archive", "reopen", "return", "request-revision", "void", "publish", "skip"];

export function Heading({ title, subtitle, children }) {
  return <div className="page-heading">
    <div><h1>{title}</h1>{subtitle && <p>{subtitle}</p>}</div>
    {children && <div className="page-actions">{children}</div>}
  </div>;
}

export function canEdit(name, row, spec) {
  if (!spec.writable || row.archived) return false;
  if (["workflows", "assignments", "revenue_actuals", "revenue_forecasts"].includes(name)) return row.status === "draf";
  if (name === "invoices") return row.status !== "void";
  if (name === "prospects") return !row.converted_order_id || Boolean(row.certificate_id);
  if (["project_stages", "documents", "activities"].includes(name)) return !["selesai", "dilewati", "disetujui"].includes(row.status);
  if (name === "pad") return ["draf", "dikembalikan"].includes(row.status);
  return true;
}

function availableActions(name, row, role, spec) {
  if (row.archived || (name === "project_stages" && ["Open ERP", "Open ERP dan pencatatan SIINas"].includes(row.name))) return [];
  const choices = actionRoles[name]?.includes(role) ? stateActions[name]?.[row.status] || [] : [];
  const result = choices.filter((action) => (name !== "pad" || role !== "coordinator" || action === "submit")
    && (name !== "assignments" || role !== "pic" || action === "confirm-work")
    && (name !== "prospects" || !row.converted_order_id));
  if (name === "project_stages" && row.optional && choices.some((action) => action === "start" || action === "complete")) {
    result.push("skip");
  }
  if (name === "documents" && spec.writable) result.unshift("upload");
  if (name === "certificates" && spec.writable) result.unshift("upload-cert");
  if (spec.archivable && (name !== "workflows" || row.status === "draf") && !(name === "revenue_actuals" && row.status === "diakui")) {
    result.push("archive");
  }
  return result;
}

function DefaultInput({ name, field, value, onChange, initialLabel, filters }) {
  const change = (event) => onChange(field.kind === "boolean" ? event.target.checked : event.target.value);
  if (field.ref) return <Reference resource={name} field={field.name} value={value} onChange={onChange} initialLabel={initialLabel} filters={filters} ariaLabel={field.label} />;
  if (field.kind === "boolean") return <input className="check" type="checkbox" checked={Boolean(value)} onChange={change} />;
  if (field.kind === "select") return <select required={field.required} value={value ?? ""} onChange={change}>
    <option value="">Pilih {field.label.toLowerCase()}</option>
    {field.choices.map((option) => <option value={option} key={option}>{roleNames[option] || option}</option>)}
  </select>;
  if (field.kind === "memo") return <textarea rows={3} required={field.required} value={value ?? ""} onChange={change} maxLength={10000} />;
  const type = ["date", "number"].includes(field.kind) ? field.kind : ["integer", "money"].includes(field.kind) ? "number" : "text";
  return <input
    required={field.required} type={type} value={value ?? ""} onChange={change}
    step={field.kind === "number" || field.kind === "money" ? "any" : undefined}
    maxLength={type === "text" ? 255 : undefined}
  />;
}

const orderReferences = {
  customer_id: ["customers", "pelanggan"], portfolio_id: ["portfolios", "portofolio"],
  subportfolio_id: ["subportfolios", "subportofolio"], service_id: ["services", "jasa"],
  work_type_id: ["work_catalog", "jenis pekerjaan"], catalog_product_id: ["work_catalog", "produk katalog"],
};

function AddOrderReference({ field, values, resources, onCreated }) {
  const entry = orderReferences[field];
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (!entry || !resources[entry[0]]?.creatable) return null;
  const [target, noun] = entry;
  const needsPortfolio = ["services", "subportfolios"].includes(target);
  const catalog = target === "work_catalog";
  const needsCode = target !== "customers" && !catalog;
  if ((needsPortfolio && !values.portfolio_id) || (catalog && !values.service_id)) return null;
  async function save() {
    const body = { name: name.trim() };
    if (needsCode) body.code = code.trim();
    if (needsPortfolio) body.portfolio_id = values.portfolio_id;
    if (target === "services" && values.subportfolio_id) body.subportfolio_id = values.subportfolio_id;
    if (catalog) {
      body.service_id = values.service_id;
      body.kind = field === "work_type_id" ? "jenis pekerjaan" : "produk";
    }
    if (!body.name || (needsCode && !body.code)) {
      setError(needsCode ? "Isi nama dan kode yang diminta." : "Isi nama yang diminta.");
      return;
    }
    setError("");
    setBusy(true);
    try {
      const item = await api("/records/" + target, { method: "POST", body });
      onCreated(String(item.id));
      setName("");
      setCode("");
      setOpen(false);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }
  return <>
    <button className="text-link field-link" type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
      {open ? "Tutup formulir " + noun : "Tambah " + noun + " baru"}
    </button>
    {open && <div className="field-inset stack">
      {error && <Banner tone="error">{error}</Banner>}
      <Field label={"Nama " + noun + " baru"}><input value={name} maxLength={255} onChange={event => setName(event.target.value)} /></Field>
      {needsCode && <Field label={"Kode " + noun}><input value={code} maxLength={40} onChange={event => setCode(event.target.value)} /></Field>}
      <button className="button primary" type="button" disabled={busy} onClick={save}>Simpan {noun}</button>
    </div>}
  </>;
}

function EditRecord({ name, spec, row, labels, seed, initialTeam = [], initialRequirements = [], onChange, onClose, resources }) {
  const editing = Boolean(row);
  const [values, setValues] = useState(() => Object.fromEntries(spec.fields.filter((f) => f.editable).map((f) =>
    [f.name, row ? row[f.name] : seed?.[f.name] ?? f.default ?? ""])));
  const [team, setTeam] = useState(() => editing ? initialTeam : seed?.pic_id ? [{ employee_id: seed.pic_id, role: "PIC" }] : []);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [products, setProducts] = useState([]);
  const [requirements, setRequirements] = useState(initialRequirements);
  const orderForm = name === "orders";
  const parentOrder = useRequest(name === "products" && values.order_id ? "/records/orders/" + values.order_id : null);
  const allowApplication = String(parentOrder.data?.item.id) === String(values.order_id) && parentOrder.data?.uses_siinas;
  const service = useRequest(orderForm && values.service_id ? "/records/services/" + values.service_id : null);
  const surveyFields = ["survey_end_planned_on", "survey_end_actual_on", "documents_ready_on"];
  const pivot = ["portfolio_id", "subportfolio_id", "service_id"];
  const fieldOrder = field => {
    const index = pivot.indexOf(field.name);
    return index < 0 ? spec.fields.indexOf(field) + 3 : index;
  };
  const fixedFields = name === "task_letters" ? ["order_id", "phase"] :
    name === "customer_legal_documents" ? ["customer_id", "kind"] : [];
  const editable = spec.fields.filter(f => f.editable && !(editing && fixedFields.includes(f.name))
    && !(name === "customer_legal_documents" && !editing && f.name === "status")
    && (name !== "prospects" || !row?.converted_order_id || ["renewed_certificate_id", "follow_up_on", "next_action"].includes(f.name)) && (!orderForm || (
    !["pic_id", "complexity"].includes(f.name) && (!row?.erp_no || f.name !== "erp_no") &&
    (!editing || !["service_id", "portfolio_id"].includes(f.name)) &&
    (!surveyFields.includes(f.name) || service.data?.item.code === "PIK-TKDN")
  )) && !(name === "products" && f.name === "application_id" && !allowApplication)
      && !(name === "certificates" && f.name === "expires_on" && values.validity !== "berlaku_sampai"))
    .sort((a, b) => orderForm ? fieldOrder(a) - fieldOrder(b) : 0);
  const setField = (field, value) => setValues(old => ({ ...old,
    ...(field === "portfolio_id" && orderForm ? { subportfolio_id: "", service_id: "" } : {}),
    ...(field === "subportfolio_id" && orderForm && !editing ? { service_id: "" } : {}),
    ...(pivot.includes(field) && orderForm ? { work_type_id: "", catalog_product_id: "" } : {}),
    ...(name === "products" && field === "order_id" ? { catalog_product_id: "", application_id: "" } : {}),
    ...(field === "customer_id" && (orderForm || name === "prospects") ? { site_id: "" } : {}),
    [field]: value,
  }));
  const submit = async (event) => {
    event.preventDefault();
    const data = {};
    for (const field of editable) {
      const value = values[field.name];
      if (editing && String(value ?? "") === String(row[field.name] ?? "")) continue;
      if (!editing && (value === "" || value === null || value === undefined) && !field.required) continue;
      data[field.name] = value === "" ? null : value;
    }
    if (name === "certificates" && editing && values.validity !== "berlaku_sampai" && row.expires_on) data.expires_on = null;
    if (orderForm) {
      if (!editing && products.length) data.products = products.map(name => ({ name: name.trim() }));
      const required = requirementPayload(requirements);
      if (required.some(item => !item.name)) {
        setError("Isi nama kompetensi pada setiap baris persyaratan.");
        return;
      }
      const selected = teamPayload(team);
      if (!editing || JSON.stringify(selected) !== JSON.stringify(teamPayload(initialTeam))) data.team = selected;
      if ((!editing && required.length) || (editing && JSON.stringify(required) !== JSON.stringify(requirementPayload(initialRequirements)))) {
        data.competency_requirements = required;
      }
    }
    if (values.password) data.password = values.password;
    if (editing) data.version = row.version;
    setError(""); setBusy(true);
    try {
      const result = await api("/records/" + name + (editing ? "/" + row.id : ""), { method: editing ? "PATCH" : "POST", body: data });
      onChange(result.id);
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  };
  return <form className="stack" onSubmit={submit}>
    {error && <Banner tone="error">{error}</Banner>}
    <div className="field-grid">
      {editable.map(definition => {
        const field = definition.name === "expires_on" && name === "certificates" ? { ...definition, required: true } : definition;
        return <div className="field-with-action" key={field.name}>
          <Field label={field.label} required={field.required}>
            <DefaultInput name={name} field={field} value={values[field.name]} onChange={value => setField(field.name, value)}
              filters={catalogFilters(field.name, values)}
              initialLabel={String(values[field.name]) === String(row?.[field.name]) ? labels?.[field.name]?.[row?.[field.name]] : undefined} />
          </Field>
          {orderForm && <AddOrderReference field={field.name} values={values} resources={resources}
            onCreated={value => setField(field.name, value)} />}
        </div>;
      })}
      {name === "users" && <Field label={editing ? "Kata sandi baru (opsional)" : "Kata sandi"} required={!editing}>
        <input type="password" autoComplete="new-password" minLength={12} required={!editing} onChange={(event) => setValues((old) => ({ ...old, password: event.target.value }))} />
      </Field>}
    </div>
    {orderForm && !row?.erp_no && <p className="muted">Kosongkan nomor ERP untuk membuat draf. Isi nomor ERP melalui Edit record setelah order dibuka di ERP.</p>}
    {orderForm && !editing && <section className="related stack">
      <div className="button-row"><h3>Jenis produk</h3>
        <span className="muted">{number(new Set(products.map(value => value.trim().toLocaleLowerCase("id-ID")).filter(Boolean)).size)} jenis</span>
        <button type="button" className="button secondary"
        disabled={products.length >= 200} onClick={() => setProducts(old => [...old, ""])}><Plus size={16} /> Tambah produk</button></div>
      {products.map((product, index) => <div className="button-row" key={index}>
        <Field label={"Jenis produk " + (index + 1)} required><input required maxLength={255} value={product}
          onChange={event => setProducts(old => old.map((value, i) => i === index ? event.target.value : value))} /></Field>
        <button type="button" className="icon-button" aria-label={"Hapus produk " + (index + 1)}
          onClick={() => setProducts(old => old.filter((_, i) => i !== index))}><X size={16} /></button>
      </div>)}
    </section>}
    {orderForm && ["baru", "berjalan"].includes(values.status || "baru") &&
      <OrderTeamEditor values={values} orderId={row?.id} team={team} onChange={setTeam}
        requirements={requirements} onRequirementsChange={setRequirements} products={products} />}
    <footer className="dialog-actions"><button type="button" className="button secondary" onClick={onClose}>Batal</button>
      <button className="button primary" disabled={busy}>{busy ? "Menyimpan..." : "Simpan"}</button></footer>
  </form>;
}

function ActionForm({ name, row, action, onDone, onCancel }) {
  const [value, setValue] = useState(() => ({ version: row.version,
    ...(action === "confirm-work" ? { worked_on: row.worked_on || today() } : {}),
    ...(action === "issue" ? { issued_on: row.issued_on || today() } : {}),
  }));
  const [file, setFile] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const field = (key) => ({ value: value[key] || "", onChange: (event) => setValue({ ...value, [key]: event.target.value }) });
  async function submit(event) {
    event.preventDefault();
    setError(""); setBusy(true);
    try {
      if (action === "upload" || action === "upload-cert") {
        const body = new FormData();
        body.append("file", file);
        const path = action === "upload" ? "/documents/" + row.id + "/revisions" : "/certificates/" + row.id + "/files";
        await api(path + query({ version: row.version }), { method: "POST", body });
      } else {
        const target = action === "archive" ? "archive" : "actions/" + action;
        await api("/records/" + name + "/" + row.id + "/" + target, { method: "POST", body: value });
      }
      onDone();
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  }
  return <form onSubmit={submit} className="action-panel stack">
    <h3>{titles[action]}</h3>
    {error && <Banner tone="error">{error}</Banner>}
    {reasonActions.includes(action) || (name === "assignments" && action === "approve") ?
      <Field label={action === "approve" ? "Alasan jika jadwal beririsan atau kapasitas kurang" : action === "publish" ? "Referensi persetujuan" : "Alasan"} required={reasonActions.includes(action)}>
        <textarea rows={2} required={reasonActions.includes(action)} maxLength={1000} {...field("reason")} />
      </Field> : null}
    {action === "convert" && <div className="field-grid">
      <Field label="Nomor order ERP (opsional)"><input {...field("erp_no")} /></Field>
      <Field label="Nomor SPH"><input {...field("quotation_no")} /></Field>
      <Field label="Tanggal masuk"><input type="date" {...field("received_on")} /></Field>
    </div>}
    {action === "confirm-work" && <Field label="Tanggal aktual dikerjakan" required><input type="date" required max={today()} {...field("worked_on")} /></Field>}
    {action === "issue" && <Field label="Tanggal PAD terbit" required><input type="date" required max={today()} {...field("issued_on")} /></Field>}
    {action === "reconcile" && <Field label="Realisasi resmi" required>
      <Reference resource={name} field="actual_id" value={value.actual_id} onChange={(id) => setValue({ ...value, actual_id: Number(id) })} />
    </Field>}
    {(action === "upload" || action === "upload-cert") && <Field label="Lampiran (maksimal 2 MiB)" required>
      <input type="file" required onChange={(event) => setFile(event.target.files[0])} />
    </Field>}
    {action === "publish" && <p>Versi ini akan digunakan untuk order baru pada layanan yang sama.</p>}
    <div className="button-row"><button type="button" className="button secondary" onClick={onCancel}>Batal</button>
      <button className="button primary" disabled={busy}>{busy ? "Memproses..." : "Konfirmasi"}</button></div>
  </form>;
}

function actionDestination(row) {
  const destinations = {
    orders: ["orders", "orders"], certificates: ["certificates", "certificates"],
    employees: ["personnel", "employees"], competencies: ["personnel", "competencies"],
    prospects: ["prospects", "prospects"], invoices: ["invoices", "invoices"],
    revenue_targets: ["revenue", "revenue_targets"], revenue_ledger: ["revenue", "revenue_ledger"],
  };
  const target = destinations[row.entity];
  return target && link(target[0], { tab: target[1], id: row.entity_id });
}

function LinkedDetail({ name, row, resources, revision }) {
  const paths = {
    orders: "/orders/" + row.id + "/context", invoices: "/analytics/invoices/" + row.id,
    issues: "/analytics/issues/" + row.id, applications: "/analytics/applications/" + row.id, assignments: "/assignments/" + row.id + "/check",
    forecast_snapshots: "/intelligence/forecast/snapshots/" + row.id + "/evaluation",
  };
  const { data, loading, error } = useRequest(paths[name] || null, revision);
  const available = links[name]?.filter(([, entity]) => resources[entity] &&
    (name !== "orders" || entity !== "applications" || data?.uses_siinas)) || [];
  return <>
    {name === "orders" && data?.operational_position && <div className="inline-summary">
      <span>Posisi pekerjaan <Tag value={data.operational_position} /></span>
      <span><Tag value={registrationLabels[data.registration_state]} /></span>
      {data.source_fte_rows > 0 && <a className="text-link" href={link("workload", {
        tab: "fte_observations", fte_order_id: row.id,
      })}>Lihat FTE sumber</a>}
      {data.position === "Invoicing" && resources.revenue_ledger &&
        <a className="text-link" href={link("invoices", { tab: "revenue_ledger", f_order_no: row.erp_no })}>Lihat bukti invoice</a>}
    </div>}
    {name === "action_items" && actionDestination(row) && <a className="button secondary" href={actionDestination(row)}>Buka record terkait</a>}
    {name === "customers" && <div className="stack">
      <CustomerRecordActions customer={row} resources={resources} />
      <a className="text-link" href={link("customers", { tab: "customer_360", id: row.id })}>Customer 360°</a>
    </div>}
    {data?.has_tkdn_letters && <a className="button secondary" href={link("assignments", {
      tab: "task_letters", f_order_id: row.id,
    })}>Surat Tugas TKDN</a>}
    {["certificates", "applications", "products", "issues"].includes(name) && row.order_id && resources.orders &&
      <a className="button secondary" href={link("orders", { id: row.order_id })}>Lihat order terkait</a>}
    {name === "project_stages" && resources.documents && <p className="muted">Lampiran bukti opsional. Buka Dokumen bukti tahap untuk mengunggah file.</p>}
    {name === "forecast_snapshots" && data && <div className="related stack">
      <h3>Evaluasi forecast · {data.month.slice(0, 7)} · IDR</h3>
      <p className="muted">Cut-off aktual {date(data.cutoff)}. Selisih tersedia setelah bulan berakhir dan jurnal telah tercatat.</p>
      <dl className="finance-summary">
        <div><dt>Aktual diakui</dt><dd>{money(data.actual)}</dd></div>
        <div><dt>Forecast statistik</dt><dd>{money(data.statistical)}</dd></div>
        <div><dt>Selisih aktual dan statistik</dt><dd>{money(data.statistical_variance)}</dd></div>
        <div><dt>Forecast bottom-up</dt><dd>{money(data.bottom_up)}</dd></div>
        <div><dt>Selisih aktual dan bottom-up</dt><dd>{money(data.bottom_up_variance)}</dd></div>
      </dl>
    </div>}
    {name === "orders" && data && <>
      {data.product_types != null && <p className="inline-summary">Jumlah jenis produk <strong>{number(data.product_types)}</strong></p>}
      <TkdnTargets timing={data.tkdn_schedule} />
      <OrderBilling billing={data.billing} orderId={row.id} resources={resources} />
    </>}
    {name === "orders" && (data?.team?.length > 0 || data?.previous_team?.length > 0) && <div className="related">
      <h3>Tim order</h3>
      {data.team.length > 0 && <ul className="personnel-facts">{data.team.map(member =>
        <li key={member.employee_id + member.role}>{member.name} · {member.role}
          {member.assigned_on && " · " + date(member.assigned_on)}</li>)}</ul>}
      {data.previous_team.length > 0 && <details><summary>Riwayat anggota yang diganti</summary>
        <ul className="personnel-facts">{data.previous_team.map((member, index) =>
          <li key={index}>{member.name} · {member.role} · {date(member.assigned_on)} – {date(member.released_on)}</li>)}</ul>
      </details>}
    </div>}
    {name === "orders" && data && data.related_counts.project_stages > 0 && <p className="inline-summary">
      {data.stages_completed} dari {data.related_counts.project_stages} tahap selesai
    </p>}
    {name === "invoices" && data && <div className="inline-summary key-figures">
      <span>Dibayar <strong>{money(data.paid)}</strong></span><span>Dialokasikan <strong>{money(data.allocated)}</strong></span>
      <span>Saldo <strong>{money(data.balance)}</strong></span>
    </div>}
    {name === "issues" && data && <div className="inline-summary key-figures">
      <span>Umur kendala <strong>{data.aging_workdays ?? "N/A"} hari kerja</strong></span>
      <span>Keterlambatan <strong>{data.overdue_workdays ?? "N/A"} hari kerja</strong></span>
    </div>}
    {name === "applications" && data && <div className="inline-summary key-figures">
      <span>Hari kerja sejak diterima <strong>{data.elapsed ?? "N/A"}</strong></span>
      <span>SLA <strong>{data.on_time == null ? "N/A" : data.on_time ? data.complete ? "Tepat waktu" : "Dalam target" : "Terlambat"}</strong></span>
    </div>}
    {name === "assignments" && data && <div className="inline-summary stack">
      <strong>Validasi penugasan</strong>
      {data.period_complete === false ? <span>Tanggal berakhir belum tersedia.</span> : <>
        <span>{data.missing.length ? "Kompetensi perlu dilengkapi: " + data.missing.join(", ") : "Tidak ada syarat kompetensi yang belum terpenuhi."}</span>
        <span>Jam harian {number(data.daily_hours)} · Sisa kapasitas periode {number(data.remaining)} jam · Jadwal beririsan {data.conflicts.length}</span>
      </>}
    </div>}
    {error && <Banner tone="error">{error}</Banner>}
    {available.length > 0 && <div className="related">
      <h3>Data terkait</h3>
      {available.map(([page, entity, relation, label]) => <a className="related-link" href={link(page, { tab: entity, ["f_" + relation]: row.id })}
        key={entity}>{label}<span>{data?.related_counts?.[entity] ?? null}<ArrowRight size={16} /></span></a>)}
    </div>}
    {name === "source_references" && row.source_data?.order_id && resources.orders &&
      <a className="button secondary" href={link("orders", { id: row.source_data.order_id })}>Lihat order terkait</a>}
    {name === "certificate_files" && <Download href={"/certificates/files/" + row.id + "/download"}>Unduh sertifikat</Download>}
    {name === "document_revisions" && <Download href={"/documents/revisions/" + row.id + "/download"}>Unduh file</Download>}
    {name === "revenue_ledger" && resources.ledger_reviews?.creatable && <a className="button secondary"
      href={link("revenue", { tab: "ledger_reviews", f_ledger_id: row.id })}>Review transaksi</a>}
  </>;
}

function RecordPanel({ name, spec, id, seed, meta, user, onClose, onSaved, readOnly = false, autoEdit = false }) {
  const [revision, setRevision] = useState(0);
  const [view, setMode] = useState(id ? (autoEdit && spec.writable ? "edit" : "detail") : "create");
  const [action, setAction] = useState("");
  const [message, setMessage] = useState("");
  const { data, error, loading } = useRequest(id ? "/records/" + name + "/" + id : null, revision);
  const row = data?.item;
  const mode = view === "edit" && row && !canEdit(name, row, spec) ? "detail" : view;
  const detailFields = spec.fields.filter(field => (name !== "orders" || (
    field.name !== "complexity" && (data?.uses_siinas || !["survey_end_planned_on", "survey_end_actual_on", "documents_ready_on"].includes(field.name))
  )) && (name !== "products" || field.name !== "application_id" || row?.application_id));
  const saved = (newId) => {
    setRevision((v) => v + 1);
    setAction("");
    setMode("detail");
    onSaved(newId);
    setMessage("Perubahan berhasil disimpan.");
  };
  return <Dialog title={mode === "create" ? (name === "orders" ? "Buat order" : "Tambah " + spec.title) : mode === "edit" ? "Edit " + spec.title : spec.title}
    subtitle={row ? String(row[spec.label] ?? row.draft_no ?? "#" + row.id) : null} onClose={onClose} wide={name === "orders" && mode !== "detail"}>
    {mode === "create" && <EditRecord name={name} spec={spec} seed={seed} resources={meta.resources} onChange={saved} onClose={onClose} />}
    {error && <Banner tone="error">{error}</Banner>}
    {loading && !row && <Loading />}
    {row && mode === "edit" && <EditRecord name={name} spec={spec} row={row} labels={data.labels} initialTeam={data.team}
      initialRequirements={data.competency_requirements} resources={meta.resources} onChange={saved} onClose={() => setMode("detail")} />}
    {row && mode === "detail" && <div className="stack">
      {message && <Banner tone="success">{message}</Banner>}
      <dl className="record-detail">
        {detailFields.map((field) => <div key={field.name}><dt>{field.label}</dt><dd>{name === "revenue_ledger" && field.name === "amount" ? number(row.amount) + " " + row.currency : formatCell(field, row[field.name], data.labels)}</dd></div>)}
        {row.archived && <div><dt>Status arsip</dt><dd>Diarsipkan</dd></div>}
      </dl>
      {data.competency_requirements?.length > 0 && <section className="related">
        <h3>Syarat kompetensi order</h3>
        <ul className="personnel-facts">{data.competency_requirements.map(item => <li key={item.name + item.assignment_role}>
          {item.name} · {item.assignment_role === "semua" ? "PIC dan Assessor" : item.assignment_role}
          {item.certificate_required && " · Sertifikat berlaku wajib"}
        </li>)}</ul>
      </section>}
      {name === "employees" && meta.resources.fte_observations &&
        <PersonnelFteHistory key={row.id} personId={row.id} revision={revision} canOpenOrders={Boolean(meta.resources.orders)} />}
      <LinkedDetail name={name} row={row} resources={meta.resources} revision={revision} />
      {data.attachments?.length > 0 && <ul className="attachment-list" aria-label="Unduh lampiran sertifikat">
        {data.attachments.map(file => <li key={file.id}><Download href={"/certificates/files/" + file.id + "/download"}>
          {file.filename}
        </Download><small>{number(file.size / 1024)} KB</small></li>)}
      </ul>}
      {name === "task_letters" && meta.resources.assignments && <TaskLetterVerifiers row={row}
        writable={spec.writable} revision={revision} onSaved={() => setRevision(value => value + 1)} />}
      {["assignments", "competencies", "customer_legal_documents", "task_letters"].includes(name) && !row.archived &&
        <SupportingFiles name={name} row={row}
        writable={spec.writable && !row.archived} revision={revision} onSaved={() => setRevision(value => value + 1)} />}
      {!readOnly && <div className="button-row">
        {canEdit(name, row, spec) && <button className="button primary" type="button" onClick={() => setMode("edit")}>Edit record</button>}
        {availableActions(name, row, user.role, spec).map((name) => <button className="button secondary" key={name} type="button"
          onClick={() => { setMessage(""); setAction(name); }}>{titles[name]}</button>)}
      </div>}
      {!readOnly && action && <ActionForm key={action} name={name} row={row} action={action} onCancel={() => setAction("")} onDone={() => saved(row.id)} />}
    </div>}
  </Dialog>;
}

export function ImportPanel({ name, spec, onDone }) {
  const [file, setFile] = useState(null);
  const [columns, setColumns] = useState(null);
  const [mapping, setMapping] = useState({});
  const [policy, setPolicy] = useState(spec.import_update_only ? "upsert" : "insert");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const changeFile = (value) => { setFile(value); setColumns(null); setResult(null); setMapping({}); setError(""); };
  const send = async (mode, sheet = columns?.sheet) => {
    const body = new FormData();
    body.append("file", file); body.append("mode", mode); body.append("mapping", JSON.stringify(mapping));
    if (sheet) body.append("sheet_name", sheet);
    body.append("policy", policy);
    setBusy(true); setError("");
    try {
      const data = await api("/import/" + name, { method: "POST", body });
      if (mode === "columns") { setColumns(data); setMapping(data.suggested); setResult(null); }
      else { setResult(data); if (data.state === "imported") onDone?.(); }
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };
  return <div className="stack">
    <div className="button-row"><Download href={"/import/template/" + name}>Unduh template</Download></div>
    <Field label="Workbook Excel (.xlsx)"><input type="file" accept=".xlsx" onChange={(event) => changeFile(event.target.files[0])} /></Field>
    <div className="button-row"><button className="button secondary" type="button" disabled={!file || busy} onClick={() => send("columns")}>
      <FileUp size={16} /> Baca kolom
    </button></div>
    {error && <Banner tone="error">{error}</Banner>}
    {columns && <>
      <Field label="Sheet"><select value={columns.sheet} onChange={(e) => send("columns", e.target.value)}>{columns.sheets.map((sheet) => <option key={sheet}>{sheet}</option>)}</select></Field>
      <p className="muted">Gunakan ID ONWRD untuk field referensi. Baris pertama berisi judul kolom.</p>
      {spec.import_update_only && <p className="muted">Pakai ID tahap dan versi dari ekspor. Status diperbarui melalui aksi tahap.</p>}
      {!spec.import_update_only && spec.import_key?.length > 0 && <Field label="Kebijakan impor"><select value={policy} onChange={e => { setPolicy(e.target.value); setResult(null); }}>
        <option value="insert">Tambah record baru</option><option value="upsert">Tambah atau perbarui berdasarkan kunci</option>
      </select></Field>}
      <div className="field-grid">{(spec.import_fields || spec.fields.filter(f => f.editable)).map((f) => <Field key={f.name} label={f.label} required={f.required && f.default == null}>
        <select value={mapping[f.name] || ""} onChange={(event) => {
          const name = event.target.value;
          setMapping((old) => { const next = { ...old }; if (name) next[f.name] = name; else delete next[f.name]; return next; });
          setResult(null);
        }}><option value="">Lewati</option>{columns.headers.map((name) => <option key={name}>{name}</option>)}</select>
      </Field>)}</div>
      <div className="button-row">
        <button className="button secondary" type="button" disabled={busy} onClick={() => send("preview")}>Validasi preview</button>
        <button className="button primary" type="button" disabled={busy || result?.state !== "preview" || !result.valid} onClick={() => send("apply")}>Impor data</button>
      </div>
    </>}
    {result && <Banner tone={result.rejected ? "error" : "success"}>
      {result.state === "already_imported" ? "Workbook dengan pemetaan yang sama sudah diimpor." : result.state === "imported" ? "Impor selesai." : "Validasi selesai."}
      {" "}{number(result.valid)} valid · {number(result.inserted)} tambah · {number(result.updated)} perbarui · {number(result.rejected)} ditolak.
      {result.run_id && <p>Batch impor #{result.run_id}</p>}
      {result.reconciliation?.length > 0 && <ul>{result.reconciliation.map(row => <li key={row.field}>
        {row.label} · {number(row.rows)} baris · Sumber {money(row.input)} · Hasil {money(row.saved)} · Selisih {money(row.difference)}
      </li>)}</ul>}
      {result.errors?.length > 0 && <ul>{result.errors.map((item) => <li key={item.row}>Baris {item.row} · {item.message}</li>)}</ul>}
    </Banner>}
    {busy && <Loading label="Memproses workbook" />}
  </div>;
}

function RowTable({ name, spec, rows, labels, loadByPerson, workbookCounts, show, sort, sortBy, resources }) {
  const fields = (columns[name] || spec.fields.filter((f) => f.kind !== "json").slice(0, 7).map((f) => f.name))
    .map((key) => spec.fields.find((f) => f.name === key) || FIELDS[key])
    .filter(field => field && (field.name !== "fte_order_history" || resources.fte_observations));
  return <div className="table-scroll">
    <table className="data-table">
      <thead><tr>{fields.map((field) => <th key={field.name} scope="col">
        {["expiry_status", "employee_state", "actual_load", "fte_order_history"].includes(field.name) ? field.label : <button onClick={() => sortBy(field.name)} type="button">{field.label}
          {sort.field === field.name ? <span aria-hidden="true">{sort.direction === "asc" ? " ↑" : " ↓"}</span> : null}</button>}
      </th>)}<th scope="col"><span className="sr-only">Aksi</span></th></tr></thead>
      <tbody>{rows.map((row) => <tr key={row.id}>
        {fields.map((field, i) => <td key={field.name} className={i === 0 ? "table-lead" : ""}>
          {field.name === "fte_order_history" ? (workbookCounts?.[row.id] && <button type="button" className="text-link"
            aria-label={"Lihat riwayat FTE " + row.name} onClick={() => show(row.id)}>{number(workbookCounts[row.id].orders)}</button>) :
            field.name === "actual_load" ? <PersonLoad ratio={loadByPerson.get(row.id)} /> :
            field.name === "employee_state" ? <Tag value={row.archived ? "Tidak aktif" : "Aktif"} /> :
            name === "employees" && field.name === "unit_id" && !row.unit_id ? row.unit || "—" :
            field.name === "expiry_status" ? <Tag value={row.validity === "tanpa_masa_berlaku" ? "tanpa_masa_berlaku" : !row.expires_on ? "belum_diketahui" : row.expires_on < today() ? "kedaluwarsa" : "dalam masa berlaku"} /> :
            name === "orders" && field.name === "erp_no" ? (row.erp_no || row.draft_no || "—") :
            field.name === "amount" && name === "revenue_ledger" ? number(row.amount) :
              formatCell(field, row[field.name], labels)}
        </td>)}
        <td><div className="button-row">
          {name === "customers" && <CustomerRecordActions customer={row} resources={resources} />}
          <button className="icon-button row-more" aria-label={"Lihat detail " + (row[spec.label] || row.draft_no || row.id)} onClick={() => show(row.id)}><MoreHorizontal size={20} /></button>
        </div></td>
      </tr>)}</tbody>
    </table>
  </div>;
}

function StageTimeline({ rows, show }) {
  return <ol className="timeline">{rows.map((row) => <li key={row.step_id || row.id}>
    <span className={"stage-index " + (["selesai", "Invoicing"].includes(row.status) ? "done" : "")}>{row.sequence}</span>
    <div>{row.id ? <button className="text-link" onClick={() => show(row.id)}>{row.name}</button> : <strong>{row.name}</strong>}
      <p>{row.optional ? "Opsional · " : ""}Mulai {date(row.started_on)} · Target {date(row.target_on)} · Selesai {date(row.completed_on)}</p></div>
    <Tag value={row.status} />
  </li>)}</ol>;
}

function Kanban({ show, revision }) {
  const statuses = ["prospek", "dihubungi", "terkualifikasi", "penawaran", "negosiasi", "menang", "kalah", "ditunda"];
  return <div className="kanban">{statuses.map((status) => <KanbanColumn key={status} status={status} show={show} revision={revision} />)}</div>;
}

function KanbanColumn({ status, show, revision }) {
  const { data, error, loading } = useRequest("/records/prospects" + query({ f_status: status, limit: 20 }), revision);
  return <div className="kanban-column"><h3><Tag value={status} /><span>{data?.total ?? "—"}</span></h3>
    {loading && <Loading />}{error && <Banner tone="error">{error}</Banner>}
    {data?.items.map((row) => <button className="kanban-item" key={row.id} onClick={() => show(row.id)}>
      <strong>{row.title}</strong><span>{money(row.amount)} · {number(row.probability)}%</span>
    </button>)}
    {!loading && data?.total === 0 && <p>Belum ada peluang.</p>}
    {data?.total > 20 && <p>Lihat tabel untuk semua record.</p>}
  </div>;
}

function InlineOverview({ name, revision }) {
  const request = useRequest(name === "documents" ? "/document-checklist" : name === "prospects" ? "/analytics/pipeline" : name === "certificates" ? "/analytics/certificate-reminders" : null, revision);
  if (!request.data) return null;
  if (name === "documents") return <div className="section-note">
    Checklist wajib disetujui <strong>{request.data.approved} / {request.data.required}</strong>
  </div>;
  if (name === "certificates") return <div className="section-note">
    Kedaluwarsa <strong>{request.data.expired}</strong> · Tidak diketahui <strong>{request.data.unknown}</strong> ·
    <a className="text-link" href={link("certificates", { from: request.data.from, to: request.data.to })}>
      Jatuh tempo 30 hari: {request.data.upcoming} <ArrowRight size={14} />
    </a>
  </div>;
  if (name === "prospects") {
    const eligible = request.data.filter((r) => r.weighted !== null);
    return <div className="section-note">Nilai pipeline tertimbang <strong>{money(eligible.length ? eligible.reduce((sum, row) => sum + Number(row.weighted), 0) : null)}</strong></div>;
  }
  return null;
}

function SourceFteSummary({ filters, revision }) {
  const { data, error, loading } = useRequest("/analytics/source-fte" + query(filters), revision);
  if (error) return <div className="panel"><Banner tone="error">{error}</Banner></div>;
  if (loading && !data) return <Loading label="Memuat ringkasan FTE" />;
  if (!data?.length) return null;

  const estimates = data.reduce((count, row) => count + (row.basis === "estimasi" ? row.rows : 0), 0);
  const calculated = data.reduce((count, row) => count + row.fte_rows, 0);
  return <div className="panel stack">
    <p className="muted">{number(calculated)} nilai FTE terhitung · {number(estimates)} baris estimasi</p>
    <details>
      <summary>Ringkasan FTE per bulan</summary>
      <p className="muted">FTE dihitung dari hari-orang dibagi hari efektif bulan sesuai parameter workbook.</p>
      <div className="table-scroll"><table className="data-table">
        <thead><tr>{["Bulan", "Dasar waktu", "Baris", "Hari-orang", "Jam sumber", "FTE"].map((label) =>
          <th key={label} scope="col">{label}</th>)}</tr></thead>
        <tbody>{data.map((row) => <tr key={row.month + "-" + row.basis}>
          <td>{row.month ? month(row.month.slice(0, 7)) : "Tanpa bulan"}</td><td>{row.basis}</td>
          <td>{number(row.rows)}</td><td>{number(row.person_days)}</td><td>{number(row.hours)}</td>
          <td>{number(row.fte)}</td>
        </tr>)}</tbody>
      </table></div>
    </details>
  </div>;
}

export function ResourcePanel({ name, route, meta, user, onChange, readOnly = false }) {
  const resource = meta.resources[name];
  const spec = readOnly ? { ...resource, writable: false, creatable: false, importable: false, archivable: false } : resource;
  const routeFilters = useMemo(() => Object.fromEntries(Object.entries(route.filters).filter(([key]) => key.startsWith("f_") || ["from", "to", "portfolio", "pic_id", "order_status"].includes(key))), [route.filters]);
  const [filter, setFilter] = useState(routeFilters);
  const [advanced, setAdvanced] = useState(Object.keys(routeFilters).length > 0);
  const [filterField, setFilterField] = useState("");
  const [term, setTerm] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [sort, setSort] = useState({ field: "", direction: "desc" });
  const [opened, setOpened] = useState(Number(route.filters.id) || null);
  const [newRecord, setNewRecord] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [board, setBoard] = useState(false);
  const [revision, setRevision] = useState(0);
  const limit = 25;
  useEffect(() => {
    setFilter(routeFilters); setOpened(Number(route.filters.id) || null); setOffset(0);
    if (Object.keys(routeFilters).length) setAdvanced(true);
  }, [route.filters, routeFilters]);
  useEffect(() => {
    const timer = setTimeout(() => { setSearch(term); setOffset(0); }, 220);
    return () => clearTimeout(timer);
  }, [term]);
  const timeline = name === "project_stages" && filter.f_order_id && !sort.field;
  const trackingPath = timeline ? "/orders/" + filter.f_order_id + "/tracking" : null;
  const tracking = useRequest(trackingPath, revision);
  const [trackingError, setTrackingError] = useState("");
  const [trackingBusy, setTrackingBusy] = useState(false);
  const activate = async () => {
    setTrackingBusy(true);
    setTrackingError("");
    try {
      await api(trackingPath, { method: "POST" });
      setRevision((value) => value + 1);
    } catch (error) {
      setTrackingError(error.message);
    } finally {
      setTrackingBusy(false);
    }
  };
  const recap = name === "source_references" && {
    applications: "submissions", documents: "documents", certificates: "certificates",
    issues: "billing", invoices: "billing", assignments: "team",
  }[route.page];
  const evidence = name === "revenue_ledger" && { invoices: "invoice", pad: "pad" }[route.page];
  const common = { ...filter, q: search, sort: timeline ? "sequence" : sort.field, direction: timeline ? "asc" : sort.direction,
    biu_evidence: evidence || "", biu_only: name === "revenue_ledger" && route.page === "revenue" ? "true" : "",
    ...(recap ? { f_dataset: "biu-tkdn-" + recap } : {}), fte_order_id: name === "fte_observations" ? route.filters.fte_order_id : "",
    biu_staff: name === "employees" && route.page === "personnel" ? "true" : "",
    staff_fte: name === "fte_observations" && route.page === "workload" ? "true" : "",
  };
  const { data, error, loading } = useRequest(board ? null : "/records/" + name + query({ ...common, limit, offset }), revision);
  const rows = data?.items || [];
  const directory = useRequest(name === "employees" && meta.resources.activities ? "/personnel/actual-workload?biu_staff=true" : null, revision);
  const loadByPerson = new Map((directory.data?.people || []).map(row => [row.id, row.actual_fte]));
  const workbookParams = name === "employees" && meta.resources.fte_observations && rows.length
    ? new URLSearchParams(rows.map(row => ["employee_id", row.id])).toString() : null;
  const workbookCounts = useRequest(workbookParams ? "/analytics/personnel-fte/order-counts?" + workbookParams : null, revision).data;
  const canAdd = spec.creatable && !(name === "pad" && ["order-finance", "pad"].includes(route.page));
  const exportBlocked = data?.total > (meta.export_limit ?? 20000);
  const update = (id) => {
    setRevision((v) => v + 1); setNewRecord(false);
    if (id) setOpened(id);
    onChange?.();
  };
  const changeFilter = (key, value) => { setFilter((old) => ({ ...old, [key]: value })); setOffset(0); };
  const keyFields = spec.fields.filter((f) => f.kind === "select" || f.ref || f.kind === "boolean" ||
    ["account_code", "currency", "unit", "kind", "year", "order_no", "position", "staff_portfolio", "service_area"].includes(f.name));
  const extra = keyFields.find((f) => f.name === filterField);
  const used = Object.entries(filter).filter(([, v]) => v);
  return <section className="card table-card">
    <div className="table-title"><div><h2>{spec.title}</h2><span>{data?.total === undefined ? "Daftar record" : number(data.total) + " record"}</span></div>
      <div className="button-row">
        {name === "prospects" && <button className="button secondary" onClick={() => setBoard(!board)}>{board ? <List size={16} /> : <LayoutGrid size={16} />}
          {board ? "Tabel" : "Kanban"}</button>}
        <Download href={"/export/records/" + name + query(common)} disabled={exportBlocked} />
        {spec.importable && (canAdd || name !== "pad") && <button className="button secondary" onClick={() => setImportOpen(true)}><Upload size={16} /> Upload Excel</button>}
        {canAdd && <button className="button primary" onClick={() => { setOpened(null); setNewRecord(true); }}><Plus size={17} /> {name === "orders" ? "Buat order" : "Tambah"}</button>}
      </div>
    </div>
    {!board && <div className="export-limit"><small>Batas ekspor {number(meta.export_limit ?? 20000)} record.</small>
      {data?.total > (meta.export_limit ?? 20000) && <strong> Persempit filter untuk mengunduh file.</strong>}</div>}
    <InlineOverview name={name} revision={revision} />
    {name === "fte_observations" && route.page === "workload" && <SourceFteSummary filters={common} revision={revision} />}
    {!board && <div className="table-tools">
      <label className="search"><Search size={17} /><input aria-label="Cari record" placeholder="Cari record..." value={term} onChange={(e) => setTerm(e.target.value)} /></label>
      {keyFields.some((f) => f.name === "status") && <select aria-label="Status" value={filter.f_status || ""} onChange={(e) => changeFilter("f_status", e.target.value)}>
        <option value="">Semua status</option>{keyFields.find((f) => f.name === "status").choices.map((value) => <option key={value}>{value}</option>)}
      </select>}
      <button className="button secondary" aria-expanded={advanced} onClick={() => setAdvanced(!advanced)}><Filter size={16} /> Filter{used.length ? " (" + used.length + ")" : ""}</button>
    </div>}
    {!board && advanced && <div className="advanced-filters">
      {spec.period && <>
        <Field label="Dari tanggal"><input type="date" value={filter.from || ""} onChange={(e) => changeFilter("from", e.target.value)} /></Field>
        <Field label="Sampai tanggal"><input type="date" value={filter.to || ""} onChange={(e) => changeFilter("to", e.target.value)} /></Field>
      </>}
      <Field label="Filter tambahan"><select value={filterField} onChange={(e) => setFilterField(e.target.value)}>
        <option value="">Pilih kolom</option>{keyFields.map((f) => <option key={f.name} value={f.name}>{f.label}</option>)}
      </select></Field>
      {extra && <Field label={extra.label}>
        {extra.kind === "boolean" ? <select value={filter["f_" + extra.name] || ""} onChange={(e) => changeFilter("f_" + extra.name, e.target.value)}>
          <option value="">Semua</option><option value="true">Ya</option><option value="false">Tidak</option>
        </select> :
          <DefaultInput name={name} field={{ ...extra, required: false }} value={filter["f_" + extra.name]} onChange={(value) => changeFilter("f_" + extra.name, value)} />}
      </Field>}
      <Field label="Arsip"><select value={filter.archived || ""} onChange={(e) => changeFilter("archived", e.target.value)}>
        <option value="">Aktif</option><option value="arsip">Arsip</option><option value="semua">Semua</option>
      </select></Field>
    </div>}
    {!board && used.length > 0 && <div className="filter-chips">{used.map(([field, value]) =>
      <button key={field} aria-label={"Hapus filter " + (field === "from" ? "Mulai" : field === "to" ? "Sampai" : field)} onClick={() => changeFilter(field, "")}>
        {spec.fields.find((f) => "f_" + f.name === field)?.label || (field === "from" ? "Mulai" : field === "to" ? "Sampai" : field === "portfolio" ? "Portofolio" : field === "pic_id" ? "PIC" : field === "order_status" ? "Status order" : "Arsip")}: {value}
        <X size={13} />
      </button>)}</div>}
    {timeline ? <div className="panel stack">
      {tracking.data && <div className="button-row">
        <span>Posisi pekerjaan <Tag value={tracking.data.operational_position} /></span>
        {tracking.data.invoiced && <Tag value="Invoicing tercatat" />}
        {tracking.data.can_activate && <button className="button secondary" disabled={trackingBusy} onClick={activate}>Siapkan tahapan</button>}
      </div>}
      {(tracking.error || trackingError) && <Banner tone="error">{tracking.error || trackingError}</Banner>}
      {tracking.loading ? <Loading /> : tracking.data?.rows.length ? <StageTimeline rows={tracking.data.rows} show={setOpened} />
        : <Empty title="Belum ada workflow tertaut">Posisi order tetap mengikuti bukti yang tersedia pada order.</Empty>}
    </div> : board ? <Kanban show={setOpened} revision={revision} /> : error ? <div className="panel"><Banner tone="error">{error}</Banner></div> :
      loading && !rows.length ? <Loading /> : !rows.length ? <Empty title={search || used.length ? "Record tidak ditemukan" : "Belum ada record"}>
        {search || used.length ? "Ubah pencarian atau filter." : spec.creatable ? "Tambahkan record melalui formulir atau impor yang tersedia." : "Data muncul setelah sumber terkait tersedia."}
      </Empty> : <>
        <RowTable name={name} spec={spec} rows={rows} labels={data.labels} loadByPerson={loadByPerson} workbookCounts={workbookCounts} resources={meta.resources}
          show={setOpened} sort={sort} sortBy={(field) => { setOffset(0); setSort((old) => ({ field, direction: old.field === field && old.direction === "asc" ? "desc" : "asc" })); }} />
        <footer className="table-footer"><span>{number(offset + 1)}–{number(offset + rows.length)} dari {number(data.total)}</span>
          <div className="button-row"><button className="icon-button" aria-label="Halaman sebelumnya" disabled={offset === 0}
            onClick={() => setOffset(Math.max(0, offset - limit))}><ChevronLeft size={17} /></button>
            <button className="icon-button" aria-label="Halaman berikutnya" disabled={offset + limit >= data.total}
              onClick={() => setOffset(offset + limit)}><ChevronRight size={17} /></button></div>
        </footer>
      </>}
    {(opened || newRecord) && <RecordPanel key={opened || "new"} name={name} spec={spec} id={opened} seed={Object.fromEntries(
      Object.entries(filter).filter(([key, value]) => key.startsWith("f_") && value).map(([key, value]) => [key.slice(2), value]))}
      meta={meta} user={user} readOnly={readOnly} autoEdit={route.filters.edit === "1" && Number(route.filters.id) === opened}
      onClose={() => { setOpened(null); setNewRecord(false); }} onSaved={update} />}
    {importOpen && <Dialog title={"Impor " + spec.title} onClose={() => setImportOpen(false)}>
      <ImportPanel name={name} spec={spec} onDone={() => update(null)} />
    </Dialog>}
  </section>;
}

export function ModuleTabs({ route, meta, user, item, onChange, options, panels, readOnly = false }) {
  const categories = (options ?? tabsFor[route.page] ?? [[item[3], item[1]]]).filter(([name]) => meta.resources[name] || panels?.[name]);
  const active = categories.some(([name]) => name === route.filters.tab) ? route.filters.tab : categories[0]?.[0];
  if (!active) return null;
  return <div className="stack">
    {categories.length > 1 && <div className="tabs" aria-label="Submenu">{categories.map(([name, label]) => <a key={name} href={link(route.page, { ...Object.fromEntries(Object.entries(route.filters).filter(([key]) => !key.startsWith("f_") ||
        meta.resources[name]?.fields.some(field => "f_" + field.name === key) || (name === "results_register" && key === "f_order_id"))), tab: name, id: undefined })}
      aria-current={active === name ? "page" : undefined} className={active === name ? "is-current" : ""}>{label}</a>)}</div>}
    {panels?.[active] ?? <ResourcePanel key={active} name={active} route={route} meta={meta} user={user} onChange={onChange} readOnly={readOnly} />}
  </div>;
}


function ProjectPositions({ route }) {
  const [portfolio, setPortfolio] = useState(route.filters.portfolio || "");
  const [registration, setRegistration] = useState(route.filters.registration || "");
  const [unit, setUnit] = useState(route.filters.unit || "semua");
  const [invoiced, setInvoiced] = useState(false);
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const units = useRequest("/units").data || [];
  const portfolios = useRequest("/records/portfolios?sort=code&direction=asc&limit=100").data?.items || [];
  const { from, to, customer_id, pic_id, status } = route.filters;
  const { data, error, loading } = useRequest("/project-progress" + query({
    portfolio, unit, registration, invoiced, q: search, offset, from, to, customer_id, pic_id, status,
  }));
  const canBill = Boolean(data?.items.some(row => row.billing));
  const change = setter => event => { setter(event.target.value); setOffset(0); };
  return <section className="card table-card">
    <div className="table-title"><div><h2>Posisi order BIU</h2><span>{data ? number(data.total) + " order" : "Project Tracking"}</span></div></div>
    <div className="table-controls">
      <label className="search"><Search size={17} /><input aria-label="Cari order proyek" placeholder="Nomor order atau pelanggan"
        value={search} onChange={change(setSearch)} /></label>
      <select aria-label="Portofolio proyek" value={portfolio} onChange={change(setPortfolio)}>
        <option value="">Semua portofolio BIU</option>
        {portfolios.map(({code, name}) => <option key={code} value={code}>{name}</option>)}
      </select>
      <select aria-label="Unit proyek" value={unit} onChange={change(setUnit)}>
        <option value="semua">Semua unit</option>{units.map(name => <option key={name}>{name}</option>)}
      </select>
      <select aria-label="Kategori pekerjaan" value={registration} onChange={change(setRegistration)}>
        <option value="">Semua kategori</option>
        {Object.entries(registrationLabels).map(([key, title]) => <option value={key} key={key}>{title}</option>)}
      </select>
      <label className="control"><input type="checkbox" checked={invoiced}
        onChange={event => { setInvoiced(event.target.checked); setOffset(0); }} /> Hanya Invoicing</label>
    </div>
    {error ? <Banner tone="error">{error}</Banner> : loading && !data ? <Loading /> :
      data?.items.length ? <div className="table-scroll"><table className="data-table">
        <thead><tr>{["Order", "Pelanggan", "Pekerjaan", "Portofolio", "Tanggal referensi", "Posisi pekerjaan",
          ...(canBill ? ["Kesiapan tagih & piutang"] : []), "Tahapan"].map(name => <th key={name} scope="col">{name}</th>)}</tr></thead>
        <tbody>{data.items.map(row => <tr key={row.id}>
          <td><a className="text-link" href={link("orders", { id: row.id })}>{row.order_number}</a></td>
          <td>{row.customer}</td><td>{row.title}</td><td>{row.portfolio}</td><td>{date(row.reference_date)}</td>
          <td><Tag value={row.operational_position} /><small className="subline">{registrationLabels[row.registration_state]}</small>
            {row.invoiced && <small className="subline">Invoicing tercatat</small>}</td>
          {canBill && <td>{row.billing && <>
            <Tag value={row.billing.ready_to_bill ? "Siap tagih" : "Menunggu tahap draf"} />
            <small className="subline">Piutang {money(row.billing.receivable)}{row.billing.aging_bucket && " · " + row.billing.aging_bucket}</small>
            <a className="text-link" href={link("orders", { id: row.id })}>Rincian keuangan</a>
          </>}</td>}
          <td><a className="text-link" href={link("tracking", { tab: "project_stages", f_order_id: row.id })}>Lihat tahapan</a></td>
        </tr>)}</tbody>
      </table></div> : <Empty title="Order tidak ditemukan" />}
    {data?.total > 25 && <div className="table-foot">
      <span>{number(offset + 1)}–{number(Math.min(offset + 25, data.total))} dari {number(data.total)}</span>
      <div className="button-row">
        <button className="button secondary" disabled={!offset} onClick={() => setOffset(offset - 25)}>Sebelumnya</button>
        <button className="button secondary" disabled={offset + 25 >= data.total} onClick={() => setOffset(offset + 25)}>Berikutnya</button>
      </div>
    </div>}
  </section>;
}

export function ModulePage(props) {
  const { item, route, meta } = props;
  const resources = meta.resources;
  const [dataset, setDataset] = useState(route.filters.dataset || "");
  const readOnly = ["customers", "prospects"].includes(route.page);
  const commercialInput = route.page === "order-commercial";
  const panels = {};
  if (route.page === "assignments" && resources.assignments) {
    panels.personnel_workload = <PersonnelWorkload key={route.filters.person || "all"} initialPerson={route.filters.person} />;
    panels.personnel_schedule = <PersonnelSchedule key={route.filters.person || "all"} initialPerson={route.filters.person} />;
  }
  if (route.page === "tracking" && !route.filters.f_order_id) panels.project_positions = <ProjectPositions key={query(route.filters)} route={route} />;
  if (route.page === "certificates" && resources.certificates) {
    panels.results_register = <ResultsRegister key={route.filters.f_order_id || "all"} orderId={route.filters.f_order_id} />;
  }
  if ((["certificates", "prospects"].includes(route.page) || (commercialInput && resources.prospects?.writable)) && resources.certificates) {
    panels.certificate_calendar = <RenewalCalendar canWrite={!readOnly && resources.prospects?.writable} initialCustomer={route.filters.customer} />;
  }
  if (route.page === "order-finance" && resources.invoices) panels.order_billing = <OrderFinanceOverview route={route} resources={resources} />;
  if (route.page === "customers") {
    if (resources.customers) panels.customer_360 = <CustomerProfile key={route.filters.id || "all"} initialId={route.filters.id} resources={resources} />;
    if (resources.customer_sites) panels.market_map = <MarketMap />;
    if (resources.revenue_actuals && resources.revenue_ledger) panels.customer_analytics = <CustomerAnalytics />;
    if (resources.customer_service_reviews) panels.service_matrix = <ServiceMatrix initialCustomer={route.filters.customer} />;
    if (resources.customer_identity_reviews) panels.identity_review = <IdentityReview />;
  }
  if (route.page === "audit" && resources.import_runs) panels.data_quality = <DataQuality />;
  const importable = route.page === "imports" ? Object.entries(resources)
    .filter(([name, spec]) => spec.importable && !["availability", "workload_plans", "workload_estimates", "workload_allocations"].includes(name))
    .sort(([, a], [, b]) => a.title.localeCompare(b.title, "id")) : [];
  const importSpec = importable.find(([name]) => name === dataset)?.[1];

  return <div className="page-stack">
    <Heading title={item[1]} subtitle={item[4]}>
      {route.page === "assignments" && resources.activities &&
        <a className="button secondary" href={link("workload")}>FTE aktual <ArrowRight size={16} /></a>}
      {["products", "documents", "applications"].includes(route.page) && route.filters.f_order_id &&
        <a className="button secondary" href={link("orders", { id: route.filters.f_order_id })}>Lihat order <ArrowRight size={16} /></a>}
      {route.page === "imports" && resources.import_runs &&
        <a className="button secondary" href={link("audit", { tab: "import_runs" })}>Riwayat impor <ArrowRight size={16} /></a>}
    </Heading>
    {route.page === "prospects" && resources.prospects && route.filters.tab !== "certificate_calendar" && <PipelineSummary />}
    {route.page === "imports" && <section className="card panel stack">
      {meta.demo && <Banner>Demo lokal. Gunakan workbook berisi data uji.</Banner>}
      <Field label="Jenis data"><select value={dataset} onChange={event => setDataset(event.target.value)}>
        <option value="">Pilih jenis data</option>
        {importable.map(([name, spec]) => <option value={name} key={name}>{spec.title}</option>)}
      </select></Field>
      {importSpec && <ImportPanel key={dataset} name={dataset} spec={importSpec} />}
    </section>}
    <ModuleTabs {...props} panels={panels} readOnly={readOnly}
      options={commercialInput ? tabsFor[route.page].filter(([key]) => resources[key]?.writable || panels[key]) : undefined} />
  </div>;
}
