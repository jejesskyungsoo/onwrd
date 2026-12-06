import { useState } from "react";
import { ArrowRight, CalendarDays, ChartColumnIncreasing, Clock3, Search, UsersRound } from "lucide-react";
import { date, link, money, number, query, useRequest } from "./api";
import { Banner, Dialog, Empty, Field, Loading, PersonLoad, Reference, Tag } from "./ui";

export const registrationLabels = {
  draf: "Draf ERP", belum_mulai: "Open ERP, belum mulai", aktif: "Aktif berjalan",
  historis: "Progres historis belum tercatat", selesai: "Selesai", batal: "Batal",
};

export function DashboardDrafts({ filters }) {
  const [offset, setOffset] = useState(0);
  const { data, error, loading } = useRequest("/dashboard/drafts" + query({ ...filters, offset }));
  return <section className="card table-card">
    <div className="table-title"><div><h2>Monitoring pekerjaan draf</h2>
      <span>{data ? number(data.total) + " draf" : ""}</span></div></div>
    {error ? <Banner tone="error">{error}</Banner> : loading && !data ? <Loading /> :
      !data?.items.length ? <Empty title="Belum ada pekerjaan draf" /> :
        <div className="table-scroll"><table className="data-table">
          <thead><tr><th>Nomor sementara</th><th>Pelanggan</th><th>Personel</th></tr></thead>
          <tbody>{data.items.map((item) => <tr key={item.id}>
            <td><a className="text-link" href={link("orders", { id: item.id })}>{item.draft_no}</a></td>
            <td>{item.customer}</td><td>{item.people.join(", ") || "Belum ditugaskan"}</td>
          </tr>)}</tbody>
        </table></div>}
    {data?.total > 25 && <div className="table-foot"><span>{number(offset + 1)}–{number(Math.min(offset + 25, data.total))} dari {number(data.total)}</span>
      <div className="button-row">
        <button className="button secondary" disabled={!offset} onClick={() => setOffset(offset - 25)}>Sebelumnya</button>
        <button className="button secondary" disabled={offset + 25 >= data.total} onClick={() => setOffset(offset + 25)}>Berikutnya</button>
      </div>
    </div>}
  </section>;
}

export function TkdnTargets({ timing }) {
  if (!timing) return null;
  return <section className="related">
    <h3>Tenggat TKDN</h3>
    <dl className="record-detail">
      <div><dt>Rencana survei akhir</dt><dd>{date(timing.survey_end_planned_on)}</dd></div>
      <div><dt>Aktual survei akhir</dt><dd>{date(timing.survey_end_actual_on)}</dd></div>
      <div><dt>Target draf laporan · H+5 hari kerja</dt><dd>{date(timing.draft_target_on)}
        {timing.draft_target_basis && <small className="subline">{timing.draft_target_basis}</small>}</dd></div>
      <div><dt>Dokumen siap unggah</dt><dd>{date(timing.documents_ready_on)}</dd></div>
      <div><dt>Target unggah SIINas · H+5 hari kerja</dt><dd>{date(timing.upload_target_on)}</dd></div>
    </dl>
  </section>;
}

