import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Plus, X } from "lucide-react";
import { api, date, link, number, query, useRequest } from "./api";
import { Banner, Empty, Field, Loading, Reference } from "./ui";

const roles = ["PIC", "Assessor"];

export function teamPayload(team) {
  return team.map(({ employee_id, role, contribution, reason }) => ({
    employee_id: Number(employee_id), role, contribution: contribution || null, reason: reason?.trim() || null,
  }));
}

export function catalogFilters(field, values) {
  if (field === "site_id") return { customer_id: values.customer_id };
  if (field === "service_id") return { portfolio_id: values.portfolio_id, subportfolio_id: values.subportfolio_id };
  if (field === "subportfolio_id") return { portfolio_id: values.portfolio_id };
  if (field === "work_type_id" || field === "catalog_product_id") {
    return { catalog_kind: field === "work_type_id" ? "jenis pekerjaan" : "produk",
      catalog_service: values.service_id, catalog_order: values.order_id };
  }
}

function LoadBadge({ status }) {
  return <span className={"personnel-load " + status.toLowerCase()}>{status}</span>;
}

function useRecommendations(values, orderId, team) {
  const payload = values.service_id ? JSON.stringify({
    service_id: Number(values.service_id), order_id: orderId || null,
    work_type_id: Number(values.work_type_id) || null, catalog_product_id: Number(values.catalog_product_id) || null,
    complexity: values.complexity || null, received_on: values.received_on || null, target_on: values.target_on || null,
    team: teamPayload(team.filter(item => item.employee_id)).map(({ employee_id, role, contribution }) => ({
      employee_id, role, contribution,
    })),
  }) : "";
  const [result, setResult] = useState({ payload: "", data: null, error: "" });
  useEffect(() => {
    if (!payload) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      api("/personnel/recommendations", { method: "POST", body: JSON.parse(payload), signal: controller.signal })
        .then(data => { if (!controller.signal.aborted) setResult({ payload, data, error: "" }); })
        .catch(error => { if (!controller.signal.aborted) setResult({ payload, data: null, error: error.message }); });
    }, 180);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [payload]);
  return result.payload === payload ? result : { data: null, error: "", loading: Boolean(payload) };
}

function CandidateTable({ candidates, role, onSelect }) {
  const [search, setSearch] = useState("");
  const [limit, setLimit] = useState(8);
  const filtered = candidates.filter(row => row.name.toLocaleLowerCase("id").includes(search.toLocaleLowerCase("id").trim()));
  return <div className="stack">
    <Field label="Cari kandidat"><input value={search} onChange={event => { setSearch(event.target.value); setLimit(8); }} /></Field>
    {!filtered.length ? <Empty title="Kandidat belum tersedia" /> :
      <div className="table-scroll"><table className="data-table personnel-candidates">
        <thead><tr>{["Personel", "Workload aktif", "Status", "Pengalaman relevan", "Produk / layanan", "Kompetensi", "Skor", "Pilihan"].map(label =>
          <th key={label} scope="col">{label}</th>)}</tr></thead>
        <tbody>{filtered.slice(0, limit).map(person => <tr key={person.id}>
          <td><strong>{person.name}</strong><small className="subline">{person.priority}</small>
            <details className="personnel-explanation">
              <summary>Rincian skor</summary>
              <ul>{person.reasons.concat(person.warnings).map(reason => <li key={reason}>{reason}</li>)}</ul>
              <small>Ketersediaan {number(person.load.availability)} · Pengalaman {number(person.experience_score)} · Kompetensi {number(person.competence.score)}</small>
              {person.base_score !== null && Number(person.base_score) > Number(person.score) &&
                <small className="subline">Skor dasar {number(person.base_score)} · Skor alternatif dibatasi.</small>}
            </details>
          </td>
          <td>{number(person.active_orders)} order · {number(person.active_weight)} poin
            <small className="subline">FTE aktual bulan ini {number(person.actual_fte)} · {number(person.worked_orders)} pekerjaan</small>
          </td>
          <td><LoadBadge status={person.load.status} /></td>
          <td>{number(person.experience)} order selesai</td><td>{person.product_fit}</td>
          <td>{person.competence.status}{person.competence.matched.length > 0 &&
            <small className="subline">{person.competence.matched.join(", ")}</small>}</td>
          <td><strong>{person.score === null ? "Belum tersedia" : number(person.score)}</strong></td>
          <td><button type="button" className="button secondary" aria-label={"Pilih " + person.name + " sebagai " + role}
            onClick={() => onSelect(person)}>Pilih</button></td>
        </tr>)}</tbody>
      </table></div>}
    {filtered.length > limit && <div><button type="button" className="button secondary" onClick={() => setLimit(limit + 8)}>Tampilkan kandidat lain</button></div>}
  </div>;
}

