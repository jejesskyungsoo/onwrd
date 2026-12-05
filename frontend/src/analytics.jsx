import { useMemo, useState } from "react";
import {
  Activity, ArrowRight, BarChart3, CalendarDays, ChartNoAxesCombined, ClipboardList, FileSpreadsheet,
  Gauge, Layers, SlidersHorizontal, TrendingUp,
} from "lucide-react";
import { api, date, link, money, month, number, percentage, query, today, useRequest } from "./api";
import { portfolioNames, tabsFor } from "./navigation";
import { Heading, ModuleTabs, ResourcePanel } from "./modules";
import { PersonnelWorkload } from "./personnel";
import { FteWorkload } from "./fte-workload";
import { Banner, Dialog, Download, Empty, Field, Loading, Reference } from "./ui";

const yearNow = Math.max(2026, Number(today().slice(0, 4)));
const years = Array.from({ length: yearNow - 2020 }, (_, i) => yearNow - i);
const semarang = "Cabang Semarang";
const monthRange = (key) => {
  const [year, num] = key.split("-").map(Number);
  const day = new Date(Date.UTC(year, num, 0)).getUTCDate();
  return { from: key + "-01", to: key + "-" + day };
};
const initial = (route) => ({
  from: route.filters.from || yearNow + "-01-01", to: route.filters.to || yearNow + "-12-31",
  unit: route.filters.unit || semarang, portfolio: route.filters.portfolio || "", biu_only: true,
});
const total = (rows, key) => {
  const values = (rows || []).map((row) => row[key]).filter((value) => value !== null && value !== undefined);
  return values.length ? values.reduce((sum, value) => sum + Number(value), 0) : null;
};
const statuses = ["baru", "berjalan", "selesai", "batal"];

function ScopeFilters({ filters, onChange, financial, hideYears = false, advancedDefault = false, allowPerson = false, dateOnly = false }) {
  const [advanced, setAdvanced] = useState(advancedDefault);
  const opts = useRequest(financial ? "/units" : null).data || [];
  const set = (key, value) => onChange({ ...filters, [key]: value });
  const selectedYear = filters.from?.slice(0, 4);
  const completeYear = filters.from === selectedYear + "-01-01" && filters.to === selectedYear + "-12-31";
  return <div className="scope">
    <div className="scope-primary">
      {!hideYears && <label className="control"><CalendarDays size={16} /><span className="sr-only">Periode</span>
        <select aria-label="Periode" value={completeYear ? selectedYear : "custom"} onChange={(e) => {
          if (e.target.value === "custom") { setAdvanced(true); return; }
          const year = e.target.value;
          onChange({ ...filters, from: year + "-01-01", to: year + "-12-31" });
        }}><option value="custom">Periode khusus</option>{years.map((year) => <option key={year} value={year}>Tahun {year}</option>)}</select>
      </label>}
      {!dateOnly && <label className="control"><Layers size={16} /><span className="sr-only">Portofolio</span>
        <select aria-label="Portofolio" value={filters.portfolio || ""} onChange={(e) => set("portfolio", e.target.value)}><option value="">Semua portofolio</option>
          {Object.entries(portfolioNames).map(([code, name]) => <option key={code} value={code}>{name}</option>)}</select>
      </label>}
      {financial && <label className="control"><span className="sr-only">Unit sumber pendapatan</span>
        <select aria-label="Unit sumber pendapatan" value={filters.unit || semarang} onChange={(e) => set("unit", e.target.value)}>
          <option value="semua">Semua unit sumber</option>{[...new Set([semarang, ...opts])].map((unit) => <option key={unit}>{unit}</option>)}
        </select>
      </label>}
      {!hideYears && <button className="button secondary" aria-expanded={advanced} onClick={() => setAdvanced(!advanced)}><SlidersHorizontal size={16} /> Filter</button>}
    </div>
    {(advanced || hideYears) && <div className="scope-advanced">
      <Field label="Dari tanggal"><input type="date" value={filters.from || ""} onChange={(e) => set("from", e.target.value)} /></Field>
      <Field label="Sampai tanggal"><input type="date" value={filters.to || ""} onChange={(e) => set("to", e.target.value)} /></Field>
      {!allowPerson && !dateOnly && <>
        <Field label="Pelanggan"><Reference resource="orders" field="customer_id" value={filters.customer_id} onChange={(id) => set("customer_id", id)} /></Field>
        <Field label="PIC"><Reference resource="orders" field="pic_id" value={filters.pic_id} onChange={(id) => set("pic_id", id)} /></Field>
        <Field label="Status order"><select value={filters.status || ""} onChange={(e) => set("status", e.target.value)}>
          <option value="">Semua status</option>{statuses.map((status) => <option key={status}>{status}</option>)}
        </select></Field>
      </>}
      {allowPerson && <Field label="Personel"><Reference resource="assignments" field="employee_id" value={filters.person} onChange={(id) => set("person", id)} /></Field>}
    </div>}
  </div>;
}