export function OrderBilling({ billing, orderId, resources }) {
  if (!billing) return null;
  return <section className="related" id="order-billing">
    <h3>Ringkasan keuangan order</h3>
    <div className="inline-summary"><Tag value={billing.ready_to_bill ? "Siap tagih" : "Menunggu tahap draf"} />
      {Number(billing.dp_received) > 0 && <Tag value="DP diterima" />}
      {billing.claim_on && <span>Klaim sertifikat {date(billing.claim_on)}</span>}</div>
    <dl className="record-detail">
      <div><dt>DP diterima</dt><dd>{money(billing.dp_received)}</dd></div>
      <div><dt>Pembayaran diterima</dt><dd>{money(billing.payments_received)}</dd></div>
      <div><dt>Sisa kontrak</dt><dd>{money(billing.contract_remaining)}</dd></div>
      <div><dt>Prognosa PAD</dt><dd>{money(billing.pad_forecast)}</dd></div>
      {billing.proforma_on && <div><dt>Proforma</dt><dd>{date(billing.proforma_on)} · {number(billing.proforma_age_days)} hari</dd></div>}
      <div><dt>Saldo piutang</dt><dd>{money(billing.receivable)}</dd></div>
      <div><dt>Saldo klaim TKDN</dt><dd>{money(billing.tkdn_claim)}</dd></div>
      <div><dt>Umur invoice</dt><dd>{billing.invoice_age_days == null ? "—" : billing.invoice_age_days + " hari · " + billing.aging_bucket}</dd></div>
    </dl>
    {billing.pads?.length > 0 && <div className="table-scroll"><table className="data-table">
      <thead><tr><th>PAD</th><th>Terbit</th><th>Umur</th><th>Tindak lanjut</th></tr></thead>
      <tbody>{billing.pads.map(pad => <tr key={pad.id}>
        <td><a className="text-link" href={link("pad", { tab: "pad", id: pad.id })}>{pad.reference}</a></td>
        <td>{date(pad.issued_on)}</td><td>{pad.age_days == null ? "—" : pad.age_days + " hari · " + pad.aging_bucket}</td>
        <td>{pad.review_required ? <Tag value="PAD perlu ditinjau" /> :
          pad.days_to_review != null ? number(pad.days_to_review) + " hari menuju 6 bulan" : "—"}</td>
      </tr>)}</tbody>
    </table></div>}
    <div className="button-row">
      {resources.pad && <a className="button secondary" href={link("order-finance", { tab: "pad", f_order_id: orderId })}>
        {resources.pad.writable ? "Edit PAD" : "Lihat PAD"}</a>}
      {resources.invoices && <a className="button secondary" href={link("invoices", { tab: "invoices", f_order_id: orderId })}>
        {resources.invoices.writable ? "Edit tagihan dan pembayaran" : "Lihat tagihan dan pembayaran"}</a>}
    </div>
  </section>;
}

function PeriodFilters({ draft, setDraft, apply, schedule = false }) {
  const update = (key, value) => setDraft(old => ({ ...old, [key]: value }));
  return <form className="card panel stack" aria-label={schedule ? "Filter jadwal personel" : "Filter workload aktual"}
    onSubmit={event => { event.preventDefault(); apply(draft); }}>
    <div className="field-grid personnel-filters">
      <Field label="Dari"><input type="date" value={draft.from || ""} onChange={e => update("from", e.target.value)} /></Field>
      <Field label="Sampai"><input type="date" value={draft.to || ""} onChange={e => update("to", e.target.value)} /></Field>
      {schedule ? <Field label="Personel"><Reference resource="assignments" field="employee_id"
        ariaLabel="Cari personel jadwal" value={draft.person} onChange={value => update("person", value)} /></Field> :
        <Field label="Nama personel"><input type="search" value={draft.q || ""} maxLength={120}
          placeholder="Ketik nama pegawai" onChange={e => update("q", e.target.value)} /></Field>}
    </div>
    {!schedule && <details className="advanced-workload" open={["unit_name", "portfolio_code", "status"].some(field => draft[field]) || undefined}>
      <summary>Filter lanjutan</summary>
      <div className="field-grid personnel-filters">
        {[
            ["unit_name", "Unit", "Mis. UP Kudus"],
            ["portfolio_code", "Portofolio", "Mis. PIK"],
            ["service_name", "Layanan", "Ketik nama layanan"],
            ["work_name", "Jenis pekerjaan", "Ketik jenis pekerjaan"],
            ["product_name", "Produk", "Ketik nama produk"],
            ["status", "Status", "Baru, berjalan, selesai, atau batal"],
          ].map(([field, label, placeholder]) => <Field key={field} label={label}>
            <input type="search" value={draft[field] || ""} placeholder={placeholder}
              maxLength={field === "portfolio_code" ? 12 : field === "status" ? 30 : 120}
              onChange={e => update(field, e.target.value)} />
          </Field>)}
      </div>
    </details>}
    <button className="button primary" type="submit"><Search size={16} /> Terapkan</button>
  </form>;
}

