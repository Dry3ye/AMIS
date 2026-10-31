import { useEffect, useState } from "react";
import { CircleDollarSign, LockKeyhole, Radio, RefreshCw, ShieldCheck, Wallet } from "lucide-react";
import { InvalidDemoSnapshot, requestMt5Demo } from "../api";
import { EmptyState, ErrorMessage, PageHeader, PanelHeader } from "../components/UI";
import { dateTime, number, signed } from "../format";
import type { Mt5DemoSnapshot } from "../types";

type State = { data: Mt5DemoSnapshot | null; loading: boolean; error: string | null };
const initialState: State = { data: null, loading: true, error: null };

const statusCopy: Record<Mt5DemoSnapshot["status"], string> = {
  not_configured: "Not configured",
  unavailable: "Unavailable",
  blocked: "Safety check blocked",
  connected: "Demo connected",
};

const reasonCopy: Record<string, string> = {
  not_configured: "The optional demo gateway is not configured. See the MT5 demo setup guide in the project documentation.",
  gateway_unreachable: "The gateway could not be reached. It may still be installing or starting.",
  gateway_credentials_unavailable: "The backend cannot read a valid local gateway token file.",
  gateway_auth_failed: "The gateway rejected the local token. Check that the backend and container use the same token file.",
  gateway_invalid_response: "The gateway returned an invalid or unverified response; account data was discarded.",
  terminal_unavailable: "The isolated terminal is starting or could not be reached.",
  terminal_disconnected: "The terminal is not connected to the broker.",
  account_unavailable: "The terminal has not reported an account.",
  account_mismatch: "The reported account or server does not match the configured demo identity.",
  account_not_demo: "The account is not confirmed as demo. No account data is shown.",
  account_trading_enabled: "The account reports trading enabled or its permissions are unknown. Use the demo investor password.",
  terminal_trading_enabled: "Terminal algorithmic trading is enabled or its status is unknown.",
  external_api_trading_enabled: "External Python trading is enabled or its status is unknown.",
  dll_import_enabled: "DLL imports are enabled or their status is unknown.",
  positions_unavailable: "Open positions could not be read; an empty list is not assumed.",
  position_limit_exceeded: "The snapshot exceeds the 100-position safety limit.",
  invalid_terminal_data: "The terminal returned invalid data; the snapshot was discarded.",
  terminal_error: "The terminal could not provide a snapshot.",
  ready: "The terminal reports a demo account with account and terminal trading disabled.",
};

function useDemoSnapshot() {
  const [state, setState] = useState<State>(initialState);
  const [refreshCount, setRefreshCount] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    let cancelled = false;
    setState(initialState); // Do not show an old snapshot while checks are running again.
    const timeout = window.setTimeout(() => {
      controller.abort();
      if (!cancelled) setState({ data: null, loading: false, error: "The snapshot request timed out. Try again." });
    }, 15_000);
    requestMt5Demo(controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setState({ data, loading: false, error: null });
      })
      .catch((err: unknown) => {
        if (!controller.signal.aborted) setState({ data: null, loading: false, error: err instanceof InvalidDemoSnapshot
          ? "The API returned an invalid or unverified snapshot. No account data was shown."
          : "Could not reach the ATOS API. Try again." });
      })
      .finally(() => window.clearTimeout(timeout));
    return () => { cancelled = true; window.clearTimeout(timeout); controller.abort(); };
  }, [refreshCount]);
  return { ...state, refresh: () => { setState(initialState); setRefreshCount((count) => count + 1); } };
}

