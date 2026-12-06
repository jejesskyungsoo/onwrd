import { useState } from "react";
import { api, date, link, money, number, query, useRequest } from "./api";
import { Banner, Empty, Field, Loading, Reference, Tag } from "./ui";

export function DataTable({ columns, rows, empty = "Belum ada data" }) {
  if (!rows.length) return <Empty title={empty} />;
  return <div className="table-scroll"><table className="data-table"><thead><tr>
    {columns.map(col => <th key={col} scope="col">{col}</th>)}
  </tr></thead><tbody>{rows.map((row, index) => <tr key={index}>
    {row.map((cell, pos) => <td key={pos}>{cell ?? "—"}</td>)}
  </tr>)}</tbody></table></div>;
}

function refLink(label, page, filters) {
  return <a className="text-link" href={link(page, filters)}>{label}</a>;
}

export function CustomerRecordActions({ customer, resources }) {
  if (customer.archived) return null;
  const filter = { f_customer_id: customer.id };
  const edit = resources.customers?.writable;
  const location = resources.customer_sites;
  const legal = resources.customer_legal_documents;
  return <div className="button-row">
    {edit && <a className="text-link" href={link("order-commercial", {
      tab: "customers", id: customer.id, edit: 1,
    })}>Edit profil</a>}
    {location && <a className="text-link" href={link(location.writable ? "order-commercial" : "customers", {
      tab: "customer_sites", ...filter,
    })}>Alamat</a>}
    {legal && <a className="text-link" href={link(legal.writable ? "order-commercial" : "customers", {
      tab: "customer_legal_documents", ...filter,
    })}>File legalitas</a>}
  </div>;
}

export function CustomerProfile({ initialId, resources }) {
  const [person, setPerson] = useState(initialId || "");
  const { data, error, loading } = useRequest(person ? "/intelligence/customers/" + person + "/profile" : null);
  return <div className="page-stack">
    <div className="card panel"><Field label="Perusahaan"><Reference resource="orders" field="customer_id"
      value={person} onChange={setPerson} ariaLabel="Cari pelanggan untuk Customer 360" /></Field></div>
    {error ? <Banner tone="error">{error}</Banner> : loading ? <Loading /> : !data ? <Empty title="Pilih perusahaan" /> : <>
      <section className="card panel stack">
        <h2>{data.customer.name}</h2>
        <CustomerRecordActions customer={data.customer} resources={resources} />
        <dl className="record-detail">
          <div><dt>ID ONWRD</dt><dd>{data.customer.id}</dd></div>
          <div><dt>Sektor</dt><dd>{data.customer.sector || "Belum tercatat"}</dd></div>
          <div><dt>KBLI</dt><dd>{data.customer.kbli || "Belum tercatat"}</dd></div>
          <div><dt>Grup</dt><dd>{data.customer.group_name || "Belum tervalidasi"}</dd></div>
          <div><dt>Alamat perusahaan</dt><dd>{data.customer.location || "Belum tercatat"}</dd></div>
          {data.recognized_revenue && <div><dt>Pendapatan resmi IDR</dt><dd>{money(data.recognized_revenue.amount)}
            <small className="subline">Cut-off {date(data.recognized_revenue.cutoff)}</small></dd></div>}
        </dl>
        {data.source_revenue?.length > 0 && <DataTable columns={["Mata uang sumber", "Total ledger bertanda", "Cut-off"]}
          rows={data.source_revenue.map(row => [row.currency, number(row.amount), date(row.cutoff)])} />}
      </section>
      <section className="card panel stack"><h2>Lokasi dan layanan</h2>
        <DataTable columns={["Site", "Jenis", "Alamat", "Kabupaten/kota", "Koordinat"]}
          rows={data.sites.map(row => [refLink(row.name, "customers", { tab: "customer_sites", id: row.id }), row.kind, row.address, row.city, <Tag value={row.geo_status} />])} />
        <DataTable columns={["Jasa", "Portofolio", "Order", "Order terakhir"]}
          rows={data.services.map(row => [row.name, row.portfolio, row.orders, date(row.last_order)])} />
      </section>
      {data.contacts && <section className="card panel stack"><h2>Kontak</h2>
        <DataTable columns={["Nama", "Jabatan", "Email", "Telepon"]}
          rows={data.contacts.map(row => [row.name, row.position, row.email, row.phone])} />
      </section>}
      <section className="card panel stack"><h2>Riwayat order</h2>
        {refLink("Lihat " + number(data.order_count) + " order", "orders", { f_customer_id: person })}
        <DataTable columns={["Order", "Pekerjaan", "Jasa", "Tanggal", "Status"]}
          rows={data.orders.map(row => [refLink(row.number, "orders", { id: row.id }), row.title, row.service, date(row.received_on), <Tag value={row.status} />])} />
      </section>
      {resources.certificates && <section className="card panel stack"><h2>Sertifikat dan laporan</h2>
        <DataTable columns={["Nomor", "Jenis", "Terbit", "Berakhir", "Status"]}
          rows={data.certificates.map(row => [refLink(row.number, "certificates", { tab: "certificates", id: row.id }),
            row.result_type, date(row.issued_on), date(row.expires_on), <Tag value={row.status} />])} />
      </section>}
      {resources.prospects && <section className="card panel stack"><h2>Peluang dan tindak lanjut</h2>
        <DataTable columns={["Peluang", "Sumber", "Tahap", "Kontak terakhir", "Tindak lanjut", "Tindakan berikutnya"]}
          rows={data.opportunities.map(row => [refLink(row.title, "prospects", { id: row.id }), row.source_kind,
            <Tag value={row.status} />, date(row.last_follow_up), date(row.follow_up_on), row.next_action])} />
        <h3>Pengembangan akun</h3>
        <DataTable columns={["Rencana", "Status", "Jatuh tempo", "Tindakan berikutnya"]}
          rows={data.plans.map(row => [refLink(row.title, "customers", { tab: "account_plans", id: row.id }),
            <Tag value={row.status} />, date(row.due_on), row.next_action])} />
      </section>}
    </>}
  </div>;
}

