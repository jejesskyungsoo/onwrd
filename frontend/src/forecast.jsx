import { useState } from "react";
import { api, date, link, money, number, query, today, useRequest } from "./api";
import { DataTable } from "./continuity";
import { Banner, Dialog, Field, Loading } from "./ui";

function MonthPicker({ month, setMonth }) {
  return <Field label="Bulan target"><input aria-label="Bulan target forecast" type="month" value={month}
    onChange={e => { if (e.target.value) setMonth(e.target.value); }} /></Field>;
}

export function ForecastPanel({ canSave }) {
  const [month, setMonth] = useState(today().slice(0, 7));
  const [scenario, setScenario] = useState("");
  const [snapshot, setSnapshot] = useState(false);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const cases = useRequest("/records/forecast_scenarios?limit=50").data?.items || [];
  const request = useRequest("/intelligence/forecast" + query({ month: month + "-01", scenario }));
  async function save(event) {
    event.preventDefault(); setError(""); setBusy(true);
    try {
      const name = new FormData(event.currentTarget).get("name");
      const result = await api("/intelligence/forecast/snapshots", { method: "POST", body: { name, month: month + "-01", scenario: scenario || null } });
      setNote("Snapshot #" + result.id + " tersimpan."); setSnapshot(false);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }
  const data = request.data;
  return <div className="page-stack">
    <div className="card panel field-grid">
      <MonthPicker month={month} setMonth={setMonth} />
      <Field label="Skenario"><select value={scenario} onChange={e => setScenario(e.target.value)}>
        <option value="">Dasar</option>{cases.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}
      </select></Field>
    </div>
    {note && <Banner tone="success">{note}</Banner>}
    {request.error ? <Banner tone="error">{request.error}</Banner> : !data ? <Loading /> : <>
      <section className="card panel stack"><h2>Forecast bottom-up</h2>
        <p className="muted">IDR · Target {month} · Aktual sampai {date(data.as_of)}. {data.basis}.</p>
        <dl className="finance-summary">
          <div><dt>Aktual periode target</dt><dd>{money(data.actual)}</dd></div>
          <div><dt>Backlog terjadwal</dt><dd>{money(data.backlog)}</dd></div>
          <div><dt>Pipeline tertimbang</dt><dd>{money(data.pipeline)}</dd></div>
          <div><dt>Total komponen terukur</dt><dd>{money(data.bottom_up)}</dd></div>
        </dl>
        {(Object.values(data.missing).some(n => n > 0) || !data.pipeline_accessible) && <Banner>
          {number(data.missing.unknown_contract)} order tanpa nilai · {number(data.missing.backlog_without_schedule)} backlog tanpa jadwal pengakuan · {number(data.missing.pipeline_without_assumption)} peluang tanpa asumsi lengkap.
          {!data.pipeline_accessible && " Cakupan akun tidak memuat pipeline."}
        </Banner>}
        {canSave && <button className="button primary" onClick={() => setSnapshot(true)}>Simpan snapshot forecast</button>}
      </section>
      <section className="card panel stack"><h2>Benchmark statistik</h2>
        <p>{data.statistical.status || (data.statistical.model + " · " + money(data.statistical.value) + " · " +
          number(data.statistical.backtests) + " backtest satu langkah")}</p>
        <DataTable columns={["Model", "MAE (IDR)", "RMSE (IDR)", "WAPE (%)", "Bias (IDR)"]}
          rows={Object.entries(data.statistical.metrics || {}).map(([model, row]) =>
            [model, number(row.mae), number(row.rmse), number(row.wape), number(row.bias)])} />
      </section>
    </>}
    {snapshot && <Dialog title="Simpan forecast" onClose={() => setSnapshot(false)}>
      <form className="stack" onSubmit={save}>
        {error && <Banner tone="error">{error}</Banner>}
        <Field label="Nama snapshot" required><input name="name" maxLength={255} required /></Field>
        <button className="button primary" disabled={busy}>Simpan</button>
      </form>
    </Dialog>}
  </div>;
}

export function ProjectFinancePanel() {
  const [month, setMonth] = useState(today().slice(0, 7));
  const { data, error } = useRequest("/intelligence/finance-position" + query({ month: month + "-01" }));
  const rowLink = (name, id) => <a className="text-link" href={link("orders", { id })}>{name || "#" + id}</a>;
  return <div className="page-stack">
    <div className="card panel"><MonthPicker month={month} setMonth={setMonth} /></div>
    {error ? <Banner tone="error">{error}</Banner> : !data ? <Loading /> : <>
      <section className="card panel stack"><h2>Backlog order · {money(data.backlog_total)}</h2>
        <p className="muted">{number(data.backlog_count)} order ERP dengan sisa nilai · {number(data.unknown_contract)} tanpa nilai kontrak. Nilai IDR.</p>
        <DataTable columns={["ERP", "Pekerjaan", "Kontrak", "Pendapatan diakui", "Sisa", "Jadwal Finance"]}
          rows={data.backlog_items.map(row => [rowLink(row.erp_no, row.id), row.title, money(row.contract_value),
            money(row.booked), money(row.remaining), row.from_on ? date(row.from_on) + " – " + date(row.to_on) : "Belum tersedia"])} />
      </section>
      <section className="card panel stack"><h2>Kontribusi proyek</h2>
        <p className="muted">Periode {month} · IDR · Cut-off {date(data.actual_cutoff)}. Margin memerlukan pendapatan positif dan bukti kelengkapan biaya.</p>
        <DataTable columns={["ERP", "Pendapatan", "Biaya langsung", "Kontribusi langsung", "Margin langsung (%)", "Laba operasi", "Margin operasi (%)"]}
          rows={data.contributions.map(row => [rowLink(row.number, row.id), money(row.revenue), money(row.direct_cost),
            money(row.direct_contribution), number(row.direct_margin), money(row.operating_profit), number(row.operating_margin)])} />
      </section>
    </>}
  </div>;
}
