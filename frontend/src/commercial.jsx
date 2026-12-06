import { useState } from "react";
import { date, link, money, number, query, today, useRequest } from "./api";
import { DataTable } from "./continuity";
import { Banner, Empty, Field, Loading, Reference, Tag } from "./ui";

function Dynamic({ request, children }) {
  return request.error ? <Banner tone="error">{request.error}</Banner> : !request.data ? <Loading /> : children(request.data);
}

export function ServiceMatrix({ initialCustomer }) {
  const [customer, setCustomer] = useState(initialCustomer || "");
  const request = useRequest(customer ? "/intelligence/customers/" + customer + "/service-matrix" : null);
  return <div className="page-stack">
    <div className="card panel"><Field label="Pelanggan"><Reference resource="orders" field="customer_id" value={customer}
      onChange={setCustomer} ariaLabel="Cari pelanggan untuk matriks jasa" /></Field></div>
    {customer ? <Dynamic request={request}>{data => <section className="card panel stack">
      <h2>Matriks pelanggan dan jasa</h2>
      <DataTable columns={["Jasa", "Lifecycle", "Order ERP", "Status", "Skor review", "Review"]}
        rows={data.map(row => [row.service, row.stage, number(row.orders), <Tag value={row.status} />,
          row.score == null ? "Belum dinilai" : <details><summary>{number(row.score)} / 100</summary><ul>
            {row.components.map(item => <li key={item.factor}>{item.factor.replace("_weight", "")} · {number(item.points)} / {item.weight}</li>)}
          </ul></details>,
          row.rule_id ? <a className="text-link" href={link("customers", {
            tab: "customer_service_reviews", id: row.review_id, f_customer_id: customer, f_rule_id: row.rule_id,
          })}>Tinjau kelayakan</a> : "Aturan belum tersedia",
        ])} />
    </section>}</Dynamic> : <Empty title="Pilih pelanggan untuk melihat histori dan kelayakan jasa" />}
  </div>;
}

export function PipelineSummary() {
  const request = useRequest("/intelligence/pipeline");
  return <Dynamic request={request}>{data => <section className="card panel stack">
    <h2>Pipeline terbuka</h2>
    <div className="inline-summary key-figures">
      <span>{number(data.open)} peluang</span><span>Nilai {money(data.estimated_value)}</span>
      <span>Tertimbang {money(data.weighted)}</span><span>Konversi historis {data.conversion_rate == null ? "—" : number(data.conversion_rate) + "%"}</span>
      <span>{number(data.overdue)} tindak lanjut lewat jadwal</span>
    </div>
    <p className="muted">{number(data.weightable)} peluang memiliki nilai dan dasar probabilitas. Ringkasan pada {date(data.as_of)}.</p>
    {data.open > 0 && <details>
      <summary>Umur peluang dan distribusi per jasa</summary>
      <p className="muted">Umur dihitung sejak peluang pertama kali dicatat di ONWRD.</p>
      <DataTable columns={["Umur peluang", "Jumlah"]} rows={data.aging.map(row => [row.label, number(row.count)])} />
      <DataTable columns={["Jasa", "Peluang terbuka", "Nilai IDR", "Tertimbang IDR"]} rows={data.services.map(row => [
        row.id ? <a className="text-link" href={link("prospects", { f_service_id: row.id })}>{row.name}</a> : "Belum tersedia",
        number(row.count), money(row.estimated), money(row.weighted),
      ])} />
    </details>}
  </section>}</Dynamic>;
}

export function CustomerAnalytics() {
  const [filters, setFilters] = useState({ year: today().slice(0, 4), basis: "official" });
  const [offset, setOffset] = useState(0);
  const request = useRequest("/intelligence/customer-analytics" + query({ ...filters, offset }));
  const set = (key, value) => { setOffset(0); setFilters(old => ({ ...old, [key]: value })); };
  return <div className="page-stack"><div className="card panel field-grid">
    <Field label="Tahun"><input type="number" min="2001" max="2100" value={filters.year} onChange={event => set("year", event.target.value)} /></Field>
    <Field label="Basis"><select value={filters.basis} onChange={event => set("basis", event.target.value)}>
      <option value="official">Jurnal resmi</option><option value="source">Ledger terpetakan</option>
    </select></Field>
    <Field label="Kelompok"><select value={filters.cohort || ""} onChange={event => set("cohort", event.target.value)}>
      <option value="">Semua</option><option value="berlanjut">Positif di kedua periode</option>
      <option value="menjadi_nonpositif">Menjadi nonpositif</option><option value="menjadi_positif">Menjadi positif</option>
    </select></Field>
  </div><Dynamic request={request}>{data => <section className="card panel stack">
    <h2>Kontribusi dan kontinuitas pelanggan</h2>
    <div className="inline-summary key-figures"><span>CR5 {data.cr5 == null ? "—" : number(data.cr5) + "%"}</span><span>CR10 {data.cr10 == null ? "—" : number(data.cr10) + "%"}</span>
      <span>Kontinuitas {data.continuity == null ? "—" : number(data.continuity) + "%"}</span><span>Netto {money(data.net_revenue)}</span></div>
    <p className="muted">IDR · Cut-off {date(data.cutoff)} dibandingkan dengan {date(data.base_cutoff)}.</p>
    <DataTable columns={["Pelanggan", "Net periode ini", "Net periode dasar", "Transaksi periode ini", "Kelompok"]}
      rows={data.items.map(row => [<a className="text-link" href={link("customers", { tab: "customer_360", id: row.id })}>{row.name}</a>,
        money(row.current?.net), money(row.previous?.net), number(row.current?.count), <Tag value={row.cohort} />])} />
    {data.total > 50 && <div className="button-row"><button className="button secondary" disabled={!offset}
      onClick={() => setOffset(offset - 50)}>Sebelumnya</button><button className="button secondary"
      disabled={offset + 50 >= data.total} onClick={() => setOffset(offset + 50)}>Berikutnya</button></div>}
  </section>}</Dynamic></div>;
}

