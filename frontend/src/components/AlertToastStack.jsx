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
            ? "border-critical/50"
            : meta.tone === "amber"
              ? "border-warning/50"
              : "border-line";

        return (
          <div
            key={alert.alert_id}
            className={`group rounded-xl border ${borderClass} bg-surface/95 p-3 shadow-2xl backdrop-blur transition hover:bg-surface-2`}
          >
            <div className="flex items-start justify-between gap-2">
              <button
                type="button"
                onClick={() => onSelectAlert(alert)}
                className="min-w-0 flex-1 text-left"
              >
                <div className="flex flex-wrap items-center gap-1.5">
                  <BellRing className="h-3.5 w-3.5 shrink-0 text-brand-fg" aria-hidden />
                  <Badge tone={meta.tone}>{meta.label}</Badge>
                  {alert.merchant_id && (
                    <span className="truncate font-mono text-xs text-fg">
                      {alert.merchant_id}
                    </span>
                  )}
                </div>
                <p className="mt-1.5 line-clamp-2 text-xs font-medium text-fg">
                  {alert.message || alert.signal_label || "New live alert"}
                </p>
                <p className="mt-1 text-[11px] text-muted">
                  {alert.created_at ? fmtIsoDateTime(alert.created_at) : "Just now"} · Click for
                  details
                </p>
              </button>
              <button
                type="button"
                onClick={() => onDismissToast(alert.alert_id)}
                className="rounded-md p-1 text-muted hover:bg-surface-3 hover:text-fg"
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
          className="inline-flex items-center justify-between gap-2 self-end rounded-full border border-brand/50 bg-surface px-3.5 py-1.5 text-xs font-semibold text-brand-fg shadow-lg hover:bg-surface-2"
        >
          <span>and {overflowCount} more</span>
          <ArrowRight className="h-3.5 w-3.5" aria-hidden />
        </button>
      )}
    </div>
  );
}
