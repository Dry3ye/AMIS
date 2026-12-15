import {
  Activity, BookOpenText, Database, FlaskConical, History, LayoutDashboard,
  Layers3, MessagesSquare, Radio, Settings2, ShieldCheck,
} from "lucide-react";
import { NavLink, Outlet, useLocation } from "react-router-dom";

const navigation = [
  { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/intelligence", label: "Intelligence", icon: MessagesSquare },
  { to: "/pine/research", label: "Pine Research", icon: FlaskConical },
  { to: "/studio", label: "Strategy Studio", icon: Layers3 },
  { to: "/discovery", label: "Discovery Lab", icon: Activity },
  { to: "/session-lab", label: "Session Lab", icon: FlaskConical },
  { to: "/backtest", label: "Backtest", icon: FlaskConical },
  { to: "/runs", label: "Run History", icon: History },
  { to: "/strategies", label: "Strategies", icon: Layers3 },
  { to: "/data", label: "Market Data", icon: Database },
  { to: "/datasets", label: "Datasets", icon: Database },
  { to: "/journal", label: "Journal", icon: BookOpenText },
  { to: "/mt5-demo", label: "MT5 Demo", icon: Radio },
];

export function Layout() {
  const location = useLocation();
  const page = [...navigation, { to: "/settings", label: "Settings" }]
    .find((item) => item.to === location.pathname)?.label ?? "Workspace";

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">Skip to content</a>
      <aside className="sidebar">
        <NavLink className="brand" to="/" aria-label="ATOS home">
          <span className="brand-mark"><Activity size={21} strokeWidth={2.2} aria-hidden="true" /></span>
          <span className="brand-text"><strong>ATOS<span className="brand-period">.</span></strong><small>RESEARCH OS</small></span>
        </NavLink>

        <div className="workspace-label"><span className="workspace-dot" /> RESEARCH WORKSPACE</div>
        <div className="nav-heading">WORKSPACE <span>01</span></div>
        <nav className="primary-nav" aria-label="Main navigation">
          {navigation.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end} className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}>
              <Icon size={17} strokeWidth={1.7} aria-hidden="true" />
              <span>{label}</span>
              {to === "/" && <span className="nav-active-dot" aria-hidden="true" />}
            </NavLink>
          ))}
          <NavLink to="/settings" className={({ isActive }) => `nav-link mobile-settings${isActive ? " active" : ""}`}>
            <Settings2 size={17} strokeWidth={1.7} aria-hidden="true" /><span>Settings</span>
          </NavLink>
        </nav>
        <div className="sidebar-bottom">
          <div className="nav-heading">SYSTEM <span>02</span></div>
          <NavLink to="/settings" className={({ isActive }) => `nav-link settings-link${isActive ? " active" : ""}`}>
            <Settings2 size={17} strokeWidth={1.7} aria-hidden="true" /><span>Settings</span>
          </NavLink>
          <div className="mode-card">
            <div className="mode-card-title"><ShieldCheck size={16} aria-hidden="true" /><span>Research mode</span></div>
            <p>Simulated backtests and an optional read-only demo monitor. Live execution is unavailable.</p>
            <div className="mode-footer"><span className="status-dot" /> LOCAL-FIRST SYSTEM</div>
          </div>
          <div className="sidebar-footer"><span>ATOS / TERMINAL</span><span>●</span></div>
        </div>
      </aside>

      <main className="main-shell" id="main-content" tabIndex={-1}>
        <header className="topbar">
          <div className="breadcrumb"><span>WORKSPACE</span><span className="crumb-divider">/</span><strong>{page}</strong></div>
          <div className="topbar-right">
            <span className="topbar-meta">ALGORITHMIC RESEARCH SYSTEM</span>
            <span className="research-badge"><span className="status-dot" /> NO LIVE EXECUTION</span>
          </div>
        </header>
        <div className="page-content"><Outlet /></div>
      </main>
    </div>
  );
}
