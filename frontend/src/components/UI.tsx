import type { ReactNode } from "react";
import { ArrowUpRight, CircleAlert } from "lucide-react";
import { Link } from "react-router-dom";
import { humanize } from "../format";

export function PageHeader({ eyebrow, title, description, actions }: {
  eyebrow: string; title: string; description: string; actions?: ReactNode;
}) {
  return (
    <div className="page-header">
      <div>
        <div className="eyebrow"><span className="eyebrow-dash" />{eyebrow}</div>
        <h1>{title}</h1>
        <p>{description}</p>
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </div>
  );
}

export function PanelHeader({ eyebrow, title, action }: {
  eyebrow: string; title: string; action?: ReactNode;
}) {
  return (
    <div className="panel-heading">
      <div><div className="panel-eyebrow">{eyebrow}</div><h2>{title}</h2></div>
      {action}
    </div>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const tone = ["completed", "ready", "ok"].includes(status) ? "good"
    : ["failed", "unavailable", "incompatible", "incomplete"].includes(status) ? "bad" : "muted";
  return <span className={`status-pill ${tone}`}><span className="status-dot" />{humanize(status)}</span>;
}

export function EmptyState({ title, description, action }: {
  title: string; description: string; action?: { label: string; to: string };
}) {
  return (
    <div className="empty-state">
      <span className="empty-cross" aria-hidden="true">+</span>
      <strong>{title}</strong><p>{description}</p>
      {action && <Link className="inline-link" to={action.to}>{action.label}<ArrowUpRight size={14} aria-hidden="true" /></Link>}
    </div>
  );
}

export function ErrorMessage({ children }: { children: ReactNode }) {
  return <div className="error-message" role="alert"><CircleAlert size={16} aria-hidden="true" />{children}</div>;
}
