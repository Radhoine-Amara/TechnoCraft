import { ArrowRight, BellRing, X } from "lucide-react";
import { alertLevelMeta } from "../lib/alerts";
import { fmtIsoDateTime } from "../lib/format";
import { Badge } from "./ui";

export default function AlertToastStack({
  toasts,
  overflowCount,
  onSelectAlert,
  onDismissToast,
  onOpenLive,
}) {
  if ((!toasts || toasts.length === 0) && overflowCount <= 0) return null;

  const visible = toasts.slice(0, 3);

  return (
    <div
      className="no-print fixed bottom-4 right-4 z-40 flex w-full max-w-sm flex-col gap-2.5 px-4 sm:px-0"
      aria-live="polite"
      aria-label="Live alert notifications"
    >
      {visible.map((alert) => {
        const meta = alertLevelMeta(alert);
        const borderClass =
          meta.tone === "red"
            ? "border-rose-500/50"
            : meta.tone === "amber"
              ? "border-amber-400/50"
              : "border-line";

        return (
          <div
            key={alert.alert_id}
            className={`group rounded-xl border ${borderClass} bg-ink-900/95 p-3 shadow-2xl backdrop-blur transition hover:bg-ink-800`}
          >
            <div className="flex items-start justify-between gap-2">
              <button
                type="button"
                onClick={() => onSelectAlert(alert)}
                className="min-w-0 flex-1 text-left"
              >
                <div className="flex flex-wrap items-center gap-1.5">
                  <BellRing className="h-3.5 w-3.5 shrink-0 text-brass" aria-hidden />
                  <Badge tone={meta.tone}>{meta.label}</Badge>
                  {alert.merchant_id && (
                    <span className="truncate font-mono text-xs text-slate-200">
                      {alert.merchant_id}
                    </span>
                  )}
                </div>
                <p className="mt-1.5 line-clamp-2 text-xs font-medium text-slate-100">
                  {alert.message || alert.signal_label || "New live alert"}
                </p>
                <p className="mt-1 text-[11px] text-mist">
                  {alert.created_at ? fmtIsoDateTime(alert.created_at) : "Just now"} · Click for
                  details
                </p>
              </button>
              <button
                type="button"
                onClick={() => onDismissToast(alert.alert_id)}
                className="rounded-md p-1 text-slate-400 hover:bg-ink-700 hover:text-slate-100"
                aria-label={`Dismiss alert ${alert.alert_id}`}
              >
                <X className="h-3.5 w-3.5" aria-hidden />
              </button>
            </div>
          </div>
        );
      })}

      {overflowCount > 0 && (
        <button
          type="button"
          onClick={onOpenLive}
          className="inline-flex items-center justify-between gap-2 self-end rounded-full border border-brass/50 bg-ink-900 px-3.5 py-1.5 text-xs font-semibold text-brass shadow-lg hover:bg-ink-800"
        >
          <span>and {overflowCount} more</span>
          <ArrowRight className="h-3.5 w-3.5" aria-hidden />
        </button>
      )}
    </div>
  );
}