function Stat({ label, value, foot, icon: Icon, tone = "blue", href }) {
  return <div className="card stat">
    <div className="stat-top"><span>{label}</span><i className={"metric-icon metric-" + tone}><Icon size={19} strokeWidth={1.9} /></i></div>
    <strong className="stat-value">{value}</strong>
    {foot && <div className="stat-foot">{href ? <a className="text-link" href={href}>{foot}<ArrowRight size={13} /></a> : foot}</div>}
  </div>;
}

function Chart({ rows, value = "retained_total", href, label }) {
  const display = rows.slice(-36);
  const max = Math.max(0, ...display.map((row) => Number(row[value] ?? 0)));
  const min = Math.min(0, ...display.map((row) => Number(row[value] ?? 0)));
  const span = max - min || 1;
  const zero = -min / span * 100;
  const markers = [max, max * 0.5, 0, ...(min < 0 ? [min] : [])];
  const compact = new Intl.NumberFormat("id-ID", { notation: "compact", maximumFractionDigits: 1 });
  return <div className="chart-overflow">
    <div className="bar-chart" role="group" aria-label={label}>
      <div className="chart-scale">
        {[...new Set(markers)].map((tick) => <span key={tick} style={{ bottom: (tick - min) / span * 100 + "%" }}>{compact.format(tick)}</span>)}
      </div>
      <div className="chart-columns" style={{ "--columns": Math.max(1, display.length) }}>
        {[...new Set(markers)].map((tick) => <div key={tick} className={"chart-line " + (tick === 0 ? "zero" : "")} style={{ bottom: (tick - min) / span * 100 + "%" }} />)}
        {display.map((row, i) => {
          const amount = row[value];
          const num = Number(amount ?? 0);
          const title = month(row.period) + " · " + (amount === null ? "Tidak tersedia" : money(amount));
          const bar = <div className={"chart-bar " + (num < 0 ? "negative" : "") + (amount === null ? " missing" : "")}
            style={{ height: Math.max(amount === null ? 1 : 0.8, Math.abs(num) / span * 100) + "%", bottom: (num < 0 ? zero + num / span * 100 : zero) + "%" }} />;
          return <div className="chart-slot" key={row.period} title={title}>
            {href ? <a href={href(row)} aria-label={title}>{bar}</a> : <div aria-label={title}>{bar}</div>}
            <span className="chart-month">{display.length <= 16 || i % 3 === 0 ? month(row.period) : ""}</span>
          </div>;
        })}
      </div>
    </div>
  </div>;
}

function ledgerFilters(filters) {
  return {
    from: filters.from, to: filters.to, tab: "revenue_ledger", portfolio: filters.portfolio, pic_id: filters.pic_id,
    order_status: filters.status, f_customer_id: filters.customer_id,
    f_unit: filters.unit === "semua" ? "" : filters.unit, biu_only: filters.biu_only,
  };
}

function HistoricalChart({ financial, filters }) {
  const rows = financial?.source.filter((item) => item.currency === "IDR") || [];
  const count = total(rows, "rows");
  const omitted = total(rows, "excluded");
  return <section className="card trend-card">
    <div className="card-head"><div><h2>Tren transaksi historis</h2><p>Nilai IDR bulanan setelah pengecualian kandidat duplikasi.</p></div>
      <span className="report-dot"><i /> IDR</span></div>
    {rows.length ? <Chart rows={rows} label="Tren transaksi historis per bulan dalam IDR"
      href={(row) => link("revenue", { ...ledgerFilters(filters), ...monthRange(row.period), f_currency: "IDR" })} /> :
      <Empty title="Transaksi belum tersedia">Ubah periode atau pilih semua portofolio untuk menelusuri data sumber.</Empty>}
    <div className="card-foot"><span>{count === null ? "—" : number(count) + " baris IDR"}{omitted > 0 ? " · " + number(omitted) + " dikeluarkan" : ""}</span>
      <a className="text-link" href={link("revenue", ledgerFilters(filters))}>Lihat transaksi <ArrowRight size={15} /></a></div>
  </section>;
}

