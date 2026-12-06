import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowRight, BarChart3, ChevronDown, ChevronRight, Eye, EyeOff, KeyRound, LockKeyhole,
  LogOut, Menu, X,
} from "lucide-react";
import "@fontsource-variable/plus-jakarta-sans";
import "./styles.css";
import { api, link, position } from "./api";
import { groups, roleNames, visibleGroup } from "./navigation";
import { Banner, Loading, Mark, PasswordDialog } from "./ui";
import { ModulePage } from "./modules";
import { Dashboard, FinancePage, ReportsPage, WorkloadPage } from "./analytics";

function Login({ authenticate }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [visible, setVisible] = useState(false);
  async function login(event) {
    event.preventDefault();
    setBusy(true); setError("");
    const body = Object.fromEntries(new FormData(event.currentTarget));
    try {
      const user = await api("/auth/login", { method: "POST", body });
      await authenticate(user);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  return <main className="login">
    <section className="login-hero">
      <Mark />
      <div className="login-message">
        <div className="login-eyebrow"><BarChart3 size={17} /> Business & Operational Intelligence</div>
        <h1>Satu panel untuk<br />kinerja bisnis <em>dan operasi.</em></h1>
        <p>Pantau order, kapasitas personel, dan realisasi pendapatan Bidang Inspeksi Umum.</p>
        <div className="login-portfolios">{["PIK", "LSI", "KSP", "BTBR", "MIN"].map((name) => <span key={name}>{name}</span>)}</div>
      </div>
      <div className="login-org">PT SUCOFINDO <span>Cabang Semarang</span></div>
    </section>
    <section className="login-box">
      <form onSubmit={login}>
        <span className="login-lock"><LockKeyhole size={23} /></span>
        <h2>Masuk ke ONWRD</h2>
        <p>Gunakan akun yang diberikan administrator.</p>
        {error && <Banner tone="error">{error}</Banner>}
        <label className="field"><span>Nama pengguna</span><input name="username" autoComplete="username" required placeholder="Nama pengguna" /></label>
        <label className="field"><span>Kata sandi</span><div className="password-field">
          <input name="password" type={visible ? "text" : "password"} autoComplete="current-password" required placeholder="Kata sandi" />
          <button type="button" className="icon-button" aria-label={visible ? "Sembunyikan kata sandi" : "Tampilkan kata sandi"}
            onClick={() => setVisible(!visible)}>{visible ? <EyeOff size={18} /> : <Eye size={18} />}</button>
        </div></label>
        <button className="button primary login-submit" disabled={busy}>{busy ? "Memeriksa..." : "Masuk"}<ArrowRight size={18} /></button>
      </form>
    </section>
  </main>;
}

function Shell({ user, meta, logout }) {
  const [route, setRoute] = useState(position);
  const [navOpen, setNavOpen] = useState(false);
  const [groupOverride, setGroupOverride] = useState(null);
  const [profile, setProfile] = useState(false);
  const [password, setPassword] = useState(false);
  const sections = groups.map((group) => ({ ...group, pages: visibleGroup(group, meta.resources, user.role) }))
    .filter((group) => group.pages.length);
  useEffect(() => {
    const listener = () => { setRoute(position()); setNavOpen(false); setGroupOverride(null); };
    window.addEventListener("hashchange", listener);
    return () => window.removeEventListener("hashchange", listener);
  }, []);
  const currentGroup = sections.find((group) => group.pages.some(([page]) => route.page === page));
  const item = currentGroup?.pages.find(([page]) => route.page === page);
  const title = item?.[1] || "Halaman tidak tersedia";
  useEffect(() => { document.title = title + " | ONWRD"; }, [title]);
  const props = { route, user, meta, item };
  const View = !item ? null : route.page === "dashboard" ? Dashboard : route.page === "reports" ? ReportsPage :
    route.page === "revenue" || route.page === "pad-forecast" ? FinancePage :
      route.page === "workload" ? WorkloadPage : ModulePage;
  return <div className="shell">
    {navOpen && <button className="mobile-dimmer" aria-label="Tutup navigasi" onClick={() => setNavOpen(false)} />}
    <aside className={"sidebar " + (navOpen ? "sidebar-open" : "")}>
      <a href="#/dashboard" className="sidebar-brand">
        <Mark small /><span>INSPEKSI UMUM</span>
      </a>
      <nav aria-label="Menu utama">
        {sections.map((group) => {
          const open = groupOverride === null ? group.name === currentGroup?.name : groupOverride === group.name;
          const [singlePage, , GroupIcon] = group.pages[0];
          return <div className="nav-group" key={group.name}>
            {group.pages.length === 1 ?
              <a href={link(singlePage)} aria-current={singlePage === route.page ? "page" : undefined}
                className={singlePage === route.page ? "nav-active" : ""}><GroupIcon size={17} /> {group.name}</a> :
              <>
                <button type="button" className="nav-group-button" aria-expanded={open}
                  onClick={() => setGroupOverride(open ? "" : group.name)}>
                  <GroupIcon size={17} strokeWidth={1.8} /><span>{group.name}</span><ChevronDown size={14} />
                </button>
                {open && <div className="nav-subpages">
                  {group.pages.map(([page, name, Icon]) => <a key={page} href={link(page)} aria-current={page === route.page ? "page" : undefined}
                    className={page === route.page ? "nav-active" : ""}><Icon size={17} strokeWidth={1.8} /><span>{name}</span></a>)}
                </div>}
              </>}
          </div>;
        })}
      </nav>
      <div className="sidebar-foot"><i /> <span>PT SUCOFINDO<br /><small>Cabang Semarang</small></span></div>
    </aside>
    <div className="main">
      <header className="topbar">
        <div className="breadcrumb">
          <button className="icon-button mobile-menu" type="button" aria-label="Buka navigasi" onClick={() => setNavOpen(!navOpen)}><Menu size={22} /></button>
          <span>{currentGroup?.name || "ONWRD"}</span><ChevronRight size={15} /><strong>{title}</strong>
        </div>
        <div className="header-user">
          {meta.demo && <span className="demo-badge">Database demo</span>}
          <button className="profile" aria-expanded={profile} onClick={() => setProfile(!profile)}>
            <span className="avatar">{user.name.split(" ").slice(0, 2).map((word) => word[0]).join("").toUpperCase()}</span>
            <span><strong>{user.name}</strong><small>{roleNames[user.role]}</small></span><ChevronDown size={15} />
          </button>
          {profile && <div className="profile-menu">
            <button onClick={() => { setProfile(false); setPassword(true); }}><KeyRound size={16} /> Ganti kata sandi</button>
            <button onClick={async () => { await logout(); }}><LogOut size={16} /> Keluar</button>
          </div>}
        </div>
      </header>
      <main className="content" id="main-content">
        {View ? <View key={route.page} {...props} /> : <Banner tone="error">Peran Anda tidak memiliki akses ke halaman ini.</Banner>}
      </main>
    </div>
    {password && <PasswordDialog onClose={() => setPassword(false)} onSuccess={() => logout(false)} />}
  </div>;
}

function App() {
  const [state, setState] = useState({ user: null, meta: null, loading: true, error: "" });
  const authenticate = async (user) => {
    const meta = await api("/records/meta");
    setState({ user, meta, loading: false, error: "" });
  };
  useEffect(() => {
    let cancelled = false;
    api("/auth/me").then(async (user) => {
      const meta = await api("/records/meta");
      if (!cancelled) setState({ user, meta, loading: false, error: "" });
    }).catch((error) => {
      if (!cancelled) setState({ user: null, meta: null, loading: false, error: error.status === 401 ? "" : error.message });
    });
    return () => { cancelled = true; };
  }, []);
  async function logout(request = true) {
    try {
      if (request) await api("/auth/logout", { method: "POST" });
    } finally {
      setState({ user: null, meta: null, loading: false, error: "" });
    }
  }
  if (state.loading) return <div className="splash"><Mark /><Loading label="Membuka ONWRD" /></div>;
  if (!state.user) return <>{state.error && <div className="login-error"><Banner tone="error">{state.error}</Banner></div>}
    <Login authenticate={authenticate} /></>;
  return <Shell user={state.user} meta={state.meta} logout={logout} />;
}

createRoot(document.getElementById("root")).render(<StrictMode><App /></StrictMode>);
