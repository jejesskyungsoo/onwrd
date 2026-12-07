import { useState } from "react";
import { ArrowUpRight, CalendarDays, Clock3, FileSpreadsheet, Link2, RotateCcw, Search, UsersRound } from "lucide-react";
import { date, link, month, number, query, useRequest } from "./api";
import { Banner, Empty, Field, Loading } from "./ui";

const longMonth = new Intl.DateTimeFormat("id-ID", { month: "long", year: "numeric", timeZone: "Asia/Jakarta" });
const periodName = value => value ? longMonth.format(new Date(value + "T00:00:00+07:00")) : "Periode belum tersedia";

export function PersonnelFteHistory({ personId, revision, canOpenOrders }) {
  const limit = 10;
  const [offset, setOffset] = useState(0);
  const { data, loading, error } = useRequest("/analytics/personnel-fte/history/" + personId + query({ limit, offset }), revision);
  return <section className="related stack">
    <h3>Riwayat pekerjaan FTE TKDN</h3>
    {error && <Banner tone="error">{error}</Banner>}
    {loading && !data ? <Loading /> : data && !data.total ? <Empty title="Belum ada riwayat FTE workbook" /> : data && <>
      <div className="inline-summary">
        <span>Order tercatat <strong>{number(data.orders)}</strong></span>
        {data.without_erp > 0 && <span>Baris tanpa nomor order <strong>{number(data.without_erp)}</strong></span>}
        {data.workbook_hours != null && <span>Jam workbook <strong>{number(data.workbook_hours)}</strong></span>}
      </div>
      <div className="table-scroll"><table className="data-table">
        <thead><tr>{["No. order", "Pelanggan", "Pekerjaan", "Periode FTE", "Perkiraan tanggal penugasan", "No. surat sumber"].map(title =>
          <th key={title} scope="col">{title}</th>)}</tr></thead>
        <tbody>{data.items.map((row, i) => <tr key={row.erp_no ?? i}>
          <td>{row.order_id && canOpenOrders ? <a className="text-link" href={link("orders", { id: row.order_id })}>{row.erp_no}</a> : row.erp_no}</td>
          <td>{row.customer}</td><td>{row.work}</td>
          <td>{row.periods.map(period => month(period.slice(0, 7))).join(", ")}</td>
          <td>{row.assigned_on && date(row.assigned_on)}</td><td>{row.letter_no}</td>
        </tr>)}</tbody>
      </table></div>
      {data.total > limit && <footer className="table-footer">
        <span>{number(offset + 1)}–{number(Math.min(offset + limit, data.total))} dari {number(data.total)}</span>
        <div className="button-row">
          <button type="button" className="button secondary" disabled={loading || offset === 0}
            onClick={() => setOffset(offset - limit)}>Sebelumnya</button>
          <button type="button" className="button secondary" disabled={loading || offset + limit >= data.total}
            onClick={() => setOffset(offset + limit)}>Berikutnya</button>
        </div>
      </footer>}
      <a className="text-link" href={link("workload", { tab: "fte_observations", f_employee_id: personId })}>Lihat baris workbook FTE</a>
    </>}
  </section>;
}

function FteMetric({ icon: Icon, title, value, detail, tone }) {
  return <div className="card fte-metric">
    <span className={"metric-icon " + (tone ? "metric-" + tone : "")}><Icon size={18} aria-hidden="true" /></span>
    <div><span className="fte-metric-label">{title}</span><strong>{value}</strong><small>{detail}</small></div>
  </div>;
}

function FteLegend({ staff }) {
  return <div className="fte-legend" aria-label="Legenda FTE">
    {staff ? <span><i className="fte-estimated" />FTE workbook</span> :
      <><span><i className="fte-actual" />Aktual</span><span><i className="fte-estimated" />Estimasi</span></>}
  </div>;
}

