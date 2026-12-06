import { useEffect, useRef, useState } from "react";
import { ArrowDownToLine, ChevronDown, CircleAlert, Inbox, LoaderCircle, X } from "lucide-react";
import { api, date, money, number, query, useRequest } from "./api";
import { roleNames } from "./navigation";
import sucofindoLogo from "./assets/sucofindo.png";

export function Mark({ small = false, subtitle }) {
  return <div className={small ? "brand brand-small" : "brand"}>
    <img className="brand-logo" src={sucofindoLogo} alt="SUCOFINDO" width={3840} height={2647} />
    <span className="brand-name">ONWRD{subtitle && <small>{subtitle}</small>}</span>
  </div>;
}

export function Banner({ children, tone = "info" }) {
  return <div className={"banner banner-" + tone} role={tone === "error" ? "alert" : "status"}>
    <CircleAlert size={17} /><div>{children}</div>
  </div>;
}

export function Loading({ label = "Memuat data" }) {
  return <div className="loading" role="status"><LoaderCircle className="spin" size={18} /> {label}</div>;
}

export function Empty({ title = "Belum ada data", children }) {
  return <div className="empty"><span><Inbox size={23} /></span><strong>{title}</strong>{children && <p>{children}</p>}</div>;
}

export function Download({ href, children = "Ekspor Excel", disabled = false }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function download(event) {
    event.preventDefault();
    if (busy || disabled) return;
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api" + href);
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(typeof body?.detail === "string" ? body.detail : "File gagal diunduh. Coba lagi.");
      }
      const disposition = response.headers.get("Content-Disposition") || "";
      const encoded = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
      const filename = encoded ? decodeURIComponent(encoded) : disposition.match(/filename="([^"]+)"/i)?.[1];
      const url = URL.createObjectURL(await response.blob());
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename || "ONWRD.xlsx";
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }
  return <span className="download-control">
    <a className="button secondary" href={"/api" + href} onClick={download}
      aria-disabled={disabled || busy} download><ArrowDownToLine size={16} />{busy ? "Menyiapkan…" : children}</a>
    {error && <small role="alert" className="download-error">{error}</small>}
  </span>;
}

export function PersonLoad({ ratio }) {
  if (ratio == null) return <span className="muted">Belum tercatat</span>;
  const percent = Number(ratio) * 100;
  return <div className="person-load">
    <span className={"workload-track" + (percent > 100 ? " is-over" : "")} aria-hidden="true">
      <i style={{ width: Math.min(100, Math.max(0, percent)) + "%" }} />
    </span>
    <strong>{number(percent)}%</strong>
  </div>;
}

export function Tag({ value }) {
  const color = ["selesai", "disetujui", "aktif", "diakui", "menang", "terbit", "dalam masa berlaku", "masukkan", "Selesai", "Aktif", "Siap tagih"].includes(value)
    ? "green" : ["batal", "void", "kedaluwarsa", "kalah", "keluarkan", "dikembalikan"].includes(value)
      ? "red" : ["mendesak", "mendekati_jatuh_tempo", "PAD perlu ditinjau"].includes(value) ? "amber" : ["berjalan", "ditinjau", "diterima", "diajukan", "negosiasi", "terbuka"].includes(value) ? "blue" : "gray";
  return value ? <span className={"tag tag-" + color}>{roleNames[value] || value}</span> : "—";
}

export function formatCell(field, value, labels = {}) {
  if (value === null || value === undefined || value === "") return "—";
  if (field.name === "role") return <Tag value={value} />;
  if (field.kind === "select" || field.name === "source_status") return <Tag value={value} />;
  if (field.kind === "reference") return labels[field.name]?.[value] || "#" + value;
  if (field.kind === "money") return money(value);
  if (field.kind === "number" || field.kind === "integer") return number(value);
  if (field.kind === "date" || field.kind === "datetime") return date(value);
  if (field.kind === "boolean") return value ? "Ya" : "Tidak";
  if (field.kind === "json") return <pre className="json-value">{JSON.stringify(value, null, 2)}</pre>;
  return String(value);
}

