import { BrowserRouter, Routes, Route, Link } from "react-router-dom";
import { useState, useEffect } from "react";

const API_BASE = "/api/v1";

/** Pull a human-readable message out of a failed API response. */
async function errorDetail(resp: Response): Promise<string> {
  try {
    const body = await resp.json();
    return body.detail ?? body.title ?? `${resp.status} ${resp.statusText}`;
  } catch {
    return `${resp.status} ${resp.statusText}`;
  }
}

function Nav() {
  const links = [
    { to: "/", label: "Overview" },
    { to: "/backtest", label: "Backtest" },
    { to: "/runs", label: "Run History" },
    { to: "/strategies", label: "Strategies" },
    { to: "/datasets", label: "Datasets" },
    { to: "/journal", label: "Journal" },
    { to: "/settings", label: "Settings" },
  ];
  return (
    <nav style={{ borderBottom: "1px solid #eee", padding: "0.5rem 1rem", display: "flex", gap: "1rem" }}>
      <strong>ATOS</strong>
      {links.map((l) => (
        <Link key={l.to} to={l.to} style={{ textDecoration: "none", color: "#333" }}>
          {l.label}
        </Link>
      ))}
    </nav>
  );
}

function Overview() {
  const [health, setHealth] = useState<any>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    fetch(`${API_BASE}/health`, { signal: controller.signal })
      .then((response) => response.json())
      .then((data) => { if (!controller.signal.aborted) setHealth(data); })
      .catch(() => {
        if (!controller.signal.aborted) setError("Could not load system health. Check the backend and try again.");
      });
    return () => controller.abort();
  }, []);
  return (
    <div style={{ padding: "1rem" }}>
      <h2>System Overview</h2>
      {error ? <p role="alert">{error}</p> : <pre>{health ? JSON.stringify(health, null, 2) : "Loading..."}</pre>}
    </div>
  );
}

function Strategies() {
  const [strategies, setStrategies] = useState<any[]>([]);
  useEffect(() => {
    fetch(`${API_BASE}/strategies`).then((r) => r.json()).then(setStrategies);
  }, []);
  return (
    <div style={{ padding: "1rem" }}>
      <h2>Strategies</h2>
      {strategies.map((s) => (
        <div key={s.name} style={{ border: "1px solid #ddd", padding: "1rem", marginBottom: "1rem" }}>
          <h3>{s.name} v{s.version}</h3>
          <p>{s.description}</p>
          <pre>{JSON.stringify(s.parameters, null, 2)}</pre>
        </div>
      ))}
    </div>
  );
}

function Datasets() {
  const [datasets, setDatasets] = useState<any[]>([]);
  const [form, setForm] = useState({ dataset_id: "", symbol: "", timeframe: "", source: "", rows: 0 });
  const [msg, setMsg] = useState("");

  useEffect(() => {
    fetch(`${API_BASE}/datasets`).then((r) => r.json()).then(setDatasets);
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const resp = await fetch(`${API_BASE}/datasets`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(form),
    });
    if (resp.ok) {
      const data = await resp.json();
      setDatasets([...datasets, data]);
      setForm({ dataset_id: "", symbol: "", timeframe: "", source: "", rows: 0 });
      setMsg("Registered!");
    } else {
      setMsg(`Failed: ${await errorDetail(resp)}`);
    }
  };

  return (
    <div style={{ padding: "1rem" }}>
      <h2>Datasets</h2>
      <form onSubmit={handleSubmit} style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", marginBottom: "1rem" }}>
        <input placeholder="dataset_id" value={form.dataset_id} onChange={(e) => setForm({ ...form, dataset_id: e.target.value })} />
        <input placeholder="symbol" value={form.symbol} onChange={(e) => setForm({ ...form, symbol: e.target.value })} />
        <input placeholder="timeframe" value={form.timeframe} onChange={(e) => setForm({ ...form, timeframe: e.target.value })} />
        <input placeholder="source" value={form.source} onChange={(e) => setForm({ ...form, source: e.target.value })} />
        <input type="number" placeholder="rows" value={form.rows} onChange={(e) => setForm({ ...form, rows: parseInt(e.target.value) })} />
        <button type="submit">Register</button>
      </form>
      <p>{msg}</p>
      <ul>
        {datasets.map((d) => (
          <li key={d.dataset_id}>{d.dataset_id} — {d.symbol} {d.timeframe} ({d.rows} rows)</li>
        ))}
      </ul>
    </div>
  );
}