function FteSegments({ actual, estimated, maximum }) {
  return <>
    {Number(actual) > 0 && <i className="fte-actual" style={{ "--amount": Number(actual) / maximum * 100 + "%" }} />}
    {Number(estimated) > 0 && <i className="fte-estimated" style={{ "--amount": Number(estimated) / maximum * 100 + "%" }} />}
  </>;
}

function FteTrend({ periods, selected, onSelect, staff }) {
  const visible = periods.slice(-12);
  const maximum = Math.max(1, ...visible.map(row => Number(row.fte)));
  return <section className="card fte-chart-card fte-trend-card">
    <div className="card-head"><div><h3>Tren FTE bulanan</h3><p>Pilih bulan pada grafik untuk melihat rinciannya.</p></div><FteLegend staff={staff} /></div>
    {visible.length ? <div className="fte-trend-scroll">
      <div className="fte-trend" style={{ "--periods": visible.length }}>
        {visible.map(row => {
          const short = month(row.month.slice(0, 7));
          return <button type="button" key={row.month} aria-pressed={row.month === selected}
            aria-label={periodName(row.month) + ", " + (row.fte === null ? "tanpa nilai FTE" : number(row.fte) + " FTE")}
            className="fte-trend-column" onClick={() => onSelect(row.month.slice(0, 7))}>
            <span className="fte-trend-plot" aria-hidden="true">
              <FteSegments actual={row.actual_fte} estimated={row.workbook_fte ?? row.estimated_fte} maximum={maximum} />
              <span className="fte-column-value" style={{ "--amount": Number(row.fte) / maximum * 100 + "%" }}>{number(row.fte)}</span>
            </span>
            <span className="fte-trend-label" aria-hidden="true">{short}</span>
          </button>;
        })}
      </div>
    </div> : <Empty title="Belum ada periode yang cocok" />}
  </section>;
}

function FteDistribution({ people }) {
  const visible = people.filter(row => row.fte !== null).slice(0, 7);
  const maximum = Math.max(1, ...visible.map(row => Number(row.fte)));
  return <section className="card fte-chart-card fte-ranking-card">
    <div className="card-head"><div><h3>Beban per nama</h3><p>{visible.length ? number(visible.length) + " nilai FTE tertinggi" : "FTE pada periode yang dipilih"}</p></div></div>
    {visible.length ? <ol className="fte-ranking">
      {visible.map(row => <li key={row.employee_id ?? "source-" + row.source_name}>
        <div><strong title={row.name}>{row.name}</strong><span>{number(row.fte)} FTE</span></div>
        <span className="fte-ranking-track" aria-hidden="true">
          <FteSegments actual={row.actual_fte} estimated={row.workbook_fte ?? row.estimated_fte} maximum={maximum} />
          <i className="fte-capacity-guide" style={{ left: 100 / maximum + "%" }} />
        </span>
        {row.employee_id === null && <small>Nama workbook · perlu verifikasi</small>}
      </li>)}
    </ol> : <Empty title="Belum ada FTE terhitung" />}
  </section>;
}

function sourceLink(row, period) {
  const [year, monthNumber] = period.split("-").map(Number);
  const lastDay = new Date(Date.UTC(year, monthNumber, 0)).getUTCDate();
  return link("workload", {
    tab: "fte_observations", from: period, to: period.slice(0, 7) + "-" + lastDay,
    ...(row.employee_id === null ? { f_source_person: row.source_name } : { f_employee_id: row.employee_id }),
  });
}

