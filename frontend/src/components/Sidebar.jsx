import { useEffect, useState } from "react";
import {
  AlertTriangle,
  Bell,
  CalendarDays,
  CheckCircle2,
  CreditCard,
  FileText,
  Landmark,
  LayoutDashboard,
  Loader2,
  Lock,
  Network,
  Play,
  Radio,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Store,
  TriangleAlert,
  WifiOff,
  X,
} from "lucide-react";
import { useAuth } from "../context/useAuth";
import { Badge, ErrorBanner, Skeleton } from "./ui";
import { fmtIsoDateTime } from "../lib/format";
import { isWideScreen } from "../lib/sidebar";

export const SIDEBAR_ID = "main-sidebar";

const TABS = [
  { id: "command", label: "Command Center", icon: LayoutDashboard },
  { id: "live", label: "Live", icon: Radio },
  { id: "calendar", label: "Calendar", icon: CalendarDays },
  { id: "anomalies", label: "Anomalies", icon: TriangleAlert },
  { id: "merchant", label: "Merchant Detail", icon: Store },
  { id: "transactions", label: "Payments", icon: CreditCard },
  { id: "explorer", label: "Network Explorer", icon: Network },
  { id: "governance", label: "Governance", icon: Landmark },
  { id: "reports", label: "Reports", icon: FileText },
  { id: "notifications", label: "Notifications", icon: Bell, authOnly: true },
];

const CHECK_LABELS = {
  no_card_number_column: "No card number column in store",
  no_card_numbers_in_responses: "No card numbers in API responses",
  no_forbidden_terms_in_responses: "Vocabulary policy enforced in responses",
  api_is_read_only: "API database access is read-only",
};

const STATUS_CHIP = "flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs font-medium ring-1 ring-inset";

function HealthPill({ healthState }) {
  if (healthState.loading) {
    return <span className={`${STATUS_CHIP} bg-surface-2 text-muted ring-line`}>Checking API…</span>;
  }
  if (healthState.error) {
    return (
      <span
        title={healthState.error.message}
        className={`${STATUS_CHIP} bg-critical/15 text-critical-fg ring-critical/30`}
      >
        <WifiOff className="h-3.5 w-3.5 shrink-0" aria-hidden /> API offline
      </span>
    );
  }
  const h = healthState.data;
  if (!h || h.status === "degraded" || h.db === "missing") {
    return (
      <span className={`${STATUS_CHIP} bg-warning/15 text-warning-fg ring-warning/30`}>
        <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden /> Database missing
      </span>
    );
  }
  return (
    <span
      title={h.db_run_id ? `Pipeline run: ${h.db_run_id}` : "Database connected"}
      className={`${STATUS_CHIP} bg-info/15 text-info-fg ring-info/30`}
    >
      <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden /> API Live
    </span>
  );
}