export function OrderTeamEditor({ values, orderId, team, onChange }) {
  const [role, setRole] = useState("PIC");
  const [error, setError] = useState("");
  const result = useRecommendations(values, orderId, team);
  const report = result.data;
  const warnings = report?.roles;

  function setMember(index, changes, memberRole = team[index]?.role) {
    const next = { localKey: crypto.randomUUID(), role: memberRole, ...team[index], ...changes };
    if (next.employee_id && team.some((row, i) => i !== index && Number(row.employee_id) === Number(next.employee_id)
      && (row.role === next.role || report?.allow_dual_role === false))) {
      setError("Personel sudah dipilih untuk peran ini atau peran ganda belum diizinkan.");
      return;
    }
    setError("");
    onChange(index < team.length ? team.map((row, i) => i === index ? next : row) : [...team, next]);
  }

  function choose(person) {
    const slot = team.findIndex(row => row.role === role && !row.employee_id);
    setMember(slot === -1 ? team.length : slot, { employee_id: String(person.id), name: person.name }, role);
  }

  return <section className="panel stack order-team" aria-label="Tim order">
    <h3>Tim order</h3>
    <div className="button-row">{roles.map(name => <button type="button" className="button secondary" key={name}
      onClick={() => setMember(team.length, { employee_id: "", contribution: "", reason: "" }, name)}><Plus size={16} />Tambah {name}</button>)}</div>
    {error && <Banner tone="error">{error}</Banner>}
    {team.map((member, index) => {
      const candidate = warnings?.[member.role]?.find(row => row.id === Number(member.employee_id));
      return <div className="action-panel stack" key={member.localKey ?? index}>
        <div className="personnel-row-heading"><strong>{member.role}{member.role === "PIC" &&
          index === team.findIndex(row => row.role === "PIC" && row.employee_id) ? " utama" : ""}</strong>
          <button type="button" className="icon-button" aria-label={"Hapus " + member.role}
            onClick={() => { setError(""); onChange(team.filter((_, i) => i !== index)); }}><X size={16} /></button></div>
        <div className="field-grid">
          <Field label={"Personel " + member.role} required>
            <Reference resource="assignments" field="employee_id" value={member.employee_id} initialLabel={member.name || undefined}
              ariaLabel={"Personel " + member.role}
              onChange={id => setMember(index, { employee_id: id, name: undefined })} />
          </Field>
          {report?.allocation === "kontribusi" &&
            <Field label="Kontribusi relatif"><input type="number" min="0.000001" step="any" value={member.contribution ?? ""}
              onChange={event => setMember(index, { contribution: event.target.value })} /></Field>}
          <Field label={"Alasan pemilihan " + member.role}><input maxLength={255} value={member.reason || ""}
            onChange={event => setMember(index, { reason: event.target.value })} /></Field>
        </div>
        {candidate && <div className="personnel-row-heading">
          <span>Setelah disimpan · {number(candidate.projected_weight)} poin</span>
          <LoadBadge status={candidate.projected_status} />
        </div>}
        {candidate?.warnings.length > 0 && <Banner tone="warning">{candidate.warnings.join(" ")}</Banner>}
      </div>;
    })}
    {!values.service_id ? <p className="muted">Pilih layanan untuk menampilkan rekomendasi.</p> : <>
      <h3>Rekomendasi personel</h3>
      {result.loading && <Loading label="Menghitung rekomendasi" />}
      {result.error && <Banner tone="error">{result.error}</Banner>}
      {report && <>
        <p className="muted">Bobot order {number(report.order_weight)} poin · Alokasi {report.allocation}.
          {report.allocation === "kontribusi" && " Pembagian merata berlaku jika kontribusi tim belum lengkap."}
          {orderId && " Workload pada daftar kandidat dihitung di luar order ini."}</p>
        <details><summary>Bobot skor</summary><p className="muted">
          Ketersediaan {report.weights.availability}%, pengalaman {report.weights.experience}%, kompetensi {report.weights.competence}%.
          Workload tinggi atau kompetensi yang belum sesuai menghasilkan status alternatif.</p></details>
        <div className="tabs" aria-label="Peran rekomendasi">{roles.map(name => <button key={name} type="button"
          className={"button " + (role === name ? "primary" : "secondary")} aria-pressed={role === name} onClick={() => setRole(name)}>{name}</button>)}</div>
        <CandidateTable key={role} candidates={report.roles[role]} role={role} onSelect={choose} />
      </>}
    </>}
  </section>;
}