function FteTable({ people, selected, staff }) {
  const columns = staff ? ["Personel", "Jabatan", "Portofolio", "Jenis jasa", "Order bulan ini", "Total order sumber",
    "Jam workbook", "FTE workbook", "Baris sumber"] :
    ["Personel", "Identitas", "Hari-orang", "FTE aktual", "FTE estimasi", "Total FTE", "Baris sumber"];
  return <section className="card table-card">
    <div className="table-title"><div><h3>FTE per personel</h3><span>{number(people.length)} nama pada {periodName(selected)}</span></div></div>
    {!people.length ? <Empty title="Tidak ada catatan pada periode ini">Coba bulan atau nama lain.</Empty> :
      <div className="table-scroll"><table className="data-table fte-people">
        <thead><tr>{columns.map(label =>
          <th key={label} scope="col">{label}</th>)}</tr></thead>
        <tbody>{people.map(row => <tr key={row.employee_id ?? "source-" + row.source_name}>
          <td className="table-lead">{row.name}</td>
          {staff ? <>
            <td>{row.position || "—"}</td><td>{row.staff_portfolio || "—"}</td><td>{row.service_area || "—"}</td>
            <td>{number(row.order_count)}</td><td>{number(row.total_orders)}</td><td>{number(row.workbook_hours)}</td>
          </> : <>
            <td><span className={"tag " + (row.employee_id === null ? "fte-tag-pending" : "tag-green")}>
              {row.employee_id === null ? "Perlu verifikasi" : "Master tertaut"}</span></td>
            <td>{number(row.person_days)}</td><td>{number(row.actual_fte)}</td><td>{number(row.estimated_fte)}</td>
          </>}
          <td><strong>{number(row.fte)}</strong>
            {Number(row.fte) > 1 && <small className="subline">Di atas 1 FTE</small>}</td>
          <td><a className="text-link" href={sourceLink(row, selected)}
            aria-label={"Lihat baris sumber " + row.name}>{number(row.calculated_rows)} dari {number(row.row_count)} <ArrowUpRight size={13} /></a></td>
        </tr>)}</tbody>
      </table></div>}
  </section>;
}

