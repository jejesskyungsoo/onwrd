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
  if (field === "application_id") return { order_id: values.order_id };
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

export function requirementPayload(rows) {
  return rows.map(row => ({
    name: row.name.trim(), assignment_role: row.assignment_role,
    certificate_required: row.certificate_required,
  }));
}

function useRecommendations(values, orderId, team, requirements, products) {
  const payload = values.service_id ? JSON.stringify({
    service_id: Number(values.service_id), order_id: orderId || null,
    work_type_id: Number(values.work_type_id) || null, catalog_product_id: Number(values.catalog_product_id) || null,
    complexity: values.complexity || null, received_on: values.received_on || null, target_on: values.target_on || null,
    competency_requirements: requirementPayload(requirements).filter(row => row.name),
    product_names: products.map(name => name.trim()).filter(Boolean),
    team: teamPayload(team),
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

function RequirementFields({ requirements, onChange }) {
  function update(index, values) {
    onChange(requirements.map((row, i) => i === index ? { ...row, ...values } : row));
  }
  return <div className="stack">
    <div className="personnel-row-heading">
      <h3>Syarat kompetensi order</h3>
      <button className="button secondary" type="button" disabled={requirements.length >= 50}
        onClick={() => onChange([...requirements, { name: "", assignment_role: "semua", certificate_required: false }])}>
        <Plus size={15} /> Tambah kompetensi
      </button>
    </div>
    {requirements.map((row, index) => <div className="order-requirement" key={index}>
      <Field label={"Kompetensi " + (index + 1)} required>
        <input required maxLength={255} value={row.name} onChange={event => update(index, { name: event.target.value })} />
      </Field>
      <Field label={"Berlaku untuk " + (index + 1)}>
        <select value={row.assignment_role} onChange={event => update(index, { assignment_role: event.target.value })}>
          <option value="semua">PIC dan Assessor</option>
          {roles.map(role => <option key={role}>{role}</option>)}
        </select>
      </Field>
      <label className="order-requirement-check">
        <input type="checkbox" className="check" checked={row.certificate_required}
          onChange={event => update(index, { certificate_required: event.target.checked })} /> Sertifikat wajib
      </label>
      <button className="icon-button" type="button" aria-label={"Hapus kompetensi " + (index + 1)}
        onClick={() => onChange(requirements.filter((_, i) => i !== index))}><X size={16} /></button>
    </div>)}
  </div>;
}

function CandidateCards({ candidates, role, team, allowDualRole, onSelect, onRemove }) {
  const [search, setSearch] = useState("");
  const [limit, setLimit] = useState(6);
  const filtered = candidates.filter(row => row.name.toLocaleLowerCase("id").includes(search.trim().toLocaleLowerCase("id")));
  return <div className="stack">
    <Field label="Cari kandidat"><input type="search" value={search} placeholder="Ketik nama personel"
      onChange={event => { setSearch(event.target.value); setLimit(6); }} /></Field>
    {!filtered.length ? <Empty title="Kandidat belum tersedia" /> : <div className="candidate-grid">
      {filtered.slice(0, limit).map(person => {
        const member = team.find(row => Number(row.employee_id) === person.id && row.role === role);
        const locked = !allowDualRole && team.some(row => Number(row.employee_id) === person.id && row.role !== role);
        return <article className={"card candidate-card" + (member ? " candidate-selected" : "")} key={person.id} aria-label={person.name}>
          <div className="personnel-row-heading">
            <h3>{person.name}</h3>
            <span className={person.priority === "Prioritas utama" ? "tag tag-green" : "tag"}>
              {person.score === null ? "Data belum lengkap" : person.priority}
            </span>
          </div>
          <dl className="candidate-metrics">
            <div><dt>Beban aktif</dt><dd>{person.load_recorded ? <>
              {number(person.active_orders)} order · {number(person.active_weight)} poin <LoadBadge status={person.load.status} />
            </> : "Belum tercatat"}</dd></div>
            <div><dt>FTE aktual bulan ini</dt><dd>{person.actual_fte == null ? "Belum tercatat" : number(person.actual_fte)}</dd></div>
            <div><dt>Pengalaman relevan</dt><dd>{number(person.experience)} order selesai</dd></div>
            <div><dt>Produk / layanan</dt><dd>{person.product_fit}</dd></div>
          </dl>
          <p className="muted">Kompetensi {person.competence.status}{person.competence.matched.length > 0 &&
            " · " + person.competence.matched.join(", ")}</p>
          {(person.reasons.length > 0 || person.warnings.length > 0) && <details className="personnel-explanation">
            <summary>Rincian kecocokan</summary>
            <ul>{person.reasons.concat(person.warnings).map(reason => <li key={reason}>{reason}</li>)}</ul>
          </details>}
          <div className="personnel-row-heading">
            <strong>{person.score === null ? "Skor belum tersedia" : number(person.score) + " / 100"}</strong>
            {member ? <button type="button" className="button secondary" onClick={() => onRemove(member)}
              aria-label={"Lepas " + person.name + " dari " + role}>Dipilih</button> :
              <button type="button" className="button primary" disabled={locked}
                aria-label={"Pilih " + person.name + " sebagai " + role} onClick={() => onSelect(person)}>
                {locked ? "Dipilih pada peran lain" : "Pilih " + role}
              </button>}
          </div>
        </article>;
      })}
    </div>}
    {filtered.length > limit && <button type="button" className="button secondary" onClick={() => setLimit(limit + 6)}>Tampilkan kandidat lain</button>}
  </div>;
}

export function OrderTeamEditor({ values, orderId, team, onChange, requirements, onRequirementsChange, products }) {
  const [role, setRole] = useState("PIC");
  const result = useRecommendations(values, orderId, team, requirements, products);
  const report = result.data;

  function choose(person) {
    if (team.some(member => Number(member.employee_id) === person.id &&
      (member.role === role || !report.allow_dual_role))) return;
    onChange([...team, { employee_id: String(person.id), name: person.name, role }]);
  }

  function remove(member) {
    onChange(team.filter(row => row !== member));
  }

  return <section className="panel stack order-team" aria-label="Tim order">
    <RequirementFields requirements={requirements} onChange={onRequirementsChange} />
    <div className="personnel-row-heading"><h3>Tim order</h3></div>
    {team.length > 0 && <div className="selected-team">
      {team.map((member, index) => {
        const candidate = report?.roles[member.role]?.find(row => row.id === Number(member.employee_id));
        return <div className="action-panel stack" key={member.employee_id + member.role}>
          <div className="personnel-row-heading">
            <div><strong>{member.name || candidate?.name || "#" + member.employee_id}</strong>
              <small className="subline">{member.role}{member.role === "PIC" &&
                index === team.findIndex(row => row.role === "PIC") ? " utama" : ""}</small></div>
            <button type="button" className="icon-button" aria-label={"Hapus " + member.role} onClick={() => remove(member)}><X size={16} /></button>
          </div>
          {report?.allocation === "kontribusi" &&
            <Field label="Kontribusi relatif"><input type="number" min="0.000001" step="any" value={member.contribution ?? ""}
              onChange={event => onChange(team.map(row => row === member ? { ...row, contribution: event.target.value } : row))} /></Field>}
          {candidate && <div className="personnel-row-heading">
            <span>Setelah disimpan · {number(candidate.projected_weight)} poin</span>
            <LoadBadge status={candidate.projected_status} />
          </div>}
          {candidate?.warnings.length > 0 && <Banner tone="warning">{candidate.warnings.join(" ")}</Banner>}
        </div>;
      })}
    </div>}
    {!values.service_id ? <p className="muted">Pilih layanan untuk menampilkan rekomendasi.</p> : <>
      <div className="personnel-row-heading">
        <h3>Rekomendasi personel</h3>
        <div className="button-row" aria-label="Peran rekomendasi">{roles.map(name => <button key={name} type="button"
          className={"button " + (role === name ? "primary" : "secondary")} aria-pressed={role === name} onClick={() => setRole(name)}>
          <Plus size={15} /> Tambah {name}
        </button>)}</div>
      </div>
      {result.loading && <Loading label="Menghitung rekomendasi" />}
      {result.error && <Banner tone="error">{result.error}</Banner>}
      {report && <>
        {report.unmapped_products.length > 0 && <Banner>Produk belum dipetakan ke katalog · {report.unmapped_products.join(", ")}</Banner>}
        {report.requirements[role].length > 0 ? <details className="order-matching-rules">
          <summary>Syarat kompetensi {role}</summary>
          <ul className="personnel-facts">{report.requirements[role].map(row => <li key={row.name}>
            {row.name}{row.certificate && " · Sertifikat berlaku wajib"}
          </li>)}</ul>
        </details> : <p className="muted">Syarat kompetensi {role} belum tersedia untuk lingkup pekerjaan ini.</p>}
        <CandidateCards key={role} candidates={report.roles[role]} role={role} team={team}
          allowDualRole={report.allow_dual_role} onSelect={choose} onRemove={remove} />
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
