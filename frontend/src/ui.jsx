import { useEffect, useRef, useState } from "react";
import { ArrowDownToLine, ChevronDown, CircleAlert, Inbox, LoaderCircle, X } from "lucide-react";
import { api, date, money, number, query, useRequest } from "./api";
import { roleNames } from "./navigation";

export function Mark({ small = false }) {
  return <div className={"brand " + (small ? "brand-small" : "")}>
    <span className="brand-symbol" aria-hidden="true"><span></span><span></span><span></span></span>
    <span>ONWRD</span>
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

export function Download({ href, children = "Ekspor Excel" }) {
  return <a className="button secondary" href={"/api" + href} download><ArrowDownToLine size={16} />{children}</a>;
}

export function Tag({ value }) {
  const color = ["selesai", "disetujui", "aktif", "diakui", "menang", "terbit", "dalam masa berlaku", "masukkan", "Selesai"].includes(value)
    ? "green" : ["batal", "void", "kedaluwarsa", "kalah", "keluarkan", "dikembalikan"].includes(value)
      ? "red" : ["berjalan", "ditinjau", "diterima", "diajukan", "negosiasi", "terbuka"].includes(value) ? "blue" : "gray";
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
