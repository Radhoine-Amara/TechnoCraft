import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Clock,
  ExternalLink,
  Info,
  Loader2,
  MessageSquarePlus,
  User,
  Wrench,
  X,
} from "lucide-react";
import { getIncidentDetail, isAbortError, postIncidentAction } from "../api/client";
import { useAuth } from "../context/useAuth";
import ExplainedByBadges from "./ExplainedByBadges";
import MerchantContactCard from "./MerchantContactCard";
import { Badge, ErrorBanner, Skeleton } from "./ui";
import {
  CRITICALITY_TONES,
  GROUP_BY_LABELS,
  PHASE_META,
  fmtDay,
  fmtDzd,
  fmtIsoDateTime,
  fmtMetric,
  fmtNum,
} from "../lib/format";

const NOTE_MAX_LEN = 500;

export default function IncidentDetailDrawer({
  incidentId,
  asOf = "",
  onClose,
  onActionSuccess,
  onOpenMerchant,
  onOpenAnomaly,
}) {
  const [reloadTick, setReloadTick] = useState(0);
  const [detailRes, setDetailRes] = useState({ key: "", data: null, error: null });
  const [note, setNote] = useState("");
  const [busyAction, setBusyAction] = useState(null); // "ack" | "note" | null
  const [actionError, setActionError] = useState("");
  const [actionNotice, setActionNotice] = useState("");
  const { isSupervisor, isManager, category: myCategory, openSignIn } = useAuth();

  const open = Boolean(incidentId);
  const detailKey = incidentId ? `${incidentId}|${asOf}|${reloadTick}` : "";

  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && open && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  useEffect(() => {
    if (!incidentId) return;
    const controller = new AbortController();
    getIncidentDetail(incidentId, asOf ? { as_of: asOf } : undefined, controller.signal)
      .then((data) => setDetailRes({ key: detailKey, data, error: null }))
      .catch((err) => {
        if (!isAbortError(err)) setDetailRes({ key: detailKey, data: null, error: err });
      });
    return () => controller.abort();
  }, [incidentId, asOf, detailKey]);

  const reloadDetail = useCallback(() => setReloadTick((t) => t + 1), []);

  async function handleAck() {
    if (!incidentId || busyAction) return;
    setBusyAction("ack");
    setActionError("");
    setActionNotice("");
    try {
      await postIncidentAction(incidentId, { action: "ack" });
      setActionNotice("Incident acknowledged.");
      reloadDetail();
      onActionSuccess?.();
    } catch (err) {
      setActionError(err?.message || "Failed to acknowledge incident.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleAddNote(e) {
    e.preventDefault();
    const trimmed = note.trim();
    if (!incidentId || !trimmed || trimmed.length > NOTE_MAX_LEN || busyAction) return;
    setBusyAction("note");
    setActionError("");
    setActionNotice("");
    try {
      await postIncidentAction(incidentId, { action: "note", note: trimmed });
      setNote("");
      setActionNotice("Operator note saved.");
      reloadDetail();
      onActionSuccess?.();
    } catch (err) {
      if (err?.status === 422) {
        setActionError(
          err.message ||
            "Note rejected: remove any card numbers, disallowed vocabulary, or keep within 500 characters."
        );
      } else {
        setActionError(err?.message || "Failed to save note.");
      }
    } finally {
      setBusyAction(null);
    }
  }

  const loading = open && detailRes.key !== detailKey;
  const detail = detailRes.key === detailKey ? detailRes.data : detailRes.data;
  const phase = detail ? PHASE_META[detail.phase] ?? { tone: "slate", label: detail.phase } : null;
  const remaining = NOTE_MAX_LEN - note.length;
  // Same rule as the API: the supervisor, or a manager when every merchant is in their category.
  const signedIn = isSupervisor || isManager;
  const incidentCategories = [...new Set((detail?.members ?? []).map((m) => m.category))].sort();
  const canAct =
    isSupervisor || (isManager && incidentCategories.length === 1 && incidentCategories[0] === myCategory);

  return (
    <>
      {open && <div className="no-print fixed inset-0 z-40 bg-black/60" onClick={onClose} aria-hidden />}
      <aside
        role="dialog"
        aria-label="Incident detail"
        aria-hidden={!open}
        inert={!open}
        className={`no-print fixed right-0 top-0 z-50 flex h-full w-full max-w-2xl flex-col border-l border-line bg-surface shadow-2xl transition-transform duration-200 ${
          open ? "translate-x-0" : "translate-x-full"
        }`}
      >
        <header className="flex items-start justify-between gap-3 border-b border-line px-5 py-4">
          <div className="min-w-0">
            <p className="text-xs text-muted">
              Incident detail · {incidentId || "—"}
              {asOf ? ` · as of ${asOf}` : ""}
            </p>
            <h2 className="mt-0.5 truncate text-base font-semibold text-fg">
              {detail ? `#${detail.rank} · ${detail.title}` : "Loading incident…"}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close incident detail"
            className="rounded-lg p-1.5 text-muted hover:bg-surface-2 hover:text-fg"
          >
            <X className="h-5 w-5" />
          </button>
        </header>

        <div className="flex-1 space-y-5 overflow-y-auto p-5">
          {detailRes.error ? (
            <ErrorBanner title="Failed to load incident detail" error={detailRes.error} onRetry={reloadDetail} />
          ) : loading && !detail ? (
            <div className="space-y-4">
              <Skeleton className="h-28" />
              <Skeleton className="h-36" />
              <Skeleton className="h-44" />
            </div>
          ) : detail ? (
            <>
              <section className="rounded-xl border border-line bg-surface-2/70 p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone="slate">Rank #{detail.rank}</Badge>
                  <Badge tone={detail.status === "Active" ? "red" : "green"}>
                    {detail.status === "Active" ? (
                      <AlertTriangle className="h-3 w-3" aria-hidden />
                    ) : (
                      <CheckCircle2 className="h-3 w-3" aria-hidden />
                    )}
                    {detail.status}
                  </Badge>
                  {detail.status === "Active" && phase && (
                    <Badge tone={phase.tone}>Phase: {phase.label}</Badge>
                  )}
                  <Badge tone={CRITICALITY_TONES[detail.criticality] ?? "slate"}>{detail.criticality}</Badge>
                  {detail.acked && (
                    <Badge tone="blue">
                      <Check className="h-3 w-3" aria-hidden />
                      Acknowledged
                    </Badge>
                  )}
                  <ExplainedByBadges item={detail} />
                </div>

                <p className="mt-2 text-xs text-muted">
                  Grouped by {GROUP_BY_LABELS[detail.group_by] || detail.group_by}:{" "}
                  <strong className="text-fg">{detail.group_label}</strong> ·{" "}
                  {fmtDay(detail.start_day)} – {fmtDay(detail.end_day)} · {detail.n_merchants} merchants ·{" "}
                  {detail.n_member_days} merchant-days
                </p>

                <dl className="mt-3 space-y-1.5 rounded-lg bg-canvas/60 p-3 text-sm">
                  <div className="flex gap-2">
                    <User className="mt-0.5 h-4 w-4 shrink-0 text-muted" aria-hidden />
                    <dt className="sr-only">Owner team</dt>
                    <dd>
                      <span className="text-muted">Owner team: </span>
                      {detail.owner_team || "Unassigned"}
                    </dd>
                  </div>
                  <div className="flex gap-2">
                    <Wrench className="mt-0.5 h-4 w-4 shrink-0 text-brand-fg" aria-hidden />
                    <dt className="sr-only">First action</dt>
                    <dd>
                      <span className="text-muted">Recommended first step: </span>
                      {detail.first_action || "Inspect member merchant-days below."}
                    </dd>
                  </div>
                </dl>
                <div className="mt-3 grid gap-2 sm:grid-cols-2">
                  {(detail.merchants || []).slice(0, 5).map((mid) => (
                    <MerchantContactCard key={mid} merchantId={mid} compact />
                  ))}
                </div>
              </section>

              <section className="rounded-xl border border-line bg-surface-2/50 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-semibold text-fg">Why this rank</h3>
                    <p className="text-xs text-muted">
                      Priority score = impact × severity × confidence × urgency × actionability
                    </p>
                  </div>
                  <span className="rounded-lg bg-canvas px-2.5 py-1 text-sm font-semibold text-brand-fg">
                    Score: {fmtNum(detail.priority_score)}
                  </span>
                </div>

                <dl className="mt-3 grid grid-cols-2 gap-2 text-xs sm:grid-cols-5">
                  <div className="rounded-lg bg-canvas/70 p-2.5">
                    <dt className="text-muted">Impact at risk</dt>
                    <dd className="mt-1 text-sm font-semibold text-fg">
                      {fmtDzd(detail.priority_components.impact_dzd_at_risk)}
                    </dd>
                  </div>
                  <div className="rounded-lg bg-canvas/70 p-2.5">
                    <dt className="text-muted">Severity</dt>
                    <dd className="mt-1 text-sm font-semibold text-fg">
                      {fmtMetric(detail.priority_components.severity, 2)}
                    </dd>
                  </div>
                  <div className="rounded-lg bg-canvas/70 p-2.5">
                    <dt className="text-muted">Confidence</dt>
                    <dd className="mt-1 text-sm font-semibold text-fg">
                      {fmtMetric(detail.priority_components.confidence, 2)}
                    </dd>
                  </div>
                  <div className="rounded-lg bg-canvas/70 p-2.5">
                    <dt className="text-muted">Urgency</dt>
                    <dd className="mt-1 text-sm font-semibold text-fg">
                      {fmtMetric(detail.priority_components.urgency, 2)}
                    </dd>
                  </div>
                  <div className="rounded-lg bg-canvas/70 p-2.5">
                    <dt className="text-muted">Actionability</dt>
                    <dd className="mt-1 text-sm font-semibold text-fg">
                      {fmtMetric(detail.priority_components.actionability, 2)}
                    </dd>
                  </div>
                </dl>
              </section>

              <section className="rounded-xl border border-line bg-surface-2/50 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-sm font-semibold text-fg">Operator actions</h3>
                      {asOf && <Badge tone="amber">Latest run (not replayed)</Badge>}
                    </div>
                    <p className="text-xs text-muted">
                      The status changes to Recovered on its own when the data is back to normal. Acknowledge
                      to show the team someone is on it, or record a note.
                    </p>
                  </div>
                  {canAct && (
                  <button
                    type="button"
                    onClick={handleAck}
                    disabled={detail.acked || busyAction !== null}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                      detail.acked
                        ? "border border-success/30 bg-success/15 text-success-fg"
                        : "bg-brand text-on-brand hover:brightness-110 disabled:opacity-50"
                    }`}
                  >
                    {busyAction === "ack" ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />
                    ) : (
                      <Check className="h-3.5 w-3.5" aria-hidden />
                    )}
                    {detail.acked ? "Acknowledged" : "Acknowledge"}
                  </button>
                  )}
                  {!canAct && detail.acked && <Badge tone="green">Acknowledged</Badge>}
                </div>

                {!signedIn && (
                  <p className="mt-3 text-xs text-muted">
                    <button type="button" onClick={openSignIn} className="font-medium text-brand hover:underline">
                      Sign in
                    </button>{" "}
                    to acknowledge this incident or add a note.
                  </p>
                )}
                {signedIn && !canAct && (
                  <p className="mt-3 text-xs text-muted">
                    Only the supervisor or the manager of {incidentCategories.join(", ")} can act on this
                    incident.
                  </p>
                )}

                {canAct && (
                <form onSubmit={handleAddNote} className="mt-3 space-y-2">
                  <label className="block text-xs text-muted">
                    Add operational note (no card numbers or disallowed wording)
                    <textarea
                      rows={3}
                      maxLength={NOTE_MAX_LEN}
                      value={note}
                      onChange={(e) => {
                        setNote(e.target.value);
                        if (actionError) setActionError("");
                      }}
                      placeholder="Document triage findings or next follow-up…"
                      className="mt-1 w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-fg placeholder:text-subtle"
                    />
                  </label>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className={`text-xs ${remaining < 40 ? "text-warning-fg" : "text-muted"}`}>
                      {note.length} / {NOTE_MAX_LEN} characters
                    </span>
                    <button
                      type="submit"
                      disabled={!note.trim() || note.length > NOTE_MAX_LEN || busyAction !== null}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface-3 px-3 py-1.5 text-xs font-medium text-fg hover:bg-surface-3/80 disabled:opacity-40"
                    >
                      {busyAction === "note" ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />
                      ) : (
                        <MessageSquarePlus className="h-3.5 w-3.5" aria-hidden />
                      )}
                      Add Note
                    </button>
                  </div>
                </form>
                )}

                {actionError && (
                  <div
                    role="alert"
                    className="mt-2 flex items-start gap-2 rounded-lg border border-critical/30 bg-critical/10 px-3 py-2 text-xs text-critical-fg"
                  >
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-critical-fg" aria-hidden />
                    <span>{actionError}</span>
                  </div>
                )}
                {actionNotice && !actionError && (
                  <p className="mt-2 flex items-center gap-1.5 text-xs text-success-fg">
                    <Info className="h-3.5 w-3.5" aria-hidden />
                    {actionNotice}
                  </p>
                )}

                {detail.actions?.length > 0 && (
                  <ul className="mt-3 space-y-2 border-t border-line pt-3">
                    {detail.actions.map((a) => (
                      <li key={a.id} className="rounded-lg bg-canvas/60 px-3 py-2 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <Badge tone={a.action === "ack" ? "blue" : "slate"}>
                            {a.action === "ack" ? "Acknowledged" : "Note"}
                          </Badge>
                          <span className="inline-flex items-center gap-1 text-[11px] text-muted">
                            <Clock className="h-3 w-3" aria-hidden />
                            {fmtIsoDateTime(a.at)}
                            {a.by && <> · {a.by}</>}
                          </span>
                        </div>
                        {a.note && <p className="mt-1.5 text-sm text-fg">{a.note}</p>}
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="rounded-xl border border-line bg-surface-2/50 p-4">
                <h3 className="text-sm font-semibold text-fg">
                  Member merchant-days ({detail.members?.length ?? 0})
                </h3>
                <div className="mt-3 overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="text-muted">
                      <tr className="border-b border-line">
                        <th className="py-1.5 pr-2 font-medium">Merchant</th>
                        <th className="py-1.5 pr-2 font-medium">Day</th>
                        <th className="py-1.5 pr-2 font-medium">Signal</th>
                        <th className="py-1.5 pr-2 text-right font-medium">Obs / Exp</th>
                        <th className="py-1.5 pr-2 text-right font-medium">Impact</th>
                        <th className="py-1.5 text-right font-medium">Inspect</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line">
                      {(detail.members ?? []).map((m) => (
                        <tr key={m.anomaly_id}>
                          <td className="py-2 pr-2">
                            <button
                              type="button"
                              onClick={() => {
                                onClose();
                                onOpenMerchant?.(m.merchant_id);
                              }}
                              className="font-medium text-info-fg hover:underline"
                            >
                              {m.merchant_id}
                            </button>
                          </td>
                          <td className="py-2 pr-2">{fmtDay(m.day)}</td>
                          <td className="py-2 pr-2">
                            <span className="text-fg">{m.signal_label}</span>
                            {(m.explained_by?.length > 0 || m.original_criticality) && (
                              <div className="mt-1 flex flex-wrap gap-1">
                                <ExplainedByBadges item={m} />
                              </div>
                            )}
                          </td>
                          <td className="py-2 pr-2 text-right">
                            {fmtNum(m.observed_tx)} / {m.expected_tx == null ? "—" : fmtNum(m.expected_tx)}
                          </td>
                          <td className="py-2 pr-2 text-right">{fmtDzd(m.impact_dzd)}</td>
                          <td className="py-2 text-right">
                            <button
                              type="button"
                              onClick={() => {
                                onClose();
                                onOpenAnomaly?.(m.anomaly_id);
                              }}
                              className="inline-flex items-center gap-1 rounded border border-line px-2 py-0.5 text-[11px] text-muted hover:bg-surface-3 hover:text-fg"
                            >
                              Anomaly
                              <ExternalLink className="h-3 w-3" aria-hidden />
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>

              {detail.timeline?.length > 0 && (
                <section className="rounded-xl border border-line bg-surface-2/50 p-4">
                  <h3 className="text-sm font-semibold text-fg">Daily progression</h3>
                  <div className="mt-2 overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead className="text-muted">
                        <tr className="border-b border-line">
                          <th className="py-1.5 pr-2 font-medium">Day</th>
                          <th className="py-1.5 pr-2 text-right font-medium">Merchants</th>
                          <th className="py-1.5 pr-2 text-right font-medium">Observed txns</th>
                          <th className="py-1.5 text-right font-medium">Expected txns</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-line">
                        {detail.timeline.map((t) => (
                          <tr key={t.day}>
                            <td className="py-1.5 pr-2">{fmtDay(t.day)}</td>
                            <td className="py-1.5 pr-2 text-right">{fmtNum(t.n_merchants)}</td>
                            <td className="py-1.5 pr-2 text-right">{fmtNum(t.observed_tx)}</td>
                            <td className="py-1.5 text-right">{fmtNum(t.expected_tx)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}
            </>
          ) : null}
        </div>
      </aside>
    </>
  );
}