function Portfolio({ metrics, filters }) {
  const values = Object.entries(portfolioNames).filter(([code]) => !filters.portfolio || filters.portfolio === code);
  const rows = metrics.operations.orders_by_portfolio;
  const max = Math.max(1, ...Object.values(rows));
  return <section className="card portfolio-card">
    <div className="card-head"><div><h2>Portofolio</h2><p>Order aktif pada periode terpilih.</p></div><span className="metric-icon metric-blue"><Layers size={18} /></span></div>
    <div className="portfolio-list">
      {values.map(([code, name]) => <div className="portfolio-row" key={code}>
        <span className={"portfolio-chip portfolio-" + code.toLowerCase()}>{code}</span><span>{name}</span>
        <div className="portfolio-line"><i style={{ width: (rows[code] || 0) / max * 100 + "%" }} /></div><strong>{rows[code] || 0}</strong>
      </div>)}
    </div>
  </section>;
}

function Priority({ items, canIssues }) {
  return <section className="card">
    <div className="card-head"><div><h2>Daftar prioritas</h2><p>Kendala terbuka diurutkan berdasarkan deadline.</p></div>
      {canIssues && <a className="text-link" href={link("issues")}>Lihat kendala <ArrowRight size={15} /></a>}</div>
    {!items.length ? <Empty title="Tidak ada kendala terbuka dalam filter" /> : <div className="priority-list">
      {items.map((issue) => <div key={issue.id} className="priority-row">
        <span className="metric-icon metric-orange"><Activity size={17} /></span>
        <div><strong>{issue.title}</strong><p>{issue.erp_no}</p></div>
        <span>{date(issue.due_on)}</span>
        {canIssues && <a href={link("issues", { id: issue.id })} className="icon-button" aria-label={"Lihat " + issue.title}><ArrowRight size={16} /></a>}
      </div>)}
    </div>}
  </section>;
}

function DashboardMetrics({ data, filters, meta }) {
  const operations = data.operations;
  const fin = data.financial;
  const workload = data.workload;
  const retained = total(fin?.source.filter((row) => row.currency === "IDR"), "retained_total");
  const periodTransactions = fin?.source.filter((row) => row.currency === "IDR") || [];
  return <>
    <div className="stats-grid">
      {fin && <Stat label="Transaksi sumber (IDR)" icon={BarChart3} value={money(retained)} foot="Tinjau nilai sumber" href={link("revenue", filters)} tone="blue" />}
      <Stat label="Order terpantau" icon={ClipboardList} value={number(operations.orders)} foot={number(operations.products) + " produk terdaftar"}
        href={link("orders", { from: filters.from, to: filters.to, portfolio: filters.portfolio, f_pic_id: filters.pic_id, f_customer_id: filters.customer_id, f_status: filters.status })} tone="teal" />
      <Stat label="Ketepatan SLA" icon={Activity} value={percentage(operations.sla_rate)}
        foot={operations.verified_completions ? number(operations.verified_completions) + " tahap dengan target" : "Belum ada tahap terverifikasi"}
        href={meta.resources.project_stages ? link("tracking") : null} tone="orange" />
      {workload && <Stat label="Jam aktual disetujui" icon={Gauge} value={number(workload.actual)}
        foot={workload.reference_hours == null ? "Belum ada data baseline pada periode" : number(workload.reference_hours) + " jam di baseline sumber"}
        href={link("workload", { tab: "workload_reference" })} tone="purple" />}
    </div>
    <div className="overview-grid">
      {fin ? <HistoricalChart financial={fin} filters={filters} /> : <Priority items={operations.priorities} canIssues={Boolean(meta.resources.issues)} />}
      <Portfolio metrics={data} filters={filters} />
    </div>
    <div className="overview-grid">
      {fin && <Priority items={operations.priorities} canIssues={Boolean(meta.resources.issues)} />}
      {(fin || data.pad) && <section className="card">
        <div className="card-head"><div><h2>Ringkasan finansial</h2><p>Realisasi dan rencana pada periode terpilih.</p></div></div>
        <dl className="finance-summary">
          {fin && <><div><dt>Realisasi pendapatan</dt><dd>{money(fin.actual)}</dd></div>
            <div><dt>Capaian RKAP</dt><dd>{percentage(fin.achievement)}</dd></div></>}
          {data.pad && <><div><dt>PAD aktual disetujui</dt><dd>{money(data.pad.actual)}</dd></div>
            <div><dt>Prognosa PAD terbuka</dt><dd>{money(data.pad.forecast)}</dd></div></>}
        </dl>
      </section>}
    </div>
  </>;
}

