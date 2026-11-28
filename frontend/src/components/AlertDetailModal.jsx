import { Check, CheckCircle2, Loader2, ShieldAlert, Users, X } from "lucide-react";
import { useEffect, useState } from "react";
import { ackAlert } from "../api/client";
import { alertLevelMeta } from "../lib/alerts";
import { CRITICALITY_TONES, fmtDay, fmtIsoDateTime } from "../lib/format";
import ExplainedByBadges from "./ExplainedByBadges";
import { Badge, ErrorBanner } from "./ui";

export default function AlertDetailModal({ alert, onClose, onAcked, onOpenMerchant }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!alert) return;
    const onKey = (e) => {
      if (e.key === "Escape" && !busy) onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [alert, busy, onClose]);

  if (!alert) return null;

  const levelMeta = alertLevelMeta(alert);
  const critTone = CRITICALITY_TONES[alert.criticality] || "slate";

  const handleAck = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await ackAlert(alert.alert_id);
      onAcked?.(alert.alert_id, res);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="no-print fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="alert-detail-title"
      onClick={() => {
        if (!busy) onClose();
      }}
    >
      <div
        className="max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-xl border border-line bg-surface p-5 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={levelMeta.tone}>{levelMeta.label}</Badge>
              {alert.criticality && <Badge tone={critTone}>{alert.criticality}</Badge>}
              {alert.acked && (
                <Badge tone="green">
                  <CheckCircle2 className="h-3 w-3" aria-hidden /> Acknowledged
                </Badge>
              )}
              <ExplainedByBadges item={alert} />
              <span className="font-mono text-xs text-muted">#{alert.alert_id}</span>
            </div>
            <h2 id="alert-detail-title" className="mt-2 text-base font-semibold text-fg">
              {alert.message || alert.signal_label || "Live alert"}
            </h2>
            <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
              {alert.merchant_id &&
                (onOpenMerchant ? (
                  <button
                    type="button"
                    onClick={() => {
                      onClose();
                      onOpenMerchant(alert.merchant_id);
                    }}
                    className="font-mono text-brand-fg hover:underline"
                  >
                    {alert.merchant_id}
                  </button>
                ) : (
                  <span className="font-mono text-fg">{alert.merchant_id}</span>
                ))}
              {alert.category && <span>{alert.category}</span>}
              {alert.day && <span>Day: {fmtDay(alert.day)}</span>}
              {alert.created_at && <span>Triggered: {fmtIsoDateTime(alert.created_at)}</span>}
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="rounded-lg p-1.5 text-muted hover:bg-surface-2 hover:text-fg"
            aria-label="Close alert detail"
          >
            <X className="h-4 w-4" aria-hidden />
          </button>
        </div>

        <div className="mt-4 space-y-3 text-sm">
          {alert.signal_label && (
            <div className="flex items-center gap-2 text-xs text-muted">
              <ShieldAlert className="h-3.5 w-3.5 text-brand-fg" aria-hidden />
              <span>Signal:</span>
              <span className="font-medium text-fg">{alert.signal_label}</span>
              {alert.signal_type && (
                <span className="font-mono text-[11px] text-muted">({alert.signal_type})</span>
              )}
            </div>
          )}

          <div className="rounded-lg border border-line bg-canvas/60 p-3">
            <p className="text-xs font-medium text-muted">Explanation</p>
            <p className="mt-1 text-sm text-fg">
              {alert.explanation || "No additional explanation provided."}
            </p>
          </div>

          <div className="rounded-lg border border-line bg-canvas/60 p-3">
            <p className="text-xs font-medium text-muted">Recommended action</p>
            <p className="mt-1 text-sm text-fg">
              {alert.recommended_action || "Review merchant traffic and monitor payment status."}
            </p>
          </div>

          <div className="flex items-center gap-2 rounded-lg border border-line/70 bg-surface-2/60 px-3 py-2 text-xs text-fg-2">
            <Users className="h-3.5 w-3.5 text-brand-fg" aria-hidden />
            <span className="text-muted">Owner team:</span>
            <span className="font-medium text-fg">{alert.owner_team || "Operations"}</span>
          </div>
        </div>

        {error && <ErrorBanner title="Failed to acknowledge alert" error={error} className="mt-4" />}

        <div className="mt-5 flex flex-wrap items-center justify-end gap-2 border-t border-line pt-4">
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="rounded-lg border border-line bg-surface-2 px-3 py-1.5 text-xs font-medium text-fg hover:bg-surface-3"
          >
            Close
          </button>
          <button
            type="button"
            onClick={handleAck}
            disabled={busy || Boolean(alert.acked)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-brand px-3.5 py-1.5 text-xs font-semibold text-on-brand hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {busy ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />
            ) : (
              <Check className="h-3.5 w-3.5" aria-hidden />
            )}
            {alert.acked ? "Acknowledged" : busy ? "Acknowledging…" : "Acknowledge"}
          </button>
        </div>
      </div>
    </div>
  );
}
