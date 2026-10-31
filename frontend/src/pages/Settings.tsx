import { Database, Server, ShieldCheck } from "lucide-react";
import { Link } from "react-router-dom";
import { API_BASE } from "../api";
import { PageHeader, PanelHeader } from "../components/UI";

export function Settings() {
  return <>
    <PageHeader eyebrow="RESEARCH WORKSPACE / SETTINGS" title="Settings" description="A quick look at how this research workspace is configured." />
    <div className="section-line"><span><i /> ENVIRONMENT <b>/ 01</b></span><span>SERVER CONFIGURED</span></div>
    <div className="content-grid two-column">
      <section className="panel settings-panel"><PanelHeader eyebrow="ENVIRONMENT / 01" title="System information" action={<Server size={18} className="subtle-icon" aria-hidden="true" />} />
        <p className="panel-description">Settings are configured on the server through environment variables. This page is informational.</p>
        <div className="brief-list"><div><span>API BASE</span><strong>{API_BASE}</strong></div><div><span>DATABASE</span><strong>SQLite</strong></div><div><span>RUN DATA</span><strong>GET <code>{"/api/v1/runs/{run_id}"}</code></strong></div><div><span>LIVE EXECUTION</span><strong>Not implemented</strong></div></div>
      </section>
      <section className="panel settings-panel"><PanelHeader eyebrow="SAFETY / 02" title="Research mode" action={<ShieldCheck size={18} className="subtle-icon" aria-hidden="true" />} />
        <p className="panel-description">ATOS is a local-first research platform with an optional read-only MT5 demo monitor. It does not support live execution or provide user authentication.</p>
        <div className="settings-notice"><Database size={17} aria-hidden="true" /><span>Keep the API on loopback unless it is protected by an appropriate access layer.</span></div>
        <Link className="panel-link settings-health-link" to="/mt5-demo">View MT5 demo monitor →</Link>
      </section>
    </div>
  </>;
}
