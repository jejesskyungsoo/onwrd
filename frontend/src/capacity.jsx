import { useState } from "react";
import { date, number, query, useRequest } from "./api";
import { Banner, Empty, Field, Loading, Reference } from "./ui";

const formatFTE = (value) => value == null ? "Belum tercatat" : number(value);
const ratio = (value) => value == null ? "—" : number(value) + "%";
const capacityFilters = [
  ["portfolio", "Portofolio", "portfolio_id"], ["service", "Layanan", "service_id"],
  ["unit", "Unit", "unit_id"], ["coordinator", "Koordinator", "coordinator_id"],
];

function CapacityDistribution({ people }) {
  const measured = people.filter(row => row.projected_load != null);
  if (!measured.length) return null;
  const max = Math.max(100, ...measured.map(row => Number(row.projected_load)));
  return <div className="panel stack">
    <h3>Proyeksi beban terhadap kapasitas</h3>
    <ul className="capacity-distribution">
      {measured.slice(0, 12).map(row => <li key={row.id}>
        <span>{row.name}</span>
        <meter max={max} value={Number(row.projected_load)} aria-label={"Proyeksi kapasitas " + row.name} />
        <strong>{ratio(row.projected_load)}</strong>
      </li>)}
    </ul>
    {measured.length > 12 && <small className="muted">12 proyeksi tertinggi. Seluruh personel tersedia pada tabel.</small>}
  </div>;
}

function MonthlyHeatmap({ people }) {
  const active = people.filter(row => Object.keys(row.monthly).length);
  const months = [...new Set(active.flatMap(row => Object.keys(row.monthly)))].sort();
  if (!months.length) return null;
  const max = active.reduce((highest, row) =>
    Math.max(highest, ...Object.values(row.monthly).map(value => Number(value.actual ?? 0))), 1);
  return <details className="panel">
    <summary>Peta panas jam aktual per bulan</summary>
    <p className="muted">Intensitas mengikuti jam aktual yang disetujui. Tanda pisah menunjukkan belum tercatat. Rincian estimasi dan rencana tersedia di judul sel.</p>
    <div className="table-scroll"><table className="data-table capacity-heatmap">
      <thead><tr><th scope="col">Personel</th>{months.map(month => <th scope="col" key={month}>{month}</th>)}</tr></thead>
      <tbody>{active.map(row => <tr key={row.id}><th scope="row">{row.name}</th>{months.map(month => {
        const values = row.monthly[month];
        const intensity = values?.actual == null ? 0 : .1 + .45 * Number(values.actual) / max;
        return <td key={month} style={{ "--intensity": intensity }}
          title={`Estimasi ${number(values?.estimated)} jam · Rencana ${number(values?.planned)} jam`}>{number(values?.actual)}</td>;
      })}</tr>)}</tbody>
    </table></div>
  </details>;
}

export function CapacityPanel({ revision = 0 }) {
  const [draft, setDraft] = useState({ factor: "1" });
  const [filters, setFilters] = useState(draft);
  const { data, error, loading } = useRequest("/intelligence/capacity" + query(filters), revision);
  const set = (field, value) => setDraft(old => ({ ...old, [field]: value }));
  return <div className="stack">
    <form className="card panel stack" aria-label="Filter kapasitas" onSubmit={event => { event.preventDefault(); setFilters(draft); }}>
      <div className="field-grid">
        <Field label="Dari"><input type="date" value={draft.from || ""} onChange={e => set("from", e.target.value)} /></Field>
        <Field label="Sampai"><input type="date" value={draft.to || ""} onChange={e => set("to", e.target.value)} /></Field>
        <Field label="Nama personel"><input type="search" value={draft.q || ""} onChange={e => set("q", e.target.value)} /></Field>
        {capacityFilters.map(([key, label, field]) => <Field key={key} label={label}>
          <Reference resource="orders" field={field} ariaLabel={label} value={draft[key] || ""} onChange={value => set(key, value)} />
        </Field>)}
        <Field label="Faktor estimasi"><input type="number" step=".05" min=".25" max="3" required value={draft.factor} onChange={e => set("factor", e.target.value)} /></Field>
      </div>
      <button className="button primary">Hitung kapasitas</button>
    </form>
    {error ? <Banner tone="error">{error}</Banner> : !data && loading ? <Loading /> : data && <section className="card table-card">
      <div className="table-title"><div><h2>FTE dan perencanaan kapasitas</h2>
        <span>{date(data.from)} – {date(data.to)} · Aktual sampai {date(data.actual_cutoff)}</span></div></div>
      <div className="panel stack">
        <div className="inline-summary key-figures">
          <span title="Koefisien variasi projected capacity load">CV {number(data.distribution.cv)}</span>
          <span title="Gini 0 menunjukkan seluruh beban terukur setara">Gini {number(data.distribution.gini)}</span>
          <span>{number(data.distribution.comparable)} personel dengan estimasi dan kapasitas</span>
          <span title="ST memenuhi seluruh syarat yang valid dibagi ST yang memerlukan kompetensi">Cakupan kompetensi {ratio(data.coverage.rate)}</span>
        </div>
        <p className="muted">Jam aktual memakai aktivitas disetujui. Proyeksi memakai alokasi estimasi × faktor {number(data.sensitivity_factor)}. Kapasitas bersih memakai hari kerja dan jam tidak tersedia yang tercatat.</p>
      </div>
      <CapacityDistribution people={data.people} />
      {!data.people.length ? <Empty title="Belum ada personel dalam cakupan" /> : <div className="table-scroll"><table className="data-table">
        <thead><tr>{["Personel", "Order dikerjakan", "Produk tertaut", "ST aktif", "Jam estimasi", "Sisa jam estimasi", "Jam rencana", "Jam aktual", "Kapasitas", "FTE estimasi", "FTE aktual", "Proyeksi beban", "Utilisasi aktual"].map(name =>
          <th scope="col" key={name}>{name}</th>)}</tr></thead>
        <tbody>{data.people.map(row => <tr key={row.id}>
          <td><strong>{row.name}</strong>{row.capacity_assumed && <small className="subline">Standar 8 jam per hari</small>}</td>
          <td>{number(row.order_count)}</td><td>{number(row.product_count)}</td><td>{number(row.active_assignments)}</td>
          <td>{number(row.estimated_hours)}</td><td>{number(row.remaining_estimated_hours)}</td><td>{number(row.planned_hours)}</td><td>{number(row.actual_hours)}</td><td>{number(row.capacity_hours)}</td>
          <td>{formatFTE(row.estimated_fte)}</td><td>{formatFTE(row.actual_fte)}</td><td>{ratio(row.projected_load)}</td><td>{ratio(row.utilization)}</td>
        </tr>)}</tbody>
      </table></div>}
      <MonthlyHeatmap people={data.people} />
    </section>}
  </div>;
}