function ComplianceModal({ open, onClose, complianceState }) {
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && open && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const { loading, data, error, retry } = complianceState;

  return (
    <div className="no-print fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4" onClick={onClose}>
      <div
        role="dialog"
        aria-label="Compliance self-check details"
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg rounded-xl border border-line bg-surface shadow-2xl"
      >
        <header className="flex items-center justify-between border-b border-line px-5 py-3.5">
          <div>
            <h2 className="text-sm font-semibold text-fg">Compliance Self-Check</h2>
            <p className="text-xs text-muted">
              {data?.timestamp ? `Last scan: ${fmtIsoDateTime(data.timestamp)}` : "Live API verification"}
            </p>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={retry}
              disabled={loading}
              aria-label="Re-run compliance check"
              className="rounded-lg p-1.5 text-muted hover:bg-surface-2 hover:text-fg disabled:opacity-40"
            >
              <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} aria-hidden />
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close compliance details"
              className="rounded-lg p-1.5 text-muted hover:bg-surface-2 hover:text-fg"
            >
              <X className="h-4 w-4" aria-hidden />
            </button>
          </div>
        </header>

        <div className="max-h-[75vh] space-y-4 overflow-y-auto p-5">
          {loading && !data ? (
            <div className="space-y-2">
              <p className="text-xs text-muted">Scanning API responses (first scan may take a few seconds)…</p>
              <Skeleton className="h-28" />
            </div>
          ) : error ? (
            <ErrorBanner title="Compliance check failed" error={error} onRetry={retry} />
          ) : data ? (
            <>
              <ul className="space-y-2">
                {data.checks.map((c) => (
                  <li
                    key={c.name}
                    className="flex items-start justify-between gap-3 rounded-lg border border-line bg-surface-2/70 p-3 text-xs"
                  >
                    <div className="min-w-0">
                      <p className="font-medium text-fg">{CHECK_LABELS[c.name] || c.name}</p>
                      <p className="mt-0.5 text-muted">
                        Code: <code>{c.name}</code> · Endpoints scanned: {c.endpoints_scanned} · Hits: {c.hits_count}
                      </p>
                    </div>
                    <Badge tone={c.passed ? "green" : "red"}>{c.passed ? "Passed" : "Failed"}</Badge>
                  </li>
                ))}
              </ul>

              {data.limitations?.length > 0 && (
                <div className="rounded-lg border border-line/70 bg-canvas/60 p-3 text-xs">
                  <p className="font-semibold text-fg">Check scope & limitations</p>
                  <ul className="mt-1.5 list-disc space-y-1 pl-4 text-muted">
                    {data.limitations.map((lim, idx) => (
                      <li key={idx}>{lim}</li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          ) : (
            <p className="text-sm text-muted">No compliance data available.</p>
          )}
        </div>
      </div>
    </div>
  );
}

function complianceView(complianceState) {
  const checks = complianceState.data?.checks ?? [];
  const passed = checks.filter((c) => c.passed === true).length;
  if (complianceState.loading && !complianceState.data) {
    return {
      style: "bg-neutral/15 text-fg-2 ring-neutral/25",
      label: "Compliance checking…",
      Icon: Loader2,
      spin: true,
    };
  }
  if (complianceState.error || !complianceState.data) {
    return { style: "bg-neutral/15 text-fg-2 ring-neutral/25", label: "Compliance unavailable", Icon: ShieldCheck };
  }
  if (checks.length > 0 && passed === checks.length) {
    return {
      style: "bg-success/15 text-success-fg ring-success/30",
      label: `Compliance Verified (${passed}/${checks.length})`,
      Icon: ShieldCheck,
    };
  }
  return {
    style: "bg-critical/15 text-critical-fg ring-critical/30",
    label: `Compliance Issue (${passed}/${checks.length})`,
    Icon: ShieldAlert,
  };
}

// Left navigation: page links on top, live system status at the bottom. Hidden entirely when
// closed, so the page content takes the full width.
export default function Sidebar({
  open,
  onClose,
  view,
  onNavigate,
  healthState,
  complianceState,
  pipelineRunning,
  onStartPipeline,
  openAlertsCount = 0,
}) {
  const { user, isSupervisor } = useAuth();
  const [complianceOpen, setComplianceOpen] = useState(false);
  const comp = complianceView(complianceState);

  const navigate = (id) => {
    onNavigate(id);
    if (!isWideScreen()) onClose(); // the overlay gets out of the way once a page is picked
  };

  return (
    <>
      {open && (
        <>
          {/* Narrow screens: the sidebar floats over the page with a backdrop. */}
          <div
            aria-hidden
            onClick={onClose}
            className="no-print fixed inset-x-0 bottom-0 top-(--header-h) z-20 bg-black/40 lg:hidden"
          />
          <aside
            id={SIDEBAR_ID}
            aria-label="Sidebar"
            className="no-print fixed bottom-0 left-0 top-(--header-h) z-20 flex w-64 shrink-0 flex-col border-r border-line bg-surface lg:sticky lg:z-10 lg:h-[calc(100dvh-var(--header-h))]"
          >
            <nav aria-label="Main" className="flex-1 space-y-0.5 overflow-y-auto p-3">
              <p className="px-3 pb-2 pt-1 text-[11px] font-semibold uppercase tracking-wider text-subtle">
                Monitoring
              </p>
              {TABS.filter((t) => !t.authOnly || Boolean(user)).map((t) => {
                const active = view === t.id;
                const Icon = t.icon;
                return (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => navigate(t.id)}
                    aria-current={active ? "page" : undefined}
                    className={`relative flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm font-medium transition-colors ${
                      active ? "bg-brand/10 text-brand-fg" : "text-muted hover:bg-surface-2 hover:text-fg"
                    }`}
                  >
                    {active && <span aria-hidden className="absolute inset-y-1.5 left-0 w-1 rounded-r-full bg-brand" />}
                    <Icon className="h-4 w-4 shrink-0" aria-hidden />
                    <span className="flex-1 truncate">{t.label}</span>
                    {t.id === "live" &&
                      (openAlertsCount > 0 ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-critical/20 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-critical-fg ring-1 ring-inset ring-critical/40">
                          <span aria-hidden className="h-1.5 w-1.5 animate-pulse rounded-full bg-critical" />
                          {openAlertsCount}
                          <span className="sr-only"> open alerts</span>
                        </span>
                      ) : (
                        <span aria-hidden className="h-2 w-2 rounded-full bg-success" />
                      ))}
                  </button>
                );
              })}
            </nav>

            <div className="space-y-2 border-t border-line p-3">
              <p className="px-1 text-[11px] font-semibold uppercase tracking-wider text-subtle">System status</p>
              <HealthPill healthState={healthState} />
              <button
                type="button"
                onClick={() => setComplianceOpen(true)}
                title="Inspect live compliance self-checks"
                className={`${STATUS_CHIP} transition-opacity hover:opacity-90 ${comp.style}`}
              >
                <comp.Icon className={`h-3.5 w-3.5 shrink-0 ${comp.spin ? "animate-spin" : ""}`} aria-hidden />
                <span className="truncate">{comp.label}</span>
              </button>
              <button
                type="button"
                onClick={onStartPipeline}
                disabled={pipelineRunning || !isSupervisor}
                title={
                  isSupervisor
                    ? "Trigger pipeline re-run and refresh dashboard on completion"
                    : "Supervisor sign-in required to re-run pipeline"
                }
                className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-line bg-surface-2 px-2.5 py-1.5 text-xs font-medium text-fg hover:bg-surface-3 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {pipelineRunning ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-brand-fg" aria-hidden />
                ) : !isSupervisor ? (
                  <Lock className="h-3.5 w-3.5 text-muted" aria-hidden />
                ) : (
                  <Play className="h-3.5 w-3.5 text-brand-fg" aria-hidden />
                )}
                <span>{pipelineRunning ? "Running…" : "Re-run Pipeline"}</span>
              </button>
            </div>
          </aside>
        </>
      )}
      <ComplianceModal
        open={complianceOpen}
        onClose={() => setComplianceOpen(false)}
        complianceState={complianceState}
      />
    </>
  );
}