export function ActualWorkload({ initial = {}, revision = 0 }) {
  const [draft, setDraft] = useState(() => ({ from: initial.from, to: initial.to, q: initial.q,
    unit_name: initial.unit_name, portfolio_code: initial.portfolio_code, status: initial.status,
  }));
  const [filters, setFilters] = useState(draft);
  const [person, setPerson] = useState(initial.person || "");
  const [offset, setOffset] = useState(0);
  const pageSize = 12;
  const list = useRequest("/personnel/actual-workload" + query({ ...filters, biu_staff: true }), revision);
  const detail = useRequest(person ? "/personnel/actual-workload" + query({ ...filters, person, biu_staff: true }) : null, revision);
  const results = list.data?.people || [];
  const active = results.filter(row => row.order_count > 0);
  const recorded = results.filter(row => row.actual_hours !== null);
  const totalHours = recorded.length ? recorded.reduce((sum, row) => sum + Number(row.actual_hours), 0) : null;
  const selected = results.find(row => String(row.id) === String(person));
  const chartRows = recorded.filter(row => row.actual_fte !== null).slice(0, 8);
  const maxFte = Math.max(1, ...chartRows.map(row => Number(row.actual_fte)));
  return <div className="page-stack">
    <PeriodFilters draft={draft} setDraft={setDraft} apply={values => { setFilters(values); setPerson(""); setOffset(0); }} />
    {list.error ? <Banner tone="error">{list.error}</Banner> : !list.data ? <Loading /> : <>
      <div className="stats-grid">
        {[
          [UsersRound, "Personel dengan pekerjaan", active.length, "blue"],
          [Clock3, "Jam aktual disetujui", totalHours, "purple"],
          [CalendarDays, "Hari kerja dalam periode", list.data.workdays, "blue"],
          [ChartColumnIncreasing, "FTE aktual tim", totalHours !== null && list.data.standard_hours
            ? totalHours / list.data.standard_hours : null, "teal"],
        ].map(([Icon, label, value, tone]) => <div className="card stat" data-tone={tone} key={label}>
          <div className="stat-top"><span>{label}</span><i className="metric-icon"><Icon size={18} /></i></div>
          <strong className="stat-value">{number(value)}</strong>
          <span className="stat-foot">{date(list.data.from)} – {date(list.data.to)}</span>
        </div>)}
      </div>
      {list.data.workdays == null && <Banner>Lengkapi kalender kerja untuk menghitung FTE pada periode ini.</Banner>}
      {chartRows.length > 0 && <section className="card workload-distribution">
        <div className="card-head"><div><h2>Distribusi FTE aktual</h2><p>Pilih personel untuk melihat order dan jam yang tercatat.</p></div></div>
        <ul>
          {chartRows.map(row => <li key={row.id}><button type="button" onClick={() => setPerson(row.id)}>
            <span>{row.name}</span>
            <span className="workload-track" aria-hidden="true"><i style={{ width: Number(row.actual_fte) / maxFte * 100 + "%" }} /></span>
            <strong>{number(row.actual_fte)} FTE</strong>
          </button></li>)}
        </ul>
      </section>}
      <section className="stack">
        <div className="section-heading"><div><h2>FTE aktual dan pekerjaan personel</h2>
          <p className="muted">{number(list.data.standard_hours)} jam standar per personel · {date(list.data.from)} – {date(list.data.to)}</p></div></div>
        {!results.length ? <Empty title="Personel tidak ditemukan" /> :
          <div className="person-cards">
            {results.slice(offset, offset + pageSize).map(row => {
              const remaining = row.actual_hours == null || list.data.standard_hours == null ? null :
                Math.max(0, Number(list.data.standard_hours) - Number(row.actual_hours));
              return <article className="card person-card" key={row.id}>
                <div className="person-card-head">
                  <span className="person-initials" aria-hidden="true">{row.name.trim().split(/\s+/).slice(0, 2).map(word => word[0]).join("").toUpperCase()}</span>
                  <div><h3>{row.name}</h3>
                    {(row.position || row.service_area) && <p className="muted">{[row.position, row.service_area].filter(Boolean).join(" · ")}</p>}
                    <small>{row.incomplete_orders ? number(row.incomplete_orders) + " pekerjaan dengan jam belum lengkap" :
                    row.order_count ? "Jam aktual tercatat" : "Belum ada pekerjaan tercatat"}</small></div>
                </div>
                <PersonLoad ratio={row.actual_fte} />
                <dl className="person-metrics">
                  <div><dt>Pekerjaan</dt><dd>{number(row.order_count)}</dd></div>
                  <div><dt>Jam aktual</dt><dd>{number(row.actual_hours)}</dd></div>
                  <div className="person-metric-fte"><dt>FTE aktual</dt><dd>{number(row.actual_fte)}</dd></div>
                  <div><dt>Sisa jam</dt><dd>{number(remaining)}</dd></div>
                </dl>
                <button className="text-link" type="button" aria-label={"Rincian pekerjaan " + row.name} onClick={() => setPerson(row.id)}>
                  Lihat rincian pekerjaan <ArrowRight size={15} />
                </button>
              </article>;
            })}
          </div>}
        {results.length > pageSize && <div className="table-footer">
          <span>{number(offset + 1)}–{number(Math.min(offset + pageSize, results.length))} dari {number(results.length)} personel</span>
          <div className="button-row">
            <button className="button secondary" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - pageSize))}>Sebelumnya</button>
            <button className="button secondary" disabled={offset + pageSize >= results.length} onClick={() => setOffset(offset + pageSize)}>Berikutnya</button>
          </div>
        </div>}
      </section>
    </>}
    {person && <Dialog title={"Pekerjaan " + (selected?.name || "personel")}
      subtitle={list.data && date(list.data.from) + " – " + date(list.data.to)} wide onClose={() => setPerson("")}>
      {detail.error ? <Banner tone="error">{detail.error}</Banner> : detail.loading && !detail.data ? <Loading /> :
        !detail.data?.orders.length ? <Empty title="Belum ada pekerjaan yang tercatat" /> :
          <div className="table-scroll"><table className="data-table">
            <thead><tr><th>Order</th><th>Pekerjaan</th><th>Jam aktual</th><th>Status</th></tr></thead>
            <tbody>{detail.data.orders.map(row => <tr key={row.order_id}>
              <td><a className="text-link" href={link("orders", { id: row.order_id })}>{row.order_number}</a></td>
              <td>{row.title}</td><td>{row.hours == null ? "Belum tercatat" : number(row.hours)}</td>
              <td><Tag value={row.status} /></td>
            </tr>)}</tbody>
          </table></div>}
    </Dialog>}
  </div>;
}

