import { useState } from "react";
import { api, date, number, useRequest } from "./api";
import { DataTable } from "./continuity";
import { Banner, Loading } from "./ui";

const checkLabels = {
  draft_orders: "Draf tanpa ERP", orders_without_site: "Order ERP tanpa site", sites_unverified: "Site belum tervalidasi",
  unknown_expiry: "Sertifikat tanpa informasi masa berlaku", ledger_duplicates_pending: "Kandidat duplikasi belum ditinjau",
  worked_without_logs: "ST dikerjakan tanpa jam disetujui",
};

export function DataQuality() {
  const { data, error } = useRequest("/intelligence/data-quality");
  if (error) return <Banner tone="error">{error}</Banner>;
  if (!data) return <Loading />;
  return <section className="card panel stack">
    <h2>Kualitas dan rekonsiliasi data</h2>
    <p className="muted">Diperiksa {date(data.as_of)}. Nilai ledger menggunakan transaksi asal bertanda.</p>
    <DataTable columns={["Pemeriksaan", "Jumlah"]} rows={Object.entries(data.checks).map(([key, count]) => [checkLabels[key], number(count)])} />
    <DataTable columns={["Mata uang", "Record", "Total ledger bertanda"]}
      rows={data.source_ledger.map(row => [row.currency, number(row.rows), number(row.signed_total)])} />
  </section>;
}

export function RefreshActions({ done }) {
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function refresh() {
    setBusy(true); setError("");
    try {
      setResult(await api("/intelligence/action-center/refresh", { method: "POST" }));
      done();
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }
  return <div className="card panel stack">
    <button className="button primary" disabled={busy} onClick={refresh}>{busy ? "Memeriksa peringatan…" : "Perbarui daftar tindakan"}</button>
    {error && <Banner tone="error">{error}</Banner>}
    {result && <Banner tone="success">{number(result.created)} peringatan baru dari {number(result.candidates)} kondisi terpantau.</Banner>}
  </div>;
}