export function Dashboard({ route, meta, user }) {
  const [filters, setFilters] = useState(() => initial(route));
  const scopeQuery = query(filters);
  const { data, error, loading } = useRequest("/analytics/dashboard" + scopeQuery);
  const canExport = ["admin", "manager", "coordinator", "finance"].includes(user.role);
  return <div className="page-stack">
    <Heading title="Ringkasan Kinerja" subtitle="Bidang Inspeksi Umum · PT SUCOFINDO Cabang Semarang">
      {canExport && <Download href={"/export/report" + scopeQuery}>Ekspor laporan</Download>}
    </Heading>
    <ScopeFilters filters={filters} onChange={setFilters} financial={Boolean(meta.resources.revenue_ledger)} />
    {error ? <Banner tone="error">{error}</Banner> : data ? <DashboardMetrics data={data} filters={filters} meta={meta} /> : loading && <Loading />}
  </div>;
}

function ResultTable({ headers, records, render, empty = "Belum ada data dalam periode ini" }) {
  if (!records.length) return <Empty title={empty} />;
  return <div className="table-scroll"><table className="data-table"><thead><tr>
    {headers.map((label) => <th key={label} scope="col">{label}</th>)}</tr></thead>
    <tbody>{records.map((row, index) => <tr key={index}>{render(row).map((value, col) => <td key={col}>{value}</td>)}</tr>)}</tbody>
  </table></div>;
}

function RevenueOverview({ result, filters }) {
  const parsed = result.source.filter((row) => row.currency === "IDR");
  const other = result.source.filter((row) => row.currency !== "IDR");
  const unmapped = total(parsed, "unclassified");
  return <>
    <div className="stats-grid">
      <Stat label="Realisasi diakui" icon={TrendingUp} value={money(result.actual)} foot={result.basis === "historical" ? "Basis sumber terpetakan" : "Basis jurnal resmi"} />
      <Stat label="Target RKAP terisi" icon={BarChart3} value={money(result.target)} tone="teal"
        foot={result.target_basis === "tahunan" ? "RKAP tahunan · aktual " + number(result.actual_month_count) + " bulan"
          : result.target_complete ? "Cakupan target bulanan lengkap" : "Cakupan target bulanan belum lengkap"} />
      <Stat label="Capaian RKAP" icon={Gauge} tone="orange" value={percentage(result.achievement)} foot={"Selisih " + money(result.gap)} />
      <Stat label="Forecast tervalidasi" icon={ChartNoAxesCombined} tone="purple" value={money(result.forecast)} />
    </div>
    <section className="card">
      <div className="card-head"><div><h2>Realisasi, RKAP, dan forecast</h2>
        <p>Pertumbuhan {percentage(result.growth)} · Laba terhitung {money(result.profit)}</p></div></div>
      <ResultTable headers={["Portofolio", "Realisasi", "Kontribusi (%)"]} records={result.portfolios} render={(row) => [
        portfolioNames[row.code], money(row.amount), row.amount != null && Number(result.actual) !== 0 ?
          percentage(Number(row.amount) / Number(result.actual) * 100) : "—",
      ]} />
      <ResultTable headers={["Bulan", "Realisasi", "Target", "Forecast"]} records={result.months} render={(row) => [
        month(row.period), money(row.actual), money(row.target), money(row.forecast),
      ]} />
    </section>
    <HistoricalChart financial={result} filters={filters} />
    {unmapped > 0 && <Banner>{number(unmapped)} baris IDR dalam filter belum dipetakan ke jenis akun dan portofolio.</Banner>}
    <section className="card">
      <div className="card-head"><div><h2>Rekonsiliasi sumber</h2><p>Mata uang ditampilkan terpisah.</p></div></div>
      <ResultTable headers={["Bulan", "Mata uang", "Baris", "Jumlah sumber", "Setelah review", "Dikeluarkan"]} records={[...parsed, ...other]} render={(row) => [
        month(row.period), row.currency, number(row.rows), number(row.source_total), number(row.retained_total), number(row.excluded),
      ]} />
    </section>
  </>;
}

