import { useEffect, useState } from "react";

export function query(values) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values || {})) {
    if (value !== null && value !== undefined && value !== "") params.set(key, value);
  }
  const search = params.toString();
  return search ? "?" + search : "";
}

export async function api(path, { method = "GET", body, signal } = {}) {
  const upload = body instanceof FormData;
  const response = await fetch("/api" + path, {
    method, signal, credentials: "same-origin",
    headers: body && !upload ? { "Content-Type": "application/json" } : undefined,
    body: body ? (upload ? body : JSON.stringify(body)) : undefined,
  });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const info = data?.detail;
    const error = new Error(typeof info === "string" ? info : "Permintaan gagal. Periksa input dan coba kembali.");
    error.status = response.status;
    throw error;
  }
  return response.status === 204 ? null : response.json();
}

export function useRequest(path, revision = 0) {
  const [state, setState] = useState({ path, data: null, error: "", loading: Boolean(path) });
  useEffect(() => {
    if (path === null) {
      setState({ path, data: null, error: "", loading: false });
      return;
    }
    const controller = new AbortController();
    setState((old) => ({ path, data: old.path === path ? old.data : null, error: "", loading: true }));
    api(path, { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setState({ path, data, error: "", loading: false }); })
      .catch((error) => {
        if (!controller.signal.aborted && error.name !== "AbortError") setState({ path, data: null, error: error.message, loading: false });
      });
    return () => controller.abort();
  }, [path, revision]);
  return state.path === path ? state : { data: null, error: "", loading: Boolean(path) };
}

export function link(page, values) {
  return "#/" + page + query(values);
}

export function position() {
  const [page, search] = window.location.hash.replace(/^#\/?/, "").split("?");
  const filters = Object.fromEntries(new URLSearchParams(search || ""));
  const tabAliases = {
    personnel: { competencies: "competency", training_records: "competency" },
    master: { calendar_days: "standards", fte_parameters: "standards", workload_policy: "standards" },
    users: { audit_events: "audit" },
    imports: { import_runs: "audit", import_rows: "audit", data_quality: "audit" },
  };
  return { page: tabAliases[page]?.[filters.tab] || page || "dashboard", filters };
}

const numerals = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 2 });
const currency = new Intl.NumberFormat("id-ID", { style: "currency", currency: "IDR", maximumFractionDigits: 0 });
const dates = new Intl.DateTimeFormat("id-ID", { day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Jakarta" });
const represented = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Jakarta" });

export const number = (value) => value === null || value === undefined ? "—" : numerals.format(Number(value));
export const money = (value) => value === null || value === undefined ? "—" : currency.format(Number(value));
export const percentage = (value) => value === null || value === undefined ? "—" : number(value) + "%";
export const date = (value) => value ? dates.format(new Date(value.length === 10 ? value + "T00:00:00+07:00" : value)) : "—";
export const today = () => represented.format(new Date());
export const month = (value) => value ? new Intl.DateTimeFormat("id-ID", {
  month: "short", year: "2-digit", timeZone: "Asia/Jakarta",
}).format(new Date(value + "-01T00:00:00+07:00")) : "—";
