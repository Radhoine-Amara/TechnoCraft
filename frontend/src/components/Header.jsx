import { useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  Loader2,
  Lock,
  LogIn,
  LogOut,
  MessageSquareText,
  Play,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  User,
  WifiOff,
  X,
} from "lucide-react";
import { useAuth } from "../context/useAuth";
import { Badge, ErrorBanner, Skeleton } from "./ui";
import { fmtIsoDateTime } from "../lib/format";

const TABS = [
  { id: "command", label: "Command Center" },
  { id: "live", label: "Live" },
  { id: "calendar", label: "Calendar" },
  { id: "anomalies", label: "Anomalies" },
  { id: "merchant", label: "Merchant Detail" },
  { id: "transactions", label: "Payments" },
  { id: "explorer", label: "Network Explorer" },
  { id: "governance", label: "Governance" },
  { id: "reports", label: "Reports" },
  { id: "notifications", label: "Notifications", authOnly: true },
];

const CHECK_LABELS = {
  no_card_number_column: "No card number column in store",
  no_card_numbers_in_responses: "No card numbers in API responses",
  no_forbidden_terms_in_responses: "Vocabulary policy enforced in responses",
  api_is_read_only: "API database access is read-only",
};

function HealthPill({ healthState }) {
  if (healthState.loading) {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-md bg-ink-800 px-2 py-1 text-xs text-mist ring-1 ring-inset ring-line">
        Checking API…
      </span>
    );
  }
  if (healthState.error) {
    return (
      <span
        title={healthState.error.message}
        className="inline-flex items-center gap-1.5 rounded-md bg-rose-500/15 px-2 py-1 text-xs font-medium text-rose-300 ring-1 ring-inset ring-rose-400/30"
      >
        <WifiOff className="h-3.5 w-3.5" aria-hidden /> API offline
      </span>
    );
  }
  const h = healthState.data;
  if (!h || h.status === "degraded" || h.db === "missing") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-md bg-amber-400/15 px-2 py-1 text-xs font-medium text-amber-200 ring-1 ring-inset ring-amber-300/30">
        <AlertTriangle className="h-3.5 w-3.5" aria-hidden /> Database missing
      </span>
    );
  }
  return (
    <span
      title={h.db_run_id ? `Pipeline run: ${h.db_run_id}` : "Database connected"}
      className="inline-flex items-center gap-1.5 rounded-md bg-sky-500/15 px-2 py-1 text-xs font-medium text-sky-300 ring-1 ring-inset ring-sky-400/30"
    >
      <CheckCircle2 className="h-3.5 w-3.5" aria-hidden /> API Live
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
    <div
      className="no-print fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-label="Compliance self-check details"
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg rounded-xl border border-line bg-ink-900 shadow-2xl"
      >
        <header className="flex items-center justify-between border-b border-line px-5 py-3.5">
          <div>
            <h2 className="text-sm font-semibold text-slate-50">Compliance Self-Check</h2>
            <p className="text-xs text-mist">
              {data?.timestamp ? `Last scan: ${fmtIsoDateTime(data.timestamp)}` : "Live API verification"}
            </p>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={retry}
              disabled={loading}
              aria-label="Re-run compliance check"
              className="rounded-lg p-1.5 text-mist hover:bg-ink-800 hover:text-slate-100 disabled:opacity-40"
            >
              <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} aria-hidden />
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close compliance details"
              className="rounded-lg p-1.5 text-mist hover:bg-ink-800 hover:text-slate-100"
            >
              <X className="h-4 w-4" aria-hidden />
            </button>
          </div>
        </header>

        <div className="max-h-[75vh] space-y-4 overflow-y-auto p-5">
          {loading && !data ? (
            <div className="space-y-2">
              <p className="text-xs text-mist">Scanning API responses (first scan may take a few seconds)…</p>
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
                    className="flex items-start justify-between gap-3 rounded-lg border border-line bg-ink-800/70 p-3 text-xs"
                  >
                    <div className="min-w-0">
                      <p className="font-medium text-slate-100">{CHECK_LABELS[c.name] || c.name}</p>
                      <p className="mt-0.5 text-mist">
                        Code: <code>{c.name}</code> · Endpoints scanned: {c.endpoints_scanned} · Hits: {c.hits_count}
                      </p>
                    </div>
                    <Badge tone={c.passed ? "green" : "red"}>{c.passed ? "Passed" : "Failed"}</Badge>
                  </li>
                ))}
              </ul>

              {data.limitations?.length > 0 && (
                <div className="rounded-lg border border-line/70 bg-ink-950/60 p-3 text-xs">
                  <p className="font-semibold text-slate-200">Check scope & limitations</p>
                  <ul className="mt-1.5 list-disc space-y-1 pl-4 text-mist">
                    {data.limitations.map((lim, idx) => (
                      <li key={idx}>{lim}</li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          ) : (
            <p className="text-sm text-mist">No compliance data available.</p>
          )}
        </div>
      </div>
    </div>
  );
}

export default function Header({
  view,
  onNavigate,
  askOpen,
  onToggleAsk,
  healthState,
  complianceState,
  pipelineRunning,
  onStartPipeline,
  openAlertsCount = 0,
}) {
  const { user, category, isSupervisor, authLoading, openSignIn, logout } = useAuth();
  const [complianceOpen, setComplianceOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const userMenuRef = useRef(null);

  useEffect(() => {
    if (!userMenuOpen) return;
    const onPointerDown = (e) => {
      if (userMenuRef.current && !userMenuRef.current.contains(e.target)) {
        setUserMenuOpen(false);
      }
    };
    const onKey = (e) => {
      if (e.key === "Escape") setUserMenuOpen(false);
    };
    window.addEventListener("mousedown", onPointerDown);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", onPointerDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [userMenuOpen]);

  const roleBadgeLabel = isSupervisor
    ? "Supervisor"
    : user?.role === "manager" && category
      ? `Manager — ${category}`
      : "Manager";

  const handleLogout = async () => {
    setUserMenuOpen(false);
    await logout();
  };

  const compLoading = complianceState.loading;
  const compError = Boolean(complianceState.error);
  const checks = complianceState.data?.checks ?? [];
  const allPassed = checks.length > 0 && checks.every((c) => c.passed === true);
  const passedCount = checks.filter((c) => c.passed === true).length;

  let compStyle = "bg-slate-500/15 text-slate-300 ring-slate-400/25";
  let compShort = "Compliance";
  let compFull = "Compliance checking…";
  let CompIcon = ShieldCheck;

  if (compLoading && !complianceState.data) {
    compShort = "Checking…";
    compFull = "Compliance checking…";
  } else if (compError || !complianceState.data) {
    compShort = "Unverified";
    compFull = "Compliance unavailable";
  } else if (allPassed) {
    compStyle = "bg-emerald-500/15 text-emerald-300 ring-emerald-400/30";
    compShort = `Compliant (${passedCount}/${checks.length})`;
    compFull = `Compliance Verified (${passedCount}/${checks.length})`;
  } else {
    compStyle = "bg-rose-500/15 text-rose-300 ring-rose-400/30";
    compShort = `Issue (${passedCount}/${checks.length})`;
    compFull = `Compliance Issue (${passedCount}/${checks.length})`;
    CompIcon = ShieldAlert;
  }

  return (
    <>
      <header className="no-print sticky top-0 z-30 border-b border-line bg-ink-950/95 backdrop-blur">
        <div className="mx-auto max-w-7xl px-4">
          <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-2.5">
            <div className="flex min-w-0 items-center gap-2">
              <Activity className="h-5 w-5 shrink-0 text-brass" aria-hidden />
              <span className="truncate text-sm font-semibold sm:text-base">
                SATIM Payment Anomaly Intelligence
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <HealthPill healthState={healthState} />
              <button
                type="button"
                onClick={() => setComplianceOpen(true)}
                title="Inspect live compliance self-checks"
                className={`inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs font-medium ring-1 ring-inset transition-opacity hover:opacity-90 ${compStyle}`}
              >
                {compLoading && !complianceState.data ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />
                ) : (
                  <CompIcon className="h-3.5 w-3.5" aria-hidden />
                )}
                <span className="xl:hidden">{compShort}</span>
                <span className="hidden xl:inline">{compFull}</span>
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
                className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-ink-800 px-2.5 py-1.5 text-xs font-medium text-slate-100 hover:bg-ink-700 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {pipelineRunning ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-brass" aria-hidden />
                ) : !isSupervisor ? (
                  <Lock className="h-3.5 w-3.5 text-slate-400" aria-hidden />
                ) : (
                  <Play className="h-3.5 w-3.5 text-brass" aria-hidden />
                )}
                <span>{pipelineRunning ? "Running…" : "Re-run Pipeline"}</span>
              </button>
              {!user ? (
                <button
                  type="button"
                  onClick={() => openSignIn()}
                  disabled={authLoading}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-ink-800 px-2.5 py-1.5 text-xs font-medium text-slate-100 hover:bg-ink-700 disabled:opacity-60"
                >
                  {authLoading ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />
                  ) : (
                    <LogIn className="h-3.5 w-3.5 text-brass" aria-hidden />
                  )}
                  <span>Sign in</span>
                </button>
              ) : (
                <div className="relative" ref={userMenuRef}>
                  <button
                    type="button"
                    onClick={() => setUserMenuOpen((prev) => !prev)}
                    aria-expanded={userMenuOpen}
                    aria-haspopup="menu"
                    className="inline-flex max-w-[220px] items-center gap-1.5 rounded-full border border-line bg-ink-800 py-1 pl-2.5 pr-2 text-xs text-slate-100 hover:bg-ink-700"
                  >
                    <User className="h-3.5 w-3.5 shrink-0 text-brass" aria-hidden />
                    <span className="truncate font-medium">{user.username}</span>
                    <span
                      className={`hidden shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-semibold ring-1 ring-inset sm:inline-block ${
                        isSupervisor
                          ? "bg-emerald-500/15 text-emerald-300 ring-emerald-500/30"
                          : "bg-sky-500/15 text-sky-300 ring-sky-500/30"
                      }`}
                    >
                      {roleBadgeLabel}
                    </span>
                    <ChevronDown className="h-3 w-3 shrink-0 text-slate-400" aria-hidden />
                  </button>
                  {userMenuOpen ? (
                    <div
                      role="menu"
                      className="absolute right-0 z-40 mt-1.5 w-56 rounded-xl border border-line bg-ink-900 p-2 shadow-2xl"
                    >
                      <div className="border-b border-line/70 px-2.5 py-2">
                        <p className="truncate text-xs font-semibold text-slate-100">{user.username}</p>
                        <div className="mt-1">
                          <Badge tone={isSupervisor ? "green" : "blue"}>{roleBadgeLabel}</Badge>
                        </div>
                      </div>
                      <button
                        type="button"
                        role="menuitem"
                        onClick={handleLogout}
                        className="mt-1 flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs font-medium text-slate-200 hover:bg-ink-800"
                      >
                        <LogOut className="h-3.5 w-3.5 text-slate-400" aria-hidden />
                        <span>Sign out</span>
                      </button>
                    </div>
                  ) : null}
                </div>
              )}
              <button
                type="button"
                onClick={onToggleAsk}
                aria-pressed={askOpen}
                className="inline-flex items-center gap-1.5 rounded-lg bg-brass px-3 py-1.5 text-xs font-semibold text-ink-950 hover:brightness-110 sm:text-sm"
              >
                <MessageSquareText className="h-4 w-4 shrink-0" aria-hidden />
                <span>Ask SATIM</span>
              </button>
            </div>
          </div>

          <nav
            aria-label="Main"
            className="-mx-1 flex items-center gap-1 overflow-x-auto border-t border-line/60 py-2"
          >
            {TABS.filter((t) => !t.authOnly || Boolean(user)).map((t) => {
              const active = view === t.id;
              return (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => onNavigate(t.id)}
                  aria-current={active ? "page" : undefined}
                  className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-2.5 py-1.5 text-sm font-medium transition-colors ${
                    active
                      ? "bg-ink-700 text-slate-50 shadow-sm ring-1 ring-inset ring-line"
                      : "text-mist hover:bg-ink-800 hover:text-slate-100"
                  }`}
                >
                  {t.id === "live" && (
                    <span
                      aria-hidden
                      className={`h-2 w-2 rounded-full ${
                        openAlertsCount > 0 ? "animate-pulse bg-rose-400" : "bg-emerald-400"
                      }`}
                    />
                  )}
                  <span>{t.label}</span>
                  {t.id === "live" && openAlertsCount > 0 ? (
                    <span className="rounded-full bg-rose-500/20 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-rose-300 ring-1 ring-inset ring-rose-400/40">
                      {openAlertsCount}
                    </span>
                  ) : null}
                </button>
              );
            })}
          </nav>
        </div>
      </header>
      <ComplianceModal
        open={complianceOpen}
        onClose={() => setComplianceOpen(false)}
        complianceState={complianceState}
      />
    </>
  );
}
