import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Loader2,
  MessageSquareText,
  Play,
  ShieldCheck,
  WifiOff,
} from "lucide-react";

const TABS = [
  { id: "command", label: "Command Center" },
  { id: "anomalies", label: "Anomalies" },
  { id: "merchant", label: "Merchant Detail" },
  { id: "transactions", label: "Payments" },
  { id: "explorer", label: "Network Explorer" },
  { id: "governance", label: "Governance" },
];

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

export default function Header({
  view,
  onNavigate,
  askOpen,
  onToggleAsk,
  healthState,
  pipelineRunning,
  onStartPipeline,
}) {
  return (
    <header className="sticky top-0 z-30 border-b border-line bg-ink-950/90 backdrop-blur">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
        <div className="flex items-center gap-2">
          <Activity className="h-5 w-5 text-brass" aria-hidden />
          <span className="text-base font-semibold">SATIM Payment Anomaly Intelligence</span>
        </div>

        <nav aria-label="Main" className="order-3 -mx-1 flex w-full gap-1 overflow-x-auto lg:order-none lg:w-auto">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => onNavigate(t.id)}
              aria-current={view === t.id ? "page" : undefined}
              className={`whitespace-nowrap rounded-lg px-2.5 py-1.5 text-sm transition-colors ${
                view === t.id ? "bg-ink-700 text-slate-50" : "text-mist hover:bg-ink-800 hover:text-slate-100"
              }`}
            >
              {t.label}
            </button>
          ))}
        </nav>

        <div className="ml-auto flex flex-wrap items-center gap-2">
          <HealthPill healthState={healthState} />
          <span className="hidden items-center gap-1.5 rounded-md bg-emerald-500/15 px-2 py-1 text-xs font-medium text-emerald-300 ring-1 ring-inset ring-emerald-400/30 xl:inline-flex">
            <ShieldCheck className="h-3.5 w-3.5" aria-hidden />
            Card Numbers Tokenized • Local-Only
          </span>
          <button
            type="button"
            onClick={onStartPipeline}
            disabled={pipelineRunning}
            title="Trigger pipeline re-run and refresh dashboard on completion"
            className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-ink-800 px-2.5 py-1.5 text-xs font-medium text-slate-100 hover:bg-ink-700 disabled:opacity-50"
          >
            {pipelineRunning ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-brass" aria-hidden />
            ) : (
              <Play className="h-3.5 w-3.5 text-brass" aria-hidden />
            )}
            {pipelineRunning ? "Running…" : "Re-run Pipeline"}
          </button>
          <button
            type="button"
            onClick={onToggleAsk}
            aria-pressed={askOpen}
            className="inline-flex items-center gap-2 rounded-lg bg-brass px-3 py-1.5 text-sm font-semibold text-ink-950 hover:brightness-110"
          >
            <MessageSquareText className="h-4 w-4" aria-hidden /> Ask SATIM
          </button>
        </div>
      </div>
    </header>
  );
}