function WorkloadChart({ people }) {
  const active = people.filter(item => Number(item.active_weight) > 0).reverse();
  const visible = active.slice(0, 12);
  return <section className="panel stack">
    <h2>Beban aktif tertinggi</h2>
    {visible.length === 0 ? <p className="muted">Belum ada poin workload aktif pada filter ini.</p> :
      <ol className="personnel-chart">{visible.map(item => <li key={item.id}>
        <span>{item.name}</span><meter min="0" max={Number(visible[0].active_weight)} value={Number(item.active_weight)}
          aria-label={"Bobot aktif " + item.name} /><strong>{number(item.active_weight)} poin</strong>
      </li>)}</ol>}
    {active.length > 12 && <small className="muted">12 dari {number(active.length)} personel dengan beban aktif.</small>}
  </section>;
}

function WorkloadDetail({ person, detail, offset, setOffset }) {
  return <section className="panel stack">
    <div className="personnel-row-heading"><h2>{person.name}</h2>
      <a className="text-link" href={link("personnel", { tab: "competencies", f_employee_id: person.id })}>Buka kompetensi</a></div>
    <div className="field-grid">
      <div><strong>Jenis pekerjaan selesai</strong><ul className="personnel-facts">
        {Object.entries(detail.work_types).map(([name, count]) => <li key={name}>{name} · {number(count)}</li>)}
        {!Object.keys(detail.work_types).length && <li>Belum ada pekerjaan selesai.</li>}
      </ul></div>
      <div><strong>Produk pekerjaan selesai</strong><ul className="personnel-facts">
        {Object.entries(detail.products).map(([name, count]) => <li key={name}>{name} · {number(count)}</li>)}
        {!Object.keys(detail.products).length && <li>Belum ada produk tercatat.</li>}
      </ul></div>
    </div>
    {detail.competencies.length > 0 && <details><summary>Kompetensi tercatat ({number(detail.competencies.length)})</summary>
      <ul className="personnel-facts">{detail.competencies.map((skill, index) => <li key={index}>
        {skill.name} · {skill.expires_on ? "Berlaku sampai " + date(skill.expires_on) : "Masa berlaku belum tercatat"}
      </li>)}</ul></details>}
    {!detail.competencies.length && <p className="muted">Kompetensi belum tercatat.</p>}
    {detail.orders.length ? <div className="table-scroll"><table className="data-table">
      <thead><tr>{["Order", "Jenis pekerjaan", "Produk", "Peran dan periode", "Status order", "Bobot aktif"].map(name =>
        <th scope="col" key={name}>{name}</th>)}</tr></thead>
      <tbody>{detail.orders.map(row => <tr key={row.order_id}>
        <td><a className="text-link" href={link("orders", { id: row.order_id })}>{row.erp_no}</a><small className="subline">{row.title}</small></td>
        <td>{row.work_type}</td><td>{row.products.join(", ") || "—"}</td>
        <td>{row.roles.map((entry, i) => <div key={i}><strong>{entry.role}</strong> · {entry.source}
          <small className="subline">{date(entry.assigned_on)} – {date(entry.target_on)}</small></div>)}</td>
        <td>{row.status}</td><td>{number(row.weight)} dari {number(row.order_weight)} poin
          {row.default_complexity && <small className="subline">Bobot sedang bawaan</small>}</td>
      </tr>)}</tbody>
    </table></div> : <Empty title="Belum ada order pada filter ini" />}
    {detail.total > 25 && <div className="button-row">
      <button type="button" className="button secondary" aria-label="Pekerjaan sebelumnya" disabled={!offset}
        onClick={() => setOffset(offset - 25)}><ChevronLeft size={16} /></button>
      <span>{number(offset + 1)}–{number(Math.min(offset + 25, detail.total))} dari {number(detail.total)}</span>
      <button type="button" className="button secondary" aria-label="Pekerjaan berikutnya" disabled={offset + 25 >= detail.total}
        onClick={() => setOffset(offset + 25)}><ChevronRight size={16} /></button>
    </div>}
  </section>;
}