const dayLabel = new Intl.DateTimeFormat("id-ID", { day: "numeric", month: "long", timeZone: "UTC" });
const monthLabel = new Intl.DateTimeFormat("id-ID", { month: "long", year: "numeric", timeZone: "UTC" });
const weekdayNames = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"];
const oneDay = 86400000;
const utcDay = value => new Date(value + "T00:00:00Z");
const isoDay = value => value.toISOString().slice(0, 10);

function CalendarEvent({ row }) {
  return <a href={link("orders", { id: row.order_id })} className="calendar-event"
    style={{ "--person-hue": row.employee_id * 137.508 % 360 }} title={row.name + " · " + row.order_number + " · " + row.kind}>
    <strong>{row.name}</strong><small>{row.kind} · {row.order_number}</small>
  </a>;
}

function WorkCalendar({ from, to, events }) {
  const days = [];
  for (let day = utcDay(from); isoDay(day) <= to; day = new Date(day.getTime() + oneDay)) days.push(day);
  const months = new Map();
  for (const day of days) {
    const key = isoDay(day).slice(0, 7);
    if (!months.has(key)) months.set(key, []);
    months.get(key).push(day);
  }
  const indexed = new Map(days.map(day => [isoDay(day), []]));
  for (const row of events) {
    const first = row.start_on < from ? from : row.start_on;
    const last = row.end_on > to ? to : row.end_on;
    for (let day = utcDay(first); isoDay(day) <= last; day = new Date(day.getTime() + oneDay)) {
      indexed.get(isoDay(day)).push(row);
    }
  }
  return <div className="calendar-scroll">
    {[...months.entries()].map(([key, monthDays]) => <section className="calendar-month" key={key}>
      <h3>{monthLabel.format(monthDays[0])}</h3>
      <div className="calendar-grid">
        {weekdayNames.map(name => <div className="calendar-weekday" key={name}>{name}</div>)}
        {monthDays.map((day, index) => {
          const id = isoDay(day);
          const rows = indexed.get(id);
          return <div className="calendar-day" key={id} style={index === 0 ? { gridColumnStart: (day.getUTCDay() + 6) % 7 + 1 } : undefined}>
            <time dateTime={id} aria-label={dayLabel.format(day)}>{day.getUTCDate()}</time>
            {rows.slice(0, 3).map((row, idx) => <CalendarEvent key={row.kind + "-" + row.order_id + "-" + idx} row={row} />)}
            {rows.length > 3 && <details><summary>{number(rows.length - 3)} jadwal lainnya</summary>
              {rows.slice(3).map((row, idx) => <CalendarEvent key={row.kind + "-" + row.order_id + "-" + idx} row={row} />)}</details>}
          </div>;
        })}
      </div>
    </section>)}
  </div>;
}

