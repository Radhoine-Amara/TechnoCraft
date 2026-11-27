import { AlertTriangle, Check, ChevronLeft, ChevronRight, CircleCheck, Info, User, Wrench } from "lucide-react";
import ExplainedByBadges from "./ExplainedByBadges";
import { Badge, ErrorBanner, Panel, Select, Skeleton } from "./ui";
import {
  CRITICALITY_LEVELS,
  CRITICALITY_TONES,
  GROUP_BY_LABELS,
  PHASE_META,
  fmtDay,
  fmtDzd,
  fmtNum,
} from "../lib/format";

const GROUP_BY_OPTIONS = [
  { value: "", label: "All groupings" },
  { value: "merchant_category", label: "Merchant category" },
  { value: "payment_channel", label: "Payment channel" },
  { value: "merchant", label: "Merchant" },
];

const CRITICALITY_OPTIONS = [
  { value: "", label: "All criticalities" },
  ...CRITICALITY_LEVELS.map((c) => ({ value: c, label: c })),
];

export default function IncidentQueue({
  pageData,
  loading,
  error,
  onRetry,
  showRecovered,
  onToggleShowRecovered,
  criticality,
  onCriticalityChange,
  groupBy,
  onGroupByChange,
  page,
  pageSize,
  onPageChange,
  onSelectIncident,
}) {
  const items = pageData?.items ?? [];
  const total = pageData?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <Panel
      title="Priority incident queue"
      subtitle="Ordered by backend triage rank (#1 = handle first). Filtered views keep original queue ranks."
      action={
        <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-line bg-ink-800 px-3 py-1.5 text-xs text-slate-200 hover:bg-ink-700">
          <input
            type="checkbox"
            checked={showRecovered}
            onChange={(e) => onToggleShowRecovered(e.target.checked)}
            className="h-3.5 w-3.5 accent-amber-400"
          />
          Show all (including Recovered)
        </label>
      }
    >
      <div className="mb-3 space-y-2">
        <div className="flex flex-wrap items-end gap-3">
          <Select
            label="Criticality"
            value={criticality}
            onChange={onCriticalityChange}
            options={CRITICALITY_OPTIONS}
          />
          <Select
            label="Group by"
            value={groupBy}
            onChange={onGroupByChange}
            options={GROUP_BY_OPTIONS}
          />
        </div>
        <p className="flex items-center gap-1.5 text-xs text-mist">
          <Info className="h-3.5 w-3.5 shrink-0" aria-hidden />
          <span>
            Showing {showRecovered ? "Active and Recovered" : "Active only"} incidents — payment channel and payment status filters do not apply at incident level.
          </span>
        </p>
      </div>

      {error ? (
        <ErrorBanner title="Failed to load incident queue" error={error} onRetry={onRetry} />
      ) : loading || !pageData ? (
        <Skeleton className="h-64" />
      ) : items.length === 0 ? (
        <p className="rounded-lg border border-line/60 bg-ink-950/40 p-6 text-center text-sm text-mist">
          {showRecovered
            ? "No incidents match these filters."
            : "No Active incidents match these filters. Toggle “Show all (including Recovered)” to review recovered incidents."}
        </p>
      ) : (
        <>
          <ol className="space-y-3">
            {items.map((inc) => {
              const active = inc.status === "Active";
              const phase = PHASE_META[inc.phase] ?? { tone: "slate", label: inc.phase };
              return (
                <li key={inc.incident_id}>
                  <button
                    type="button"
                    onClick={() => onSelectIncident(inc.incident_id)}
                    className={`w-full rounded-lg border p-4 text-left transition-colors ${
                      active
                        ? "border-line bg-ink-800 hover:border-brass/60 hover:bg-ink-800/90"
                        : "border-line/60 bg-ink-900/70 opacity-85 hover:border-line"
                    }`}
                  >
                    <div className="flex flex-wrap items-start gap-3">
                      <span
                        title={`Global queue rank #${inc.rank}`}
                        className="flex h-8 min-w-8 shrink-0 items-center justify-center rounded-full bg-ink-700 px-2 text-sm font-bold text-brass"
                      >
                        #{inc.rank}
                      </span>

                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="font-semibold text-slate-100">{inc.title}</h3>
                          <Badge tone={active ? "red" : "green"}>
                            {active ? (
                              <AlertTriangle className="h-3 w-3" aria-hidden />
                            ) : (
                              <CircleCheck className="h-3 w-3" aria-hidden />
                            )}
                            {inc.status}
                          </Badge>
                          {active && <Badge tone={phase.tone}>{phase.label}</Badge>}
                          <Badge tone={CRITICALITY_TONES[inc.criticality] ?? "slate"}>{inc.criticality}</Badge>
                          {inc.acked && (
                            <Badge tone="blue">
                              <Check className="h-3 w-3" aria-hidden />
                              Acked
                            </Badge>
                          )}
                          <ExplainedByBadges item={inc} />
                        </div>
                        <p className="mt-1 text-xs text-mist">
                          {GROUP_BY_LABELS[inc.group_by] || inc.group_by}: {inc.group_label} ·{" "}
                          {fmtNum(inc.n_merchants)} {inc.n_merchants === 1 ? "merchant" : "merchants"} ·{" "}
                          {fmtDay(inc.start_day)} – {fmtDay(inc.end_day)}
                        </p>
                      </div>

                      <div className="text-right">
                        <p className="text-base font-semibold text-slate-50">
                          {fmtDzd(inc.priority_components?.impact_dzd_at_risk)}
                        </p>
                        <p className="text-[11px] text-mist">
                          impact · score {fmtNum(inc.priority_score)}
                        </p>
                      </div>
                    </div>

                    <div className="mt-3 grid gap-1.5 rounded-lg bg-ink-950/60 p-2.5 text-xs text-slate-300 sm:grid-cols-2">
                      <span className="flex min-w-0 items-center gap-1.5">
                        <User className="h-3.5 w-3.5 shrink-0 text-mist" aria-hidden />
                        <span>Owner: {inc.owner_team || "Unassigned"}</span>
                      </span>
                      <span className="flex min-w-0 items-center gap-1.5">
                        <Wrench className="h-3.5 w-3.5 shrink-0 text-brass" aria-hidden />
                        <span className="min-w-0 sm:truncate">{inc.first_action || "Open for details & actions"}</span>
                      </span>
                    </div>
                  </button>
                </li>
              );
            })}
          </ol>

          <div className="mt-4 flex items-center justify-between text-xs text-mist">
            <span>
              Showing {items.length} of {fmtNum(total)} incidents · Page {page} of {pages}
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => onPageChange(page - 1)}
                disabled={page <= 1}
                aria-label="Previous incident page"
                className="rounded-lg border border-line p-1.5 disabled:opacity-40"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={() => onPageChange(page + 1)}
                disabled={page >= pages}
                aria-label="Next incident page"
                className="rounded-lg border border-line p-1.5 disabled:opacity-40"
              >
                <ChevronRight className="h-4 w-4" />
              </button>
            </div>
          </div>
        </>
      )}
    </Panel>
  );
}
