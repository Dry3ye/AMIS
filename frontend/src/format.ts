export function number(value: number | null | undefined, digits = 2): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  if (digits === 2 && value !== 0 && Math.abs(value) < 0.000001) {
    return value < 0 ? "−<0.000001" : "<0.000001";
  }
  const precision = digits === 2 && Math.abs(value) < 0.01 && value !== 0 ? 6 : digits;
  return new Intl.NumberFormat("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: precision,
  }).format(value);
}

export function signed(value: number | null | undefined): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  return `${value > 0 ? "+" : value < 0 ? "−" : ""}${number(Math.abs(value))}`;
}

export function percent(value: number | null | undefined): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  const scaled = value * 100;
  if (!Number.isFinite(scaled)) return "—";
  if (scaled !== 0 && Math.abs(scaled) < 0.05) {
    if (Math.abs(scaled) < 0.0001) return `${scaled < 0 ? "−" : ""}<0.0001%`;
    return `${new Intl.NumberFormat("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 4 }).format(scaled)}%`;
  }
  return `${number(scaled, 1)}%`;
}

export function dateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("en", {
    month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit",
  }).format(date);
}

export function strategyName(name: string | null | undefined): string {
  if (!name) return "—";
  if (name === "strat.statarb.pairs") return "Stat arb / pairs";
  return name;
}

export function humanize(value: string | null | undefined): string {
  return value ? value.replace(/_/g, " ") : "unknown";
}