export function PersonnelSchedule({ initialPerson }) {
  const [draft, setDraft] = useState({ person: initialPerson || "" });
  const [filters, setFilters] = useState(draft);
  const [view, setView] = useState("calendar");
  const { data, error, loading } = useRequest("/personnel/schedule" + query(filters));
  return <div className="page-stack">
    <PeriodFilters draft={draft} setDraft={setDraft} apply={setFilters} schedule />
    <section className="card table-card">
      <div className="table-title"><div><h2>Jadwal personel</h2>
        {data && <span>{date(data.from)} – {date(data.to)}</span>}</div>
        <div className="view-switch" aria-label="Tampilan jadwal">
          <button type="button" aria-pressed={view === "calendar"} onClick={() => setView("calendar")}>Kalender</button>
          <button type="button" aria-pressed={view === "list"} onClick={() => setView("list")}>Daftar</button>
        </div>
      </div>
      {error ? <Banner tone="error">{error}</Banner> : loading && !data ? <Loading /> :
        !data?.events.length ? <Empty title="Belum ada jadwal pada periode" /> :
          view === "calendar" ? <WorkCalendar {...data} /> :
          <div className="table-scroll"><table className="data-table">
            <thead><tr><th>Personel</th><th>Jadwal</th><th>Order</th><th>Peran</th><th>Mulai</th><th>Sampai</th></tr></thead>
            <tbody>{data.events.map((row, index) => <tr key={row.kind + "-" + index}>
              <td><span className="calendar-person-dot" style={{ "--person-hue": row.employee_id * 137.508 % 360 }} />{row.name}</td>
              <td>{row.kind}</td><td><a className="text-link" href={link("orders", { id: row.order_id })}>
                {row.order_number}<ArrowRight size={13} /></a></td>
              <td>{row.role}</td><td>{date(row.start_on)}</td><td>{date(row.end_on)}</td>
            </tr>)}</tbody>
          </table></div>}
    </section>
  </div>;
}