export function Dialog({ title, subtitle, onClose, children, wide }) {
  const ref = useRef(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog.showModal();
    return () => { if (dialog.open) dialog.close(); };
  }, []);
  return <dialog ref={ref} className={wide ? "dialog dialog-wide" : "dialog"} aria-labelledby="dialog-title" onCancel={(e) => {
    e.preventDefault();
    onClose();
  }}>
    <div className="dialog-head">
      <div><h2 id="dialog-title">{title}</h2>{subtitle && <p>{subtitle}</p>}</div>
      <button type="button" className="icon-button" aria-label="Tutup" onClick={onClose}><X size={20} /></button>
    </div>
    <div className="dialog-body">{children}</div>
  </dialog>;
}

export function Reference({ resource, field, value, onChange, placeholder = "Cari dan pilih", initialLabel, disabled, filters, ariaLabel }) {
  const [term, setTerm] = useState("");
  const [open, setOpen] = useState(false);
  const [delayed, setDelayed] = useState("");
  const [focus, setFocus] = useState(-1);
  useEffect(() => {
    const id = setTimeout(() => setDelayed(term), 150);
    return () => clearTimeout(id);
  }, [term]);
  const url = "/records/" + resource + "/lookup/" + field;
  const exact = useRequest(value && !initialLabel ? url + query({ ...filters, id: value }) : null).data?.[0];
  const options = useRequest(open ? url + query({ ...filters, q: delayed }) : null);
  const list = Array.isArray(options.data) ? options.data : [];
  const label = initialLabel ?? exact?.label ?? (value ? "#" + value : "");
  const choose = (option) => { onChange(String(option.id)); setTerm(""); setOpen(false); setFocus(-1); };
  return <div className="reference">
    <div className="reference-field">
      <input
        type="text" role="combobox" aria-label={ariaLabel} aria-expanded={open} aria-autocomplete="list" autoComplete="off"
        value={open ? term : label} placeholder={placeholder} disabled={disabled}
        onFocus={() => { setOpen(true); setTerm(""); setFocus(-1); }}
        onChange={(event) => { setTerm(event.target.value); setFocus(-1); }}
        onBlur={() => setOpen(false)}
        onKeyDown={(event) => {
          if (event.key === "Escape" && open) { event.stopPropagation(); event.preventDefault(); setOpen(false); }
          if (event.key === "ArrowDown") { event.preventDefault(); setFocus((i) => Math.min(i + 1, list.length - 1)); }
          if (event.key === "ArrowUp") { event.preventDefault(); setFocus((i) => Math.max(i - 1, 0)); }
          if (event.key === "Enter" && open && list[focus]) { event.preventDefault(); choose(list[focus]); }
        }}
      />
      {value && !disabled ? <button className="clear-input" type="button" aria-label="Kosongkan pilihan" onClick={() => {
        onChange(""); setTerm(""); setOpen(false);
      }}><X size={14} /></button> : <ChevronDown size={15} />}
    </div>
    {open && <div className="reference-options" role="listbox">
      {options.loading ? <Loading label="Mencari" /> : options.error ? <span>{options.error}</span> : !list.length ? <span>Pilihan tidak ditemukan</span> :
        list.map((option, i) => <button type="button" key={option.id} role="option" aria-selected={option.id === Number(value)}
          className={focus === i ? "focused" : ""} onMouseDown={(event) => event.preventDefault()} onClick={() => choose(option)}>{option.label}</button>)}
    </div>}
  </div>;
}

export function Field({ name, label, required, children }) {
  return <label className="field" htmlFor={name}><span>{label}{required && <i aria-hidden="true"> *</i>}</span>{children}</label>;
}

export function PasswordDialog({ onClose, onSuccess }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (event) => {
    event.preventDefault();
    const body = Object.fromEntries(new FormData(event.currentTarget));
    setBusy(true); setError("");
    try {
      await api("/auth/password", { method: "POST", body });
      onSuccess();
    } catch (e) {
      setError(e.message); setBusy(false);
    }
  };
  return <Dialog title="Ganti kata sandi" onClose={onClose}><form className="stack" onSubmit={submit}>
    {error && <Banner tone="error">{error}</Banner>}
    <Field label="Kata sandi saat ini"><input type="password" name="current_password" autoComplete="current-password" required /></Field>
    <Field label="Kata sandi baru"><input type="password" name="new_password" autoComplete="new-password" required minLength={12} /></Field>
    <button className="button primary" disabled={busy}>Simpan kata sandi</button>
  </form></Dialog>;
}
