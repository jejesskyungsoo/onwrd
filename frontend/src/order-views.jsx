import { useState } from "react";
import { ArrowRight, ChevronLeft, ChevronRight, Search } from "lucide-react";
import { api, date, link, money, number, query, useRequest } from "./api";
import { Banner, Empty, Field, Loading, Tag } from "./ui";

const pageSize = 25;

function Pager({ data, offset, setOffset }) {
  if (!data?.total) return null;
  return <footer className="table-footer">
    <span>{number(offset + 1)}–{number(offset + data.items.length)} dari {number(data.total)}</span>
    <div className="button-row">
      <button type="button" className="icon-button" aria-label="Halaman sebelumnya" disabled={!offset}
        onClick={() => setOffset(Math.max(0, offset - pageSize))}><ChevronLeft size={17} /></button>
      <button type="button" className="icon-button" aria-label="Halaman berikutnya" disabled={offset + pageSize >= data.total}
        onClick={() => setOffset(offset + pageSize)}><ChevronRight size={17} /></button>
    </div>
  </footer>;
}

export function ResultsRegister({ orderId }) {
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [offset, setOffset] = useState(0);
  const { data, error, loading } = useRequest("/intelligence/results-register" + query({
    q, kind, order_id: orderId, offset, limit: pageSize,
  }));
  return <section className="card table-card">
    <div className="table-title"><div><h2>Register hasil pekerjaan</h2>
      <span>Dokumen dengan masa berlaku terdekat ditampilkan lebih dulu.</span></div></div>
    <form className="table-tools" onSubmit={event => { event.preventDefault(); setQ(search); setOffset(0); }}>
      <label className="search"><Search size={17} /><input type="search" aria-label="Cari hasil pekerjaan"
        placeholder="Nomor dokumen, order, atau pelanggan" value={search} onChange={event => setSearch(event.target.value)} /></label>
      <select aria-label="Jenis hasil" value={kind} onChange={event => { setKind(event.target.value); setOffset(0); }}>
        <option value="">Semua hasil</option><option value="sertifikat">Sertifikat</option><option value="laporan">Laporan</option>
      </select>
      <button className="button secondary">Cari</button>
    </form>
    {error ? <Banner tone="error">{error}</Banner> : loading && !data ? <Loading /> : !data?.items.length ?
      <Empty title="Belum ada hasil pekerjaan pada pencarian ini" /> :
      <div className="table-scroll"><table className="data-table">
        <thead><tr>{["Order", "Pelanggan dan alamat", "Tanggal order", "Dokumen hasil", "Terbit", "Masa berlaku"].map(title =>
          <th scope="col" key={title}>{title}</th>)}</tr></thead>
        <tbody>{data.items.map(row => <tr key={row.id}>
          <td><a className="text-link" href={link("orders", { id: row.order_id })}>{row.order_no}</a></td>
          <td><strong>{row.customer}</strong>
            {row.company_address && <small className="subline">{row.company_address}</small>}
            {row.project_address && <small className="subline">Proyek · {row.project_address}</small>}</td>
          <td>{date(row.order_date)}</td>
          <td><a className="text-link" href={link("certificates", { tab: "certificates", id: row.id })}>{row.number}</a>
            <small className="subline">{row.result_type === "sertifikat" ? "Sertifikat" : "Laporan"}</small></td>
          <td>{date(row.issued_on)}</td>
          <td><Tag value={row.status} />
            {row.expires_on && <small className="subline">{date(row.expires_on)}
              {row.days_to_expiry >= 0 && row.days_to_expiry != null ? " · " + number(row.days_to_expiry) + " hari tersisa" : ""}</small>}</td>
        </tr>)}</tbody>
      </table></div>}
    <Pager data={data} offset={offset} setOffset={setOffset} />
  </section>;
}