export function MarketMap() {
  const [draft, setDraft] = useState({});
  const [filters, setFilters] = useState({});
  const [site, setSite] = useState(null);
  const request = useRequest("/intelligence/market-map" + query(filters));
  const set = (key, value) => setDraft(old => ({ ...old, [key]: value }));
  return <div className="page-stack">
    <form className="card panel stack" onSubmit={event => { event.preventDefault(); setFilters(draft); setSite(null); }}>
      <div className="field-grid">
        <Field label="Provinsi"><input value={draft.province || ""} onChange={event => set("province", event.target.value)} /></Field>
        <Field label="Kabupaten atau kota"><input value={draft.city || ""} onChange={event => set("city", event.target.value)} /></Field>
        <Field label="Awal pendapatan"><input type="date" value={draft.from || ""} onChange={event => set("from", event.target.value)} /></Field>
        <Field label="Akhir pendapatan"><input type="date" value={draft.to || ""} onChange={event => set("to", event.target.value)} /></Field>
        <Field label="Unit"><Reference resource="orders" field="unit_id" value={draft.unit} onChange={value => set("unit", value)} /></Field>
        <Field label="Sektor"><Reference resource="customers" field="sector_id" value={draft.sector} onChange={value => set("sector", value)} /></Field>
        <Field label="Portofolio"><Reference resource="orders" field="portfolio_id" value={draft.portfolio}
          onChange={value => setDraft(old => ({ ...old, portfolio: value, service: "" }))} /></Field>
        <Field label="Jasa"><Reference resource="orders" field="service_id" value={draft.service}
          filters={{ portfolio_id: draft.portfolio }} onChange={value => set("service", value)} /></Field>
      </div>
      <button className="button primary">Terapkan filter peta</button>
    </form>
    <Dynamic request={request}>{data => {
      const lons = data.points.map(row => Number(row.longitude));
      const lats = data.points.map(row => Number(row.latitude));
      const minLon = Math.min(...lons), minLat = Math.min(...lats);
      const span = Math.max(0.02, Math.max(...lons) - minLon, Math.max(...lats) - minLat);
      const selected = data.points.find(row => row.id === site);
      return <section className="card panel stack">
        <h2>Peta lokasi pelanggan</h2>
        <p className="muted">{number(data.verified)} dari {number(data.total_sites)} site memiliki koordinat tervalidasi. Market share dan penetrasi memerlukan data pasar.</p>
        {data.points.length === 0 ? <Empty title="Belum ada koordinat tervalidasi" /> : <>
          <div className="coordinate-map" role="group" aria-label="Peta koordinat site">
            {data.points.map(row => <button type="button" key={row.id} aria-label={row.name + " · " + row.customer} title={row.name}
              aria-pressed={site === row.id} style={{ left: 7 + 86 * (Number(row.longitude) - minLon) / span + "%",
                top: 93 - 86 * (Number(row.latitude) - minLat) / span + "%" }} onClick={() => setSite(row.id)} />)}
          </div>
          {data.verified > data.points.length && <p className="muted">Peta memuat {number(data.points.length)} titik. Persempit filter wilayah untuk melihat area lain.</p>}
          {selected && <div className="inline-summary key-figures">
            <a className="text-link" href={link("customers", { tab: "customer_360", id: selected.customer_id })}>{selected.customer} · {selected.name}</a>
            <span>{selected.city}, {selected.province}</span>
            <span>Pendapatan IDR {money(selected.revenues)}</span><span>Kontribusi geografis {number(selected.share)}%</span>
            <span>Peluang terbuka {number(selected.opportunities)}</span>
          </div>}
        </>}
      </section>;
    }}</Dynamic>
  </div>;
}