function price(value: number | null, digits: number | null): string {
  if (value == null || !Number.isFinite(value)) return "—";
  if (digits == null || digits < 0 || digits > 8) {
    return new Intl.NumberFormat("en-US", { maximumFractionDigits: 8 }).format(value);
  }
  return new Intl.NumberFormat("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value);
}

export function Mt5Demo() {
  const { data, loading, error, refresh } = useDemoSnapshot();
  const account = data?.status === "connected" ? data.account : null;
  const connected = Boolean(account);
  return <>
    <PageHeader eyebrow="MONITOR / MT5 DEMO" title="MT5 demo monitor"
      description="An optional, read-only snapshot from an isolated demo terminal."
      actions={<button className="button button-secondary" type="button" onClick={refresh} aria-busy={loading}>
        <RefreshCw size={15} aria-hidden="true" className={loading ? "spin" : ""} /> Refresh
      </button>} />

    <div className="demo-safety-banner">
      <ShieldCheck size={20} aria-hidden="true" />
      <div><strong>Demo account · Investor password · No orders</strong>
        <p>Use only an XM demo investor password—never a live account or trading password. Permission checks cannot prove which password was used.</p>
      </div>
    </div>

    <div className="section-line"><span><i /> CONNECTION <b>/ 01</b></span><span>EXPERIMENTAL PROTOTYPE</span></div>
    <section className="panel demo-connection" aria-labelledby="demo-connection-title">
      <div className="demo-connection-main">
        <div className="demo-connection-icon"><Radio size={19} aria-hidden="true" /></div>
        <div className="demo-connection-copy">
          <div className="panel-eyebrow">ISOLATED TERMINAL / READ ONLY</div>
          <h2 id="demo-connection-title">{loading ? "Checking connection" : data ? statusCopy[data.status] : "Connection unavailable"}</h2>
          <p>{loading ? "Running demo and permission checks…" : data ? reasonCopy[data.reason] ?? "The snapshot could not be verified." : "The monitoring API did not respond."}</p>
        </div>
        <span className={`demo-connection-state ${connected ? "good" : data?.status === "blocked" ? "bad" : "muted"}`}>
          <i className="status-dot" />{loading ? "CHECKING" : connected ? "DEMO ONLY" : "NO DATA"}
        </span>
      </div>
      <div className="demo-facts">
        <div><span>ACCOUNT</span><strong>{account?.login_suffix ? `•••${account.login_suffix}` : "—"}</strong></div>
        <div><span>CONNECTION</span><strong>{connected ? "Verified demo" : "Not verified"}</strong></div>
        <div><span>EXECUTION</span><strong>Unavailable</strong></div>
        <div><span>LAST SNAPSHOT (LOCAL)</span><strong>{dateTime(data?.captured_at)}</strong></div>
      </div>
      {error && <ErrorMessage>{error}</ErrorMessage>}
    </section>

    {account && <>
      <div className="section-line demo-section"><span><i /> DEMO ACCOUNT <b>/ 02</b></span><span>{account.currency} · REPORTED BY MT5</span></div>
      <div className="demo-metrics">
        <div className="metric-card"><div className="metric-top"><span>BALANCE</span><Wallet size={16} aria-hidden="true" /></div><div className="metric-value">{number(account.balance)}</div><div className="metric-detail">{account.currency} · Demo account</div></div>
        <div className="metric-card"><div className="metric-top"><span>EQUITY</span><CircleDollarSign size={16} aria-hidden="true" /></div><div className="metric-value">{number(account.equity)}</div><div className="metric-detail">{account.currency} · Demo account</div></div>
        <div className="metric-card"><div className="metric-top"><span>FLOATING P&amp;L</span><LockKeyhole size={16} aria-hidden="true" /></div><div className={`metric-value ${account.profit >= 0 ? "positive" : "negative"}`}>{signed(account.profit)}</div><div className="metric-detail">{account.currency} · Open positions</div></div>
      </div>

      <div className="section-line demo-section"><span><i /> MARKET SNAPSHOT <b>/ 03</b></span><span>MANUAL REFRESH · MAY BE DELAYED</span></div>
      <div className="content-grid demo-data-grid">
        <section className="panel demo-data-panel">
          <PanelHeader eyebrow="PRICES / CONFIGURED SYMBOLS" title="Latest quotes" action={<span className="demo-count">{data?.quotes.length ?? 0} SYMBOLS</span>} />
          <p className="panel-description">Prices are the last ticks reported by MT5, not a live stream.</p>
          <div className="table-scroll"><table className="data-table demo-table"><thead><tr><th>SYMBOL</th><th>BID</th><th>ASK</th><th>LAST TICK (LOCAL)</th></tr></thead><tbody>
            {data?.quotes.map((quote) => <tr key={quote.symbol}><td className="table-id">{quote.symbol}</td><td>{price(quote.bid, quote.digits)}</td><td>{price(quote.ask, quote.digits)}</td><td>{dateTime(quote.time)}</td></tr>)}
          </tbody></table></div>
          {!data?.quotes.length && <EmptyState title="No configured symbols" description="No quotes were included in this snapshot." />}
        </section>
        <section className="panel demo-data-panel">
          <PanelHeader eyebrow="OPEN POSITIONS / DEMO" title="Positions" action={<span className="demo-count">{data?.positions.length ?? 0} OPEN</span>} />
          <p className="panel-description">Read-only positions reported by the demo account. P&amp;L is in {account.currency}.</p>
          {data?.positions.length ? <div className="table-scroll"><table className="data-table demo-table"><thead><tr><th>SYMBOL / TICKET</th><th>SIDE</th><th>LOTS</th><th>OPEN</th><th>CURRENT</th><th>P&amp;L</th></tr></thead><tbody>
            {data.positions.map((position) => <tr key={position.ticket}><td className="table-id">{position.symbol}<small className="demo-ticket">#{position.ticket}</small></td><td>{position.side}</td><td>{number(position.volume, 2)}</td><td>{price(position.open_price, position.digits)}</td><td>{price(position.current_price, position.digits)}</td><td className={position.profit >= 0 ? "positive" : "negative"}>{signed(position.profit)}</td></tr>)}
          </tbody></table></div> : <EmptyState title="No open positions" description="The demo account reported no open positions at this snapshot." />}
        </section>
      </div>
      <p className="demo-disclaimer">Snapshots are point-in-time and may be delayed. Refresh to recheck the account and permissions; this monitor cannot place orders.</p>
    </>}
  </>;
}