export function FteWorkload({ initialName = "", initialMonth = "", revision = 0 }) {
  const [filters, setFilters] = useState({ q: initialName, month: initialMonth, position: "", portfolio: "", service_area: "" });
  const [draft, setDraft] = useState(filters);
  const [invalid, setInvalid] = useState("");
  const request = useRequest("/analytics/personnel-fte" + query(filters), revision);
  const data = request.data;
  const summary = data?.summary;
  const period = data?.month;
  const staff = data?.source.biu_staff;
  const fteBasis = [["workbook_fte", "workbook"], ["estimated_fte", "estimasi"], ["actual_fte", "aktual"]]
    .filter(([key]) => summary?.[key] !== null && summary?.[key] !== undefined)
    .map(([key, label]) => number(summary[key]) + " " + label).join(" · ");
  const shownMonth = draft.monthTouched || draft.month ? draft.month : data?.latest_month?.slice(0, 7) || "";

  function apply(event) {
    event.preventDefault();
    const value = shownMonth.trim();
    if (value && !/^\d{4}-(0[1-9]|1[0-2])$/.test(value)) {
      setInvalid("Ketik bulan dengan format YYYY-MM, misalnya 2026-10.");
      return;
    }
    setInvalid("");
    const next = { q: draft.q.trim(), month: value, position: draft.position.trim(),
      portfolio: draft.portfolio.trim(), service_area: draft.service_area.trim() };
    setFilters(next);
    setDraft(next);
  }

  function selectMonth(value) {
    setInvalid("");
    setFilters(previous => ({ ...previous, month: value }));
    setDraft(previous => ({ ...previous, month: value }));
  }

  function reset() {
    setInvalid("");
    const empty = { q: "", month: "", position: "", portfolio: "", service_area: "" };
    setFilters(empty);
    setDraft(empty);
  }

  return <div className="stack fte-board">
    <section className="fte-hero" aria-label="Ringkasan FTE BIU">
      <div className="fte-hero-caption">
        <span className="fte-scope"><span className="fte-scope-dot" aria-hidden="true" />PIK · TKDN</span>
        <h2>FTE Personel BIU</h2>
        <p>{period ? periodName(period) : "Workload bulanan dari workbook konsolidasi"}</p>
      </div>
      <div className="fte-hero-number">
        <span>Total FTE workbook</span>
        <strong>{number(summary?.fte)} <small>FTE</small></strong>
        <div>{fteBasis || "Belum ada FTE terhitung"}</div>
      </div>
    </section>
    <section className="card fte-filter-card">
      <form className={staff ? "fte-filter fte-filter-staff" : "fte-filter"} onSubmit={apply} aria-label="Filter workload FTE">
        <Field label="Nama personel"><div className="fte-text-input"><Search size={17} aria-hidden="true" />
          <input type="search" maxLength={120} placeholder="Ketik nama pegawai" value={draft.q}
            onChange={event => setDraft(previous => ({ ...previous, q: event.target.value }))} /></div></Field>
        <Field label="Bulan"><div className="fte-text-input"><CalendarDays size={17} aria-hidden="true" />
          <input name="fteMonth" type="text" inputMode="text" placeholder={data?.latest_month?.slice(0, 7) || "YYYY-MM"}
            maxLength={7} value={shownMonth || ""} onChange={event => setDraft(previous => ({ ...previous, month: event.target.value, monthTouched: true }))} /></div></Field>
        {staff && [["position", "Jabatan"], ["portfolio", "Portofolio SDM"], ["service_area", "Jenis jasa"]].map(([field, name]) =>
          <Field key={field} label={name}><input type="text" maxLength={120} value={draft[field]}
            onChange={event => setDraft(previous => ({ ...previous, [field]: event.target.value }))} /></Field>)}
        <div className="fte-filter-actions">
          <button className="button primary" type="submit">Terapkan</button>
          <button className="button secondary" type="button" onClick={reset}><RotateCcw size={15} />Atur ulang</button>
        </div>
      </form>
      {invalid && <div className="fte-filter-message"><Banner tone="error">{invalid}</Banner></div>}
    </section>
    {request.error ? <Banner tone="error">{request.error}</Banner> : !data ? <Loading label="Menghitung FTE personel" /> : <>
      <div className="fte-metrics">
        <FteMetric icon={UsersRound} title="Pegawai tertaut" value={number(summary.linked_people)}
          detail={number(summary.linked_fte) + " FTE dari master pegawai"} tone="teal" />
        <FteMetric icon={Clock3} title={staff ? "Jam workbook" : "Hari-orang terhitung"}
          value={number(staff ? summary.workbook_hours : summary.person_days)}
          detail={number(summary.calculated_rows) + " baris dengan nilai FTE"} />
        <FteMetric icon={CalendarDays} title="Kapasitas 1 FTE" value={number(summary.effective_days)}
          detail={staff ? "Hari standar pada workbook" : "Hari efektif bulan terpilih"} tone="purple" />
        <FteMetric icon={Link2} title={staff ? "Order unik per pegawai" : "Baris perlu verifikasi"}
          value={number(staff ? summary.order_count : summary.unlinked_rows)}
          detail={staff ? number(data.source.order_count) + " order per pegawai pada seluruh bulan" :
            number(summary.unlinked_fte) + " FTE pada nama sumber"} tone="orange" />
      </div>
      <div className="fte-charts">
        <FteTrend periods={data.months} selected={period} onSelect={selectMonth} staff={staff} />
        <FteDistribution people={data.people} />
      </div>
      <FteTable people={data.people} selected={period} staff={staff} />
      {data.source.filename && <p className="fte-source"><FileSpreadsheet size={16} aria-hidden="true" />
        <span><strong>{data.source.filename}</strong> · {number(data.source.rows)} baris · {number(data.source.without_month)} baris tanpa bulan.
          {staff ? " FTE workbook mengikuti kapasitas pada sumber. Jam aktual yang disetujui tersedia di tab FTE Aktual." :
            " FTE = hari-orang ÷ hari efektif bulan. Cakupan pekerjaan berasal dari workbook TKDN."}</span></p>}
    </>}
  </div>;
}