function Unmapped({ filters }) {
  const [offset, setOffset] = useState(0);
  const { data, loading, error } = useRequest("/analytics/ledger-groups" + query({ ...filters, biu_only: false, offset }));
  if (error) return <Banner tone="error">{error}</Banner>;
  if (loading && !data) return <Loading />;
  return <section className="card">
    <div className="card-head"><div><h2>Akun sumber belum dipetakan</h2><p>Kelompok berdasarkan kode perkiraan, tipe transaksi, dan mata uang.</p></div></div>
    <ResultTable headers={["Kode perkiraan", "Tipe transaksi", "Mata uang", "Baris", "Nilai"]} records={data || []} render={(row) => [
      row.account_code, row.source_type, row.currency, number(row.rows), number(row.signed_total),
    ]} />
    {Boolean(offset || data?.length === 100) && <div className="table-footer">
      <button className="button secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 100))}>Sebelumnya</button>
      <button className="button secondary" disabled={data?.length !== 100} onClick={() => setOffset(offset + 100)}>Berikutnya</button>
    </div>}
  </section>;
}

function PadComparison({ filters, current, revision }) {
  const [selected, setSelected] = useState("");
  const match = { f_start_on: filters.from, f_end_on: filters.to, limit: 25 };
  const records = useRequest("/records/pad_snapshots" + query(match), revision).data?.items || [];
  const sameScope = records.filter((item) => {
    const before = item.snapshot.scope;
    return before && ["portfolio", "pic_id", "customer_id", "status"].every((key) => String(before[key] ?? "") === String(filters[key] ?? ""));
  });
  const previous = sameScope.find((item) => String(item.id) === selected)?.snapshot.months || [];
  const now = new Map(current.map((item) => [item.period, item.forecast]));
  const before = new Map(previous.map((item) => [item.period, item.forecast]));
  const months = [...new Set([...before.keys(), ...now.keys()])].sort();
  if (!sameScope.length) return null;
  return <div className="panel stack">
    <Field label="Bandingkan dengan snapshot"><select value={selected} onChange={(e) => setSelected(e.target.value)}>
      <option value="">Pilih snapshot</option>{sameScope.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
    </select></Field>
    {selected && <ResultTable headers={["Bulan", "Snapshot", "Saat ini", "Perubahan"]} records={months} render={(key) => {
      const oldValue = before.get(key);
      const currentValue = now.get(key);
      const difference = oldValue == null || currentValue == null ? null : Number(currentValue) - Number(oldValue);
      return [month(key), money(oldValue), money(currentValue), difference == null && oldValue != null ? "Tidak lagi tercatat" :
        difference == null && currentValue != null ? "Baru tercatat" : money(difference)];
    }} />}
  </div>;
}

function PadSnapshot({ filters, onClose, onDone }) {
  const [error, setError] = useState("");
  async function save(event) {
    event.preventDefault();
    const name = new FormData(event.currentTarget).get("name");
    try {
      await api("/analytics/pad/snapshot" + query(filters), { method: "POST", body: { name } });
      onDone();
    } catch (e) { setError(e.message); }
  }
  return <Dialog title="Simpan snapshot prognosa" onClose={onClose}>
    <form className="stack" onSubmit={save}>
      {error && <Banner tone="error">{error}</Banner>}
      <Field label="Nama snapshot" required><input name="name" required maxLength={255} /></Field>
      <p className="muted">{date(filters.from)} – {date(filters.to)}</p>
      <button className="button primary">Simpan snapshot</button>
    </form>
  </Dialog>;
}

export function FinancePage(props) {
  const { route, item, meta, user } = props;
  const isRevenue = route.page === "revenue";
  const [filters, setFilters] = useState(() => initial(route));
  const [basis, setBasis] = useState("official");
  const [snapshot, setSnapshot] = useState(false);
  const [revision, setRevision] = useState(0);
  const [show, setShow] = useState(!route.filters.tab);
  const update = () => setRevision((v) => v + 1);
  const data = useRequest(show ? "/analytics/" + (isRevenue ? "revenue" : "pad") + query({ ...filters, basis: isRevenue ? basis : "" }) : null, revision);
  return <div className="page-stack">
    <Heading title={item[1]} subtitle={item[4]}>
      {!isRevenue && <button className="button primary" onClick={() => setSnapshot(true)}>Simpan snapshot</button>}
      <Download href={"/export/report" + query(filters)}>Ekspor laporan</Download>
    </Heading>
    <ScopeFilters filters={filters} onChange={setFilters} financial={isRevenue} />
    <div className="button-row">
      <button className="button secondary" onClick={() => setShow(!show)}>{show ? "Sembunyikan ringkasan" : "Tampilkan ringkasan"}</button>
      {show && isRevenue && <label className="control"><span className="sr-only">Basis realisasi</span>
        <select value={basis} onChange={(e) => setBasis(e.target.value)}><option value="official">Jurnal resmi</option>
          <option value="historical">Transaksi sumber terpetakan</option></select></label>}
    </div>
    {data.error && <Banner tone="error">{data.error}</Banner>}
    {data.loading && !data.data && <Loading />}
    {!isRevenue && meta.resources.revenue_ledger && <a className="text-link"
      href={link("pad", { tab: "revenue_ledger", from: filters.from, to: filters.to, portfolio: filters.portfolio })}>Lihat ledger PAD BIU</a>}
    {show && data.data && (isRevenue ? <RevenueOverview result={data.data} filters={filters} /> : <section className="card">
      <div className="card-head"><div><h2>Prognosa bulanan</h2><p>Terbuka {money(data.data.forecast)} · Aktual disetujui {money(data.data.actual)}</p></div></div>
      <ResultTable headers={["Bulan", "Prognosa", "Aktual", "Detail"]} records={data.data.months} render={(row) => [
        month(row.period), money(row.forecast), money(row.actual),
        <a href={link("pad", monthRange(row.period))} className="text-link">Daftar PAD <ArrowRight size={14} /></a>,
      ]} />
      <PadComparison filters={filters} current={data.data.months} revision={revision} />
    </section>)}
    {isRevenue && route.filters.tab === "account_mappings" && <Unmapped key={query(filters)} filters={filters} />}
    {isRevenue ? <ModuleTabs {...props} onChange={update} /> :
      <ResourcePanel key={revision} name="pad_snapshots" route={route} meta={meta} user={user} />}
    {snapshot && <PadSnapshot filters={filters} onClose={() => setSnapshot(false)} onDone={() => { setSnapshot(false); update(); }} />}
  </div>;
}

export function ReportsPage({ route, meta, user, item }) {
  const [filters, setFilters] = useState(() => initial(route));
  const request = useRequest("/analytics/dashboard" + query(filters));
  return <div className="page-stack">
    <Heading title={item[1]} subtitle={item[4]}><Download href={"/export/report" + query(filters)}>Unduh laporan Excel</Download></Heading>
    <ScopeFilters filters={filters} onChange={setFilters} financial={Boolean(meta.resources.revenue_ledger)} />
    {request.error ? <Banner tone="error">{request.error}</Banner> : !request.data ? <Loading /> :
      <DashboardMetrics data={request.data} filters={filters} meta={meta} />}
  </div>;
}

function Heatmap({ result }) {
  const days = result.people[0]?.days || [];
  return <section className="card heatmap">
    <div className="card-head"><div><h2>Heatmap beban kerja</h2><p>Jam aktual disetujui / kapasitas harian. Arahkan kursor untuk jam rencana.</p></div></div>
    {!result.calendar_complete && <div className="panel"><Banner>Kalender kerja belum lengkap. Kapasitas pada tanggal yang belum dikonfigurasi ditampilkan sebagai kosong.</Banner></div>}
    {!days.length ? <Empty title="Belum ada penugasan pada periode">Pilih personel atau tambahkan penugasan yang disetujui.</Empty> :
      <ResultTable headers={["Personel", ...days.map((cell) => date(cell.day))]} records={result.people} render={(row) => [
        <div key={row.id}><strong>{row.name}</strong>{row.fte.map((metric) => <small className="subline" key={metric.month}>{month(metric.month.slice(0, 7))} · FTE {number(metric.fte)}</small>)}</div>,
        ...row.days.map((cell) => {
          const utilization = cell.utilization;
          return <span key={cell.day} className={"heat-cell " + (cell.overload ? "overload" : cell.actual != null ? "allocated" : "")}
            title={"Rencana " + number(cell.planned) + " jam · Aktual " + number(cell.actual) + " jam · Kapasitas " + number(cell.capacity) + " jam · Sisa dari rencana " + number(cell.remaining) + " jam · Utilisasi " + percentage(utilization)}>
            {number(cell.actual)} / {number(cell.capacity)}
          </span>;
        }),
      ]} />}
  </section>;
}

function WorkloadHoursFilter({ filters, onApply }) {
  const [draft, setDraft] = useState(filters);
  const change = (field, value) => setDraft(previous => ({ ...previous, [field]: value }));
  return <form className="card panel stack" onSubmit={event => {
    event.preventDefault();
    onApply({ ...draft, portfolio: (draft.portfolio || "").trim().toUpperCase(), person_name: (draft.person_name || "").trim() });
  }} aria-label="Filter jam kerja">
    <div className="field-grid personnel-filters">
      <Field label="Dari"><input type="date" value={draft.from || ""} onChange={e => change("from", e.target.value)} /></Field>
      <Field label="Sampai"><input type="date" value={draft.to || ""} onChange={e => change("to", e.target.value)} /></Field>
      <Field label="Portofolio"><input type="text" placeholder="Mis. PIK" maxLength={4}
        value={draft.portfolio || ""} onChange={e => change("portfolio", e.target.value)} /></Field>
      <Field label="Nama personel"><input type="search" placeholder="Ketik nama pegawai" maxLength={120}
        value={draft.person_name || ""} onChange={e => change("person_name", e.target.value)} /></Field>
    </div>
    <button type="submit" className="button primary">Terapkan</button>
  </form>;
}

export function WorkloadPage(props) {
  const { route, item, meta } = props;
  const [revision, setRevision] = useState(0);
  const panels = {
    ...(meta.resources.fte_observations ? {
      personnel_workload: <FteWorkload key={(route.filters.q || "") + "|" + (route.filters.month || "")}
        initialName={route.filters.q} initialMonth={route.filters.month} revision={revision} />,
    } : {}),
    ...(meta.resources.assignments ? {
      staff_assignments: <PersonnelWorkload key={route.filters.person || "all"} initialPerson={route.filters.person} />,
    } : {}),
  };
  const tabs = tabsFor.workload.filter(([name]) => meta.resources[name] || panels[name]);
  const activeTab = tabs.find(([name]) => name === route.filters.tab) || tabs[0];
  const showingHours = Boolean(activeTab) && !["fte_observations", "personnel_workload", "staff_assignments"].includes(activeTab[0]);
  const startMonth = today().slice(0, 7);
  const [filters, setFilters] = useState(() => ({ ...monthRange(startMonth), portfolio: route.filters.portfolio || "" }));
  const result = useRequest(showingHours ? "/analytics/workload" + query(filters) : null, revision);
  return <div className="page-stack">
    <Heading title={item[1]} subtitle={item[4]} />
    {showingHours && <>
      <WorkloadHoursFilter filters={filters} onApply={setFilters} />
      {result.error ? <Banner tone="error">{result.error}</Banner> : !result.data ? <Loading /> : <>
        <div className="stats-grid">
          <Stat label="Jam rencana" icon={CalendarDays} value={number(result.data.summary.planned)} />
          <Stat label="Jam aktual disetujui" icon={Gauge} value={number(result.data.summary.actual)} tone="teal" />
          <Stat label="Jam baseline dari workbook" icon={FileSpreadsheet} value={number(result.data.summary.reference_hours)} tone="purple" />
        </div>
        <Heatmap result={result.data} />
      </>}
    </>}
    <ModuleTabs {...props} options={tabs} panels={panels} onChange={() => setRevision((v) => v + 1)} />
  </div>;
}