export function RenewalCalendar({ canWrite, initialCustomer }) {
  const [draft, setDraft] = useState({ customer: initialCustomer });
  const [scope, setScope] = useState(draft);
  const [offset, setOffset] = useState(0);
  const [rev, setRev] = useState(0);
  const [actionError, setActionError] = useState("");
  const [busy, setBusy] = useState(null);
  const result = useRequest("/intelligence/certificate-calendar" + query({ ...scope, offset }), rev);
  const set = (key, value) => setDraft(previous => ({ ...previous, [key]: value }));
  async function makeRenewal(row) {
    setBusy(row.id); setActionError("");
    try {
      await api("/intelligence/certificates/" + row.id + "/renewal", { method: "POST", body: {} });
      setRev(value => value + 1);
    } catch (error) { setActionError(error.message); }
    finally { setBusy(null); }
  }
  return <div className="page-stack">
    <form className="card panel stack" aria-label="Filter jatuh tempo" onSubmit={event => { event.preventDefault(); setOffset(0); setScope(draft); }}>
      <div className="field-grid">
        <Field label="Jatuh tempo mulai"><input type="date" value={draft.from || ""} onChange={event => set("from", event.target.value)} /></Field>
        <Field label="Jatuh tempo sampai"><input type="date" value={draft.to || ""} onChange={event => set("to", event.target.value)} /></Field>
        <Field label="Pelanggan"><Reference resource="orders" field="customer_id" value={draft.customer} onChange={id => set("customer", id)} /></Field>
        <label className="control"><input type="checkbox" checked={Boolean(draft.include_undated)}
          onChange={event => set("include_undated", event.target.checked)} /> Sertakan masa berlaku tanpa tanggal</label>
      </div>
      <button className="button primary">Terapkan</button>
    </form>
    {actionError && <Banner tone="error">{actionError}</Banner>}
    {result.error ? <Banner tone="error">{result.error}</Banner> : !result.data ? <Loading /> : <section className="card table-card">
      <div className="table-title"><div><h2>Kalender pembaruan sertifikat</h2><span>{date(result.data.from)} – {date(result.data.to)} · {number(result.data.total)} sertifikat</span></div></div>
      <DataTable columns={["Sertifikat", "Pelanggan", "Jatuh tempo", "Hari tersisa", "Status", "Peluang"]}
        rows={result.data.items.map(row => [
          refLink(row.number, "certificates", { tab: "certificates", id: row.id }),
          refLink(row.customer, "customers", { tab: "customer_360", id: row.customer_id }), date(row.expires_on),
          number(row.days_to_expiry), <Tag value={row.status} />,
          row.opportunity_id ? refLink("Buka peluang", "prospects", { id: row.opportunity_id }) :
            canWrite && row.expires_on && row.status !== "dicabut" ? <button className="button secondary" type="button"
              disabled={busy !== null} onClick={() => makeRenewal(row)}>Buat peluang renewal</button> : null,
        ])} />
      {result.data.total > 50 && <footer className="table-footer">
        <button className="button secondary" disabled={!offset} onClick={() => setOffset(offset - 50)}>Sebelumnya</button>
        <button className="button secondary" disabled={offset + 50 >= result.data.total} onClick={() => setOffset(offset + 50)}>Berikutnya</button>
      </footer>}
    </section>}
  </div>;
}

export function IdentityReview() {
  const { data, error, loading } = useRequest("/intelligence/customer-duplicates");
  if (error) return <Banner tone="error">{error}</Banner>;
  if (loading) return <Loading />;
  return <section className="card panel stack">
    <h2>Kandidat identitas serupa</h2>
    <p className="muted">Bandingkan ID pelanggan dan bukti resmi. Catat hasil melalui register review identitas.</p>
    <DataTable columns={["Pelanggan pertama", "Pembanding", "Review"]}
      rows={(data || []).map(row => [row.first.name, row.candidate.name,
        refLink("Tinjau", "customers", { tab: "customer_identity_reviews", f_customer_id: row.first.id, f_candidate_id: row.candidate.id })])} />
  </section>;
}