export function OrderFinanceOverview({ route, resources }) {
  const [draft, setDraft] = useState(() => Object.fromEntries(
    ["from", "to", "portfolio", "unit"].map(key => [key, route.filters[key] || (key === "unit" ? "semua" : "")]),
  ));
  const [filters, setFilters] = useState(draft);
  const [offset, setOffset] = useState(0);
  const portfolios = useRequest("/records/portfolios?sort=code&direction=asc&limit=100").data?.items || [];
  const units = useRequest(resources.orders ? "/units" : null).data || [];
  const { data, error, loading } = useRequest("/project-progress" + query({
    ...filters, billing_only: "true", offset, limit: pageSize,
  }));
  const field = key => ({
    value: draft[key] || "",
    onChange: event => setDraft({ ...draft, [key]: event.target.value }),
  });
  return <div className="page-stack">
    <form className="card panel stack" onSubmit={event => { event.preventDefault(); setFilters(draft); setOffset(0); }}>
      <div className="field-grid">
        <Field label="Nomor order atau pelanggan"><input type="search" {...field("q")} /></Field>
        <Field label="Portofolio"><select {...field("portfolio")}>
          <option value="">Semua portofolio</option>{portfolios.map(row => <option key={row.id} value={row.code}>{row.name}</option>)}
        </select></Field>
        <Field label="Unit"><select {...field("unit")}>
          <option value="semua">Semua unit</option>{units.map(name => <option key={name}>{name}</option>)}
        </select></Field>
        <Field label="Dari tanggal order"><input type="date" {...field("from")} /></Field>
        <Field label="Sampai tanggal order"><input type="date" {...field("to")} /></Field>
      </div>
      <div><button className="button primary"><Search size={16} /> Terapkan filter</button></div>
    </form>
    <section className="card table-card">
      <div className="table-title"><div><h2>Kesiapan tagih dan realisasi</h2>
        <span>Posisi pekerjaan mengikuti tahap pada Progres Pekerjaan.</span></div>
        {resources.pad && <a className="button secondary" href={link("pad-forecast", filters)}>Prognosa PAD <ArrowRight size={16} /></a>}
      </div>
      {error ? <Banner tone="error">{error}</Banner> : loading && !data ? <Loading /> : !data?.items.length ?
        <Empty title="Belum ada order ERP pada cakupan ini" /> :
        <div className="table-scroll"><table className="data-table">
          <thead><tr>{["Order dan pelanggan", "Tahap dan kesiapan", "PAD", "Pembayaran diterima", "Piutang / klaim", "Bukti"].map(title =>
            <th key={title} scope="col">{title}</th>)}</tr></thead>
          <tbody>{data.items.map(row => {
            const b = row.billing;
            if (!b) return null;
            return <tr key={row.id}>
              <td><a className="text-link" href={link("orders", { id: row.id })}>{row.order_number}</a>
                <small className="subline">{row.customer} · {row.portfolio}</small></td>
              <td>{row.operational_position}<small className="subline">
                <Tag value={b.ready_to_bill ? "Siap tagih" : "Menunggu draf"} /></small>
                {b.proforma_on && <small className="subline">Proforma {date(b.proforma_on)} · {number(b.proforma_age_days)} hari</small>}</td>
              <td><strong>{money(b.pad_actual)}</strong><small className="subline">Prognosa {money(b.pad_forecast)}</small>
                {b.pads.some(pad => pad.review_required) && <Tag value="PAD perlu ditinjau" />}</td>
              <td><strong>{money(b.payments_received)}</strong>
                {Number(b.dp_received) > 0 && <small className="subline">DP {money(b.dp_received)}</small>}</td>
              <td><strong>{money(b.receivable ?? b.tkdn_claim)}</strong>
                {b.claim_on && <small className="subline">Klaim TKDN {date(b.claim_on)}</small>}
                {b.invoice_age_days != null && <small className="subline">{number(b.invoice_age_days)} hari · {b.aging_bucket}</small>}</td>
              <td><a className="text-link" href={link("orders", { id: row.id })}>Rincian <ArrowRight size={14} /></a></td>
            </tr>;
          })}</tbody>
        </table></div>}
      <Pager data={data} offset={offset} setOffset={setOffset} />
    </section>
  </div>;
}

export function SupportingFiles({ name, row, writable, onSaved, revision }) {
  const label = { assignments: "Surat Tugas", competencies: "Bukti kompetensi",
    customer_legal_documents: "legalitas", task_letters: "Surat Tugas TKDN" }[name];
  const versioned = ["customer_legal_documents", "task_letters"].includes(name);
  const endpoint = "/supporting-files/" + name + "/" + row.id;
  const { data, error, loading } = useRequest(endpoint, revision);
  const [file, setFile] = useState(null);
  const [message, setMessage] = useState("");
  const [saving, setSaving] = useState(false);
  const [uploadError, setUploadError] = useState("");
  async function upload(event) {
    event.preventDefault();
    if (!file) return;
    setSaving(true);
    setUploadError("");
    setMessage("");
    const form = event.currentTarget;
    const body = new FormData();
    body.append("file", file);
    try {
      await api(endpoint + query({ version: row.version }), { method: "POST", body });
      form.reset();
      setFile(null);
      setMessage("Lampiran tersimpan.");
      onSaved();
    } catch (failure) {
      setUploadError(failure.message);
    } finally {
      setSaving(false);
    }
  }
  return <section className="related stack">
    <h3>Lampiran {label}</h3>
    {(error || uploadError) && <Banner tone="error">{error || uploadError}</Banner>}
    {message && <Banner tone="success">{message}</Banner>}
    {loading && !data ? <Loading /> : data?.length ? <ul className="attachment-list">
      {data.map(item => <li key={item.id}><a className="text-link" href={"/api" + endpoint + "/" + item.id + "/download"} download>
        {item.filename}</a><small>{item.revision && "Versi " + item.revision + " · "}
          {date(item.created_at)} · {number(item.size / 1024)} KB{item.uploaded_by && " · " + item.uploaded_by}</small></li>)}
    </ul> : !error && <p className="muted">Belum ada lampiran.</p>}
    {writable && <form className="button-row evidence-upload" onSubmit={upload}>
      <Field label={versioned ? "File PDF, JPG, atau PNG (maks. 2 MiB)" : "File " + label}>
        <input type="file" required accept={versioned ? ".pdf,.jpg,.jpeg,.png" : undefined}
          onChange={event => setFile(event.target.files[0] || null)} />
      </Field>
      <button className="button secondary" disabled={!file || saving}>{saving ? "Mengunggah…" : "Unggah " + label}</button>
    </form>}
  </section>;
}
