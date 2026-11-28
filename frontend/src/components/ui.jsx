import { AlertCircle, RefreshCw } from "lucide-react";

const TONES = {
  red: "bg-critical/15 text-critical-fg ring-critical/30",
  amber: "bg-warning/15 text-warning-fg ring-warning/30",
  green: "bg-success/15 text-success-fg ring-success/30",
  blue: "bg-info/15 text-info-fg ring-info/30",
  slate: "bg-neutral/15 text-fg-2 ring-neutral/25",
};

export function Badge({ tone = "slate", children, className = "" }) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${TONES[tone] ?? TONES.slate} ${className}`}
    >
      {children}
    </span>
  );
}

export function Panel({ title, subtitle, action, children, className = "" }) {
  return (
    <section className={`min-w-0 rounded-xl border border-line bg-surface ${className}`}>
      {(title || action) && (
        <header className="flex flex-wrap items-start justify-between gap-2 border-b border-line px-4 py-3">
          <div className="min-w-0">
            <h2 className="text-sm font-semibold text-fg">{title}</h2>
            {subtitle && <p className="mt-0.5 text-xs text-muted">{subtitle}</p>}
          </div>
          {action}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function KpiCard({ label, value, delta, deltaTone, hint, tone }) {
  const accent =
    tone === "red"
      ? "text-critical-fg"
      : tone === "amber"
        ? "text-warning-fg"
        : tone === "green"
          ? "text-success-fg"
          : "text-fg";
  const dTone =
    deltaTone === "red"
      ? "text-critical-fg"
      : deltaTone === "green"
        ? "text-success-fg"
        : deltaTone === "amber"
          ? "text-warning-fg"
          : "text-muted";
  return (
    <div className="rounded-xl border border-line bg-surface p-4">
      <div className="flex items-start justify-between gap-2">
        <p className="text-sm text-muted">{label}</p>
        {delta != null && delta !== "" && (
          <span className={`text-xs font-medium ${dTone}`}>{delta}</span>
        )}
      </div>
      <p className={`mt-1 text-2xl font-semibold sm:text-3xl ${accent}`}>{value}</p>
      {hint && <p className="mt-1 text-xs text-muted">{hint}</p>}
    </div>
  );
}

export const Skeleton = ({ className = "h-24" }) => (
  <div className={`animate-pulse rounded-xl bg-surface-2 ${className}`} aria-hidden />
);

export const Select = ({ label, value, onChange, options, disabled = false, className = "" }) => (
  <label className={`flex min-w-36 flex-1 flex-col gap-1 text-xs text-muted ${className}`}>
    {label}
    <select
      value={value}
      disabled={disabled}
      onChange={(e) => onChange(e.target.value)}
      className="rounded-lg border border-line bg-surface-2 px-3 py-2 text-sm text-fg disabled:opacity-50"
    >
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  </label>
);

export function ErrorBanner({ title = "Unable to load data", error, onRetry, className = "" }) {
  const errObj = typeof error === "object" && error !== null ? error : null;
  const heading = errObj?.title ? `${title} · ${errObj.title}` : title;
  const status = errObj?.status;
  const detail = typeof error === "string" ? error : errObj?.detail || errObj?.message || "Unexpected error.";
  const requestId = errObj?.requestId || null;
  const type = errObj?.type || null;

  return (
    <div
      role="alert"
      className={`flex flex-wrap items-start justify-between gap-3 rounded-xl border border-critical/30 bg-critical/10 p-4 text-sm text-critical-fg ${className}`}
    >
      <div className="flex min-w-0 items-start gap-2.5">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-critical-fg" aria-hidden />
        <div className="min-w-0">
          <p className="font-semibold text-critical-fg">
            {heading}
            {status ? ` (${status})` : ""}
          </p>
          <p className="mt-0.5 text-xs text-critical-fg/90">{detail}</p>
          {(requestId || type) && (
            <p className="mt-1 flex flex-wrap gap-x-3 text-[11px] text-critical-fg/70">
              {type && <span>Type: {type}</span>}
              {requestId && <span>Request ID: {requestId}</span>}
            </p>
          )}
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex items-center gap-1.5 rounded-lg border border-critical/30 bg-surface/70 px-3 py-1.5 text-xs font-medium text-critical-fg hover:bg-surface-2"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden />
          Retry
        </button>
      )}
    </div>
  );
}