export function PersonnelWorkload({ initialPerson }) {
  const [filters, setFilters] = useState({ person: initialPerson || "" });
  const [draft, setDraft] = useState({});
  const [offset, setOffset] = useState(0);
  const [descending, setDescending] = useState(false);
  const change = (key, value) => setDraft(previous => ({ ...previous, [key]: value }));
  const apply = (event) => {
    event.preventDefault();
    setFilters(Object.fromEntries(Object.entries(draft).map(([key, value]) => [key, value.trim()])));
    setOffset(0);
  };
  const reset = () => { setDraft({}); setFilters({}); setOffset(0); };
  const viewPerson = (id) => {
    setFilters(previous => ({ ...previous, person: id }));
    setOffset(0);
  };
  const { data, error } = useRequest("/personnel/workload" + query({ ...filters, offset }));
  const people = data?.people ?? [];
  const ordered = descending ? [...people].reverse() : people;
  return <div className="stack">
    <section className="panel stack"><h2>Beban personel</h2>
      <form className="stack" onSubmit={apply} aria-label="Filter beban penugasan">
        <div className="field-grid personnel-filters">
          {[["q", "Nama personel", "Ketik nama pegawai"], ["service_name", "Layanan", "Ketik nama atau kode layanan"],
            ["work_name", "Jenis pekerjaan", "Ketik jenis pekerjaan"], ["product_name", "Produk", "Ketik nama produk"],
            ["status", "Status order", "baru, berjalan, selesai, atau batal"]].map(([field, label, placeholder]) =>
            <Field label={label} key={field}><input type="search" placeholder={placeholder} value={draft[field] || ""}
              maxLength={120} onChange={event => change(field, event.target.value)} /></Field>)}
          <Field label="Dari"><input type="date" value={draft.from || ""} onChange={event => change("from", event.target.value)} /></Field>
          <Field label="Sampai"><input type="date" value={draft.to || ""} onChange={event => change("to", event.target.value)} /></Field>
        </div>
        <div className="button-row">
          <button type="submit" className="button primary">Terapkan</button>
          <button type="button" className="button secondary" onClick={reset}>Atur ulang</button>
        </div>
      </form>
      <p className="muted">Bobot pada filter ini dihitung dari tim order, PIC lama, dan ST yang disetujui. Satu personel dihitung satu kali per order.</p>
    </section>
    {error ? <Banner tone="error">{error}</Banner> : !data ? <Loading /> : <>
      {!filters.person && <WorkloadChart people={people} />}
      {people.length ? <section className="card table-card">
        <div className="table-title"><h2>Distribusi workload</h2>
          <button type="button" className="button secondary" onClick={() => setDescending(value => !value)}>
            {descending ? "Tertinggi dahulu" : "Terendah dahulu"}
          </button></div>
        <div className="table-scroll"><table className="data-table">
          <thead><tr>{["Personel", "Order aktif", "Bobot aktif", "Kapasitas poin", "Status", "Order selesai"].map(name =>
            <th scope="col" key={name}>{name}</th>)}</tr></thead>
          <tbody>{ordered.map(row => <tr key={row.id}>
            <td><button type="button" className="text-link" onClick={() => viewPerson(row.id)}>{row.name}</button></td>
            <td>{number(row.active_orders)}</td><td>{number(row.active_weight)}</td><td>{number(row.capacity)}</td>
            <td><LoadBadge status={row.status} /></td><td>{number(row.completed_orders)}</td>
          </tr>)}</tbody>
        </table></div>
      </section> : <Empty title="Personel belum tersedia" />}
      {data.detail && people[0] && <WorkloadDetail person={people[0]} detail={data.detail} offset={offset} setOffset={setOffset} />}
    </>}
  </div>;
}