function Backtest() {
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<any>(null);
  const [config, setConfig] = useState({ strategy: "strat.statarb.pairs", seed: 42, n_flat: 180 });

  const [error, setError] = useState("");

  const run = async () => {
    setLoading(true);
    setError("");
    setResult(null);
    try {
      const resp = await fetch(`${API_BASE}/backtest`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(config),
      });
      if (!resp.ok) {
        setError(await errorDetail(resp));
      } else {
        setResult(await resp.json());
      }
    } catch {
      setError("Could not reach the API. Check the backend and try again.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={{ padding: "1rem" }}>
      <h2>Run Backtest</h2>
      <div style={{ marginBottom: "1rem" }}>
        <label>Strategy: <select value={config.strategy} onChange={(e) => setConfig({ ...config, strategy: e.target.value })}><option>strat.statarb.pairs</option></select></label>
        <label style={{ marginLeft: "1rem" }}>Seed: <input type="number" value={config.seed} onChange={(e) => setConfig({ ...config, seed: parseInt(e.target.value) })} /></label>
        <label style={{ marginLeft: "1rem" }}>Flat bars: <input type="number" value={config.n_flat} onChange={(e) => setConfig({ ...config, n_flat: parseInt(e.target.value) })} /></label>
      </div>
      <button onClick={run} disabled={loading}>{loading ? "Running..." : "Run Backtest"}</button>
      {error && <p style={{ color: "#b00020" }}>Error: {error}</p>}
      {result && (
        <div style={{ marginTop: "1rem", border: "1px solid #ddd", padding: "1rem" }}>
          <h3>Result</h3>
          <p>Run ID: {result.run_id}</p>
          <p>Bars: {result.bars} | Fills: {result.fills}</p>
          <pre>{JSON.stringify(result.metrics, null, 2)}</pre>
        </div>
      )}
    </div>
  );
}

function Runs() {
  const [runs, setRuns] = useState<any[]>([]);
  const [selected, setSelected] = useState<any>(null);

  useEffect(() => {
    fetch(`${API_BASE}/runs`).then((r) => r.json()).then(setRuns);
  }, []);

  const fetchDetail = async (run_id: string) => {
    const resp = await fetch(`${API_BASE}/runs/${run_id}`);
    const data = await resp.json();
    setSelected(data);
  };

  return (
    <div style={{ padding: "1rem", display: "flex", gap: "1rem" }}>
      <div style={{ flex: 1 }}>
        <h2>Run History</h2>
        <table style={{ width: "100%", borderCollapse: "collapse" }}>
          <thead>
            <tr style={{ textAlign: "left", borderBottom: "1px solid #ddd" }}>
              <th>Run ID</th>
              <th>Type</th>
              <th>Strategy</th>
              <th>Status</th>
              <th>Started</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((r) => (
              <tr key={r.run_id} style={{ borderBottom: "1px solid #eee", cursor: "pointer" }} onClick={() => fetchDetail(r.run_id)}>
                <td>{r.run_id}</td>
                <td>{r.run_type}</td>
                <td>{r.strategy}</td>
                <td>{r.status}</td>
                <td>{r.started_at}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {selected && (
        <div style={{ flex: 1, border: "1px solid #ddd", padding: "1rem" }}>
          <h3>Run Detail: {selected.run_id}</h3>
          <p>Type: {selected.run_type}</p>
          <p>Strategy: {selected.strategy}</p>
          <p>Status: {selected.status}</p>
          <p>Dataset: {selected.dataset_id || "N/A"}</p>
          <details>
            <summary>Metadata</summary>
            <pre>{JSON.stringify(selected.metadata, null, 2)}</pre>
          </details>
          <details>
            <summary>Events ({selected.events.length})</summary>
            <pre>{JSON.stringify(selected.events.slice(0, 20), null, 2)}</pre>
          </details>
        </div>
      )}
    </div>
  );
}

function Journal() {
  const [runs, setRuns] = useState<any[]>([]);
  const [entries, setEntries] = useState<any[]>([]);
  const [selected, setSelected] = useState<any>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    fetch(`${API_BASE}/runs`).then((r) => r.json()).then(setRuns);
  }, []);

  const openRun = async (run: any) => {
    setSelected(run);
    setError("");
    const resp = await fetch(`${API_BASE}/journal/run/${run.run_id}`);
    if (!resp.ok) {
      setEntries([]);
      setError(await errorDetail(resp));
      return;
    }
    setEntries(await resp.json());
  };

  return (
    <div style={{ padding: "1rem", display: "flex", gap: "1rem" }}>
      <div style={{ flex: 1 }}>
        <h2>Trade Journal</h2>
        <p>Select a completed run to view its journalled trades and summary.</p>
        {runs.length === 0 && <p>No runs yet — execute a backtest first.</p>}
        <ul>
          {runs.filter((r) => r.status === "completed").map((r) => (
            <li key={r.run_id} onClick={() => openRun(r)} style={{ cursor: "pointer", marginBottom: "0.25rem" }}>
              {r.run_id} — {r.strategy} ({r.metadata?.fills || 0} fills)
            </li>
          ))}
        </ul>
      </div>
      {selected && (
        <div style={{ flex: 1, border: "1px solid #ddd", padding: "1rem" }}>
          <h3>Journal: {selected.run_id}</h3>
          {error && <p style={{ color: "#b00020" }}>Error: {error}</p>}
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead>
              <tr style={{ textAlign: "left", borderBottom: "1px solid #ddd" }}>
                <th>Type</th>
                <th>Symbol</th>
                <th>PnL</th>
                <th>Sharpe</th>
              </tr>
            </thead>
            <tbody>
              {entries.map((e) => (
                <tr key={e.entry_id} style={{ borderBottom: "1px solid #eee" }}>
                  <td>{e.entry_type}</td>
                  <td>{e.symbol ?? "—"}</td>
                  <td>{e.pnl != null ? e.pnl.toFixed(2) : e.total_pnl != null ? e.total_pnl.toFixed(2) : "—"}</td>
                  <td>{e.sharpe != null ? e.sharpe.toFixed(3) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function Settings() {
  return (
    <div style={{ padding: "1rem" }}>
      <h2>Settings</h2>
      <p>API Base: <code>{API_BASE}</code></p>
      <p>Run updates: poll <code>{"/api/v1/runs/{run_id}"}</code></p>
      <h3>Environment</h3>
      <ul>
        <li>Backend: FastAPI on port 8000</li>
        <li>Frontend: Vite + React on port 5173 (dev)</li>
        <li>Database: SQLite (configured on the server)</li>
        <li>MT5 Adapter: stub (configure in runtime/live)</li>
      </ul>
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <div style={{ minHeight: "100vh" }}>
        <Nav />
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/backtest" element={<Backtest />} />
          <Route path="/runs" element={<Runs />} />
          <Route path="/strategies" element={<Strategies />} />
          <Route path="/datasets" element={<Datasets />} />
          <Route path="/journal" element={<Journal />} />
          <Route path="/settings" element={<Settings />} />
        </Routes>
      </div>
    </BrowserRouter>
  );
}