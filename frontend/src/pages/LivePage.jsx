import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Lock,
  PauseCircle,
  Radio,
  RefreshCw,
  RotateCcw,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import {
  closeLiveDay,
  getAlerts,
  getLiveAnomalies,
  getLiveMerchants,
  getLiveStatus,
  getLiveTransactions,
  isAbortError,
  resetLiveData,
} from "../api/client";
import ExplainedByBadges from "../components/ExplainedByBadges";
import LiveCsvUploadPanel from "../components/LiveCsvUploadPanel";
import { Badge, ErrorBanner, KpiCard, Panel, Skeleton } from "../components/ui";
import { useAuth } from "../context/useAuth";
import { alertLevelMeta, merchantLiveStateMeta } from "../lib/alerts";
import {
  CRITICALITY_TONES,
  fmtDay,
  fmtDzd,
  fmtIsoDateTime,
  fmtNum,
  fmtRate,
  fmtTimestamp,
} from "../lib/format";

const POLL_MS = 3000;
const PAGE_SIZE = 25;

export default function LivePage({
  liveTick = 0,
  onSelectAlert,
  onStatusSync,
  onLiveReset,
  onOpenMerchant,
}) {
  const { isSupervisor } = useAuth();

  const [alertStatusFilter, setAlertStatusFilter] = useState("open");
  const [txPage, setTxPage] = useState(1);
  const [reloadTick, setReloadTick] = useState(0);
  const [tabVisible, setTabVisible] = useState(
    () => typeof document === "undefined" || document.visibilityState !== "hidden"
  );

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [statusData, setStatusData] = useState(null);
  const [merchantsData, setMerchantsData] = useState(null);
  const [txData, setTxData] = useState(null);
  const [alertsData, setAlertsData] = useState(null);
  const [anomaliesData, setAnomaliesData] = useState(null);

  const [confirmAction, setConfirmAction] = useState(null); // "close" | "reset" | null
  const [actionBusy, setActionBusy] = useState(false);
  const [actionError, setActionError] = useState(null);
  const [actionInfo, setActionInfo] = useState("");

  useEffect(() => {
    const onVisibility = () => {
      const visible = document.visibilityState !== "hidden";
      setTabVisible(visible);
      if (visible) {
        setReloadTick((t) => t + 1);
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, []);

  const fetchAll = useCallback(
    async (signal) => {
      const [sRes, mRes, tRes, aRes, laRes] = await Promise.all([
        getLiveStatus(signal),
        getLiveMerchants(signal),
        getLiveTransactions({ page: txPage, page_size: PAGE_SIZE }, signal),
        getAlerts({ since_id: 0, status: alertStatusFilter, page_size: 50 }, signal),
        getLiveAnomalies(signal),
      ]);
      return { sRes, mRes, tRes, aRes, laRes };
    },
    [txPage, alertStatusFilter]
  );

  useEffect(() => {
    const controller = new AbortController();
    fetchAll(controller.signal)
      .then(({ sRes, mRes, tRes, aRes, laRes }) => {
        if (controller.signal.aborted) return;
        setStatusData(sRes);
        setMerchantsData(mRes);
        setTxData(tRes);
        setAlertsData(aRes);
        setAnomaliesData(laRes);
        setError(null);
        setLoading(false);
        onStatusSync?.(sRes);
      })
      .catch((err) => {
        if (!isAbortError(err)) {
          setError(err);
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [fetchAll, reloadTick, liveTick, onStatusSync]);

  useEffect(() => {
    if (!tabVisible) return undefined;
    const controller = new AbortController();
    const timer = setInterval(() => {
      fetchAll(controller.signal)
        .then(({ sRes, mRes, tRes, aRes, laRes }) => {
          if (controller.signal.aborted) return;
          setStatusData(sRes);
          setMerchantsData(mRes);
          setTxData(tRes);
          setAlertsData(aRes);
          setAnomaliesData(laRes);
          setError(null);
          onStatusSync?.(sRes);
        })
        .catch((err) => {
          if (!isAbortError(err)) {
            setError(err);
          }
        });
    }, POLL_MS);

    return () => {
      controller.abort();
      clearInterval(timer);
    };
  }, [tabVisible, fetchAll, onStatusSync]);

  const handleConfirmAction = async () => {
    if (!confirmAction || !isSupervisor) return;
    setActionBusy(true);
    setActionError(null);
    setActionInfo("");
    try {
      if (confirmAction === "close") {
        await closeLiveDay();
        setActionInfo("Live day closed and day-result alerts evaluated.");
        setReloadTick((t) => t + 1);
      } else if (confirmAction === "reset") {
        await resetLiveData();
        setTxPage(1);
        setActionInfo("Live data cleared.");
        onLiveReset?.();
        setReloadTick((t) => t + 1);
      }
      setConfirmAction(null);
    } catch (err) {
      setActionError(err);
    } finally {
      setActionBusy(false);
    }
  };

  const merchants = merchantsData?.items || [];
  const alerts = alertsData?.items || [];
  const liveAnomalies = anomaliesData?.items || [];
  const transactions = txData?.items || [];
  const totalTx = txData?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(totalTx / PAGE_SIZE));

  const isEmptyLive =
    !loading &&
    !error &&
    statusData &&
    statusData.current_day == null &&
    (statusData.payments_today ?? 0) === 0 &&
    (statusData.payments_total ?? 0) === 0 &&
    totalTx === 0;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-lg font-semibold text-slate-50">Live Operations Monitor</h1>
            {tabVisible ? (
              <Badge tone="green">
                <Radio className="h-3 w-3 animate-pulse" aria-hidden />
                Polling 3s
              </Badge>
            ) : (
              <Badge tone="slate">
                <PauseCircle className="h-3 w-3" aria-hidden />
                Paused (tab hidden)
              </Badge>
            )}
          </div>
          <p className="mt-0.5 text-xs text-mist">
            Incoming live stream separate from official batch history; day-level signals confirm at
            day close.
          </p>
        </div>

        <button
          type="button"
          onClick={() => setReloadTick((t) => t + 1)}
          className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-ink-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-ink-700"
        >
          <RefreshCw className="h-3.5 w-3.5 text-brass" aria-hidden />
          Refresh now
        </button>
      </div>

      {error && (
        <ErrorBanner
          title="Unable to load live stream"
          error={error}
          onRetry={() => setReloadTick((t) => t + 1)}
        />
      )}

      {/* Status strip */}
      {loading && !statusData ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-24" />
          ))}
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <KpiCard
            label="Current live day"
            value={statusData?.current_day ? fmtDay(statusData.current_day) : "No open day"}
            hint={statusData?.current_day || "Waiting for payments"}
          />
          <KpiCard
            label="Last received"
            value={statusData?.last_received_at ? fmtIsoDateTime(statusData.last_received_at) : "—"}
          />
          <KpiCard
            label="Payments today"
            value={fmtNum(statusData?.payments_today ?? 0)}
            hint={`Total live: ${fmtNum(statusData?.payments_total ?? 0)}`}
          />
          <KpiCard
            label="Closed through"
            value={statusData?.closed_through ? fmtDay(statusData.closed_through) : "None yet"}
            hint={statusData?.closed_through || "No closed live days"}
          />
          <KpiCard
            label="Open alerts"
            value={fmtNum(statusData?.open_alerts ?? 0)}
            tone={(statusData?.open_alerts ?? 0) > 0 ? "red" : undefined}
          />
        </div>
      )}

      {/* Supervisor controls & CSV upload */}
      {isSupervisor && (
        <div className="space-y-4">
          <Panel
            title="Supervisor live controls"
            subtitle="Close the active live day to evaluate final day results, or clear the live buffer."
            action={
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setActionError(null);
                    setActionInfo("");
                    setConfirmAction("close");
                  }}
                  disabled={actionBusy || !statusData?.current_day}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-amber-400/40 bg-amber-500/15 px-3 py-1.5 text-xs font-semibold text-amber-200 hover:bg-amber-500/25 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <Lock className="h-3.5 w-3.5" aria-hidden />
                  Close day
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setActionError(null);
                    setActionInfo("");
                    setConfirmAction("reset");
                  }}
                  disabled={actionBusy}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-rose-400/40 bg-rose-500/15 px-3 py-1.5 text-xs font-semibold text-rose-200 hover:bg-rose-500/25 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <RotateCcw className="h-3.5 w-3.5" aria-hidden />
                  Reset live data
                </button>
              </div>
            }
          >
            {actionError && (
              <ErrorBanner title="Live action failed" error={actionError} className="mb-3" />
            )}
            {actionInfo && (
              <p className="mb-3 flex items-center gap-1.5 text-xs text-emerald-300">
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden />
                {actionInfo}
              </p>
            )}
            {confirmAction ? (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-400/40 bg-amber-500/10 px-4 py-3 text-xs">
                <div className="flex items-center gap-2 text-amber-100">
                  <AlertTriangle className="h-4 w-4 shrink-0 text-amber-300" aria-hidden />
                  <span>
                    {confirmAction === "close"
                      ? `Confirm closing live day ${statusData?.current_day || ""}? This computes final day_result alerts.`
                      : "Confirm resetting all live transactions, merchant counters, and alerts? This cannot be undone."}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setConfirmAction(null)}
                    disabled={actionBusy}
                    className="rounded-lg border border-line bg-ink-800 px-3 py-1.5 font-medium text-slate-200 hover:bg-ink-700"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    onClick={handleConfirmAction}
                    disabled={actionBusy}
                    className="rounded-lg bg-brass px-3 py-1.5 font-semibold text-ink-950 hover:brightness-110 disabled:opacity-60"
                  >
                    {actionBusy
                      ? "Working…"
                      : confirmAction === "close"
                        ? "Confirm close day"
                        : "Confirm reset"}
                  </button>
                </div>
              </div>
            ) : (
              <p className="text-xs text-mist">
                Actions require confirmation before modifying live state.
              </p>
            )}
          </Panel>

          <LiveCsvUploadPanel
            onUploaded={() => {
              setTxPage(1);
              setReloadTick((t) => t + 1);
            }}
          />
        </div>
      )}

      {isEmptyLive ? (
        <Panel title="Live feed">
          <div className="flex flex-col items-center justify-center py-10 text-center">
            <Radio className="h-8 w-8 text-slate-500" aria-hidden />
            <p className="mt-3 text-sm font-medium text-slate-200">No live data received yet.</p>
            <p className="mt-1 max-w-md text-xs text-mist">
              {isSupervisor
                ? "Upload a payment CSV above or wait for incoming events to begin live monitoring."
                : "Waiting for incoming payments or supervisor CSV ingestion."}
            </p>
          </div>
        </Panel>
      ) : null}

      {/* Current Alerts */}
      <Panel
        title="Current alerts"
        subtitle="Click any alert to inspect explanation, recommended action, and acknowledge."
        action={
          <div className="inline-flex rounded-lg border border-line bg-ink-950 p-0.5 text-xs">
            {["open", "all"].map((opt) => (
              <button
                key={opt}
                type="button"
                onClick={() => setAlertStatusFilter(opt)}
                className={`rounded-md px-2.5 py-1 capitalize transition ${
                  alertStatusFilter === opt
                    ? "bg-ink-700 font-medium text-slate-100"
                    : "text-mist hover:text-slate-100"
                }`}
              >
                {opt}
              </button>
            ))}
          </div>
        }
      >
        {loading && !alertsData ? (
          <Skeleton className="h-32" />
        ) : alerts.length === 0 ? (
          <p className="py-4 text-center text-xs text-mist">
            {alertStatusFilter === "open"
              ? "No unacknowledged alerts right now."
              : "No alerts recorded yet."}
          </p>
        ) : (
          <div className="divide-y divide-line/70">
            {alerts.map((alert) => {
              const levelMeta = alertLevelMeta(alert);
              const critTone = CRITICALITY_TONES[alert.criticality] || "slate";
              return (
                <button
                  key={alert.alert_id}
                  type="button"
                  onClick={() => onSelectAlert?.(alert)}
                  className="flex w-full flex-wrap items-center justify-between gap-3 py-3 text-left transition hover:bg-ink-800/40"
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone={levelMeta.tone}>{levelMeta.label}</Badge>
                      {alert.criticality && <Badge tone={critTone}>{alert.criticality}</Badge>}
                      {alert.acked && <Badge tone="green">Acknowledged</Badge>}
                      <ExplainedByBadges item={alert} />
                      {alert.merchant_id && (
                        <span className="font-mono text-xs text-slate-200">{alert.merchant_id}</span>
                      )}
                      {alert.category && (
                        <span className="text-xs text-mist">{alert.category}</span>
                      )}
                    </div>
                    <p className="text-sm font-medium text-slate-100">
                      {alert.message || alert.signal_label}
                    </p>
                    <p className="text-xs text-mist">
                      Owner: <span className="text-slate-300">{alert.owner_team || "Operations"}</span>
                      {alert.created_at ? ` · ${fmtIsoDateTime(alert.created_at)}` : ""}
                    </p>
                  </div>
                  <span className="text-xs font-medium text-brass">Inspect →</span>
                </button>
              );
            })}
          </div>
        )}
      </Panel>

      {/* Merchants of today */}
      {!isEmptyLive && (
        <Panel
          title="Merchants of today"
          subtitle={
            merchantsData?.day
              ? `Observed vs expected for ${fmtDay(merchantsData.day)}.`
              : "Observed live payment counts compared against expected baseline for the active day."
          }
        >
          {loading && !merchantsData ? (
            <Skeleton className="h-36" />
          ) : merchants.length === 0 ? (
            <p className="py-4 text-center text-xs text-mist">
              No active merchant totals for the current day.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[540px] text-left text-xs">
                <thead className="border-b border-line text-mist">
                  <tr>
                    <th className="py-2 pr-3 font-medium">Merchant</th>
                    <th className="px-3 py-2 font-medium">Category</th>
                    <th className="px-3 py-2 text-right font-medium">Observed</th>
                    <th className="px-3 py-2 text-right font-medium">Expected</th>
                    <th className="px-3 py-2 text-right font-medium">Declined rate</th>
                    <th className="py-2 pl-3 font-medium">State</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line/60">
                  {merchants.map((m) => {
                    const st = merchantLiveStateMeta(m.state);
                    return (
                      <tr key={m.merchant_id} className="hover:bg-ink-800/30">
                        <td className="py-2.5 pr-3 font-mono">
                          {onOpenMerchant ? (
                            <button
                              type="button"
                              onClick={() => onOpenMerchant(m.merchant_id)}
                              className="text-brass hover:underline"
                            >
                              {m.merchant_id}
                            </button>
                          ) : (
                            <span className="text-slate-100">{m.merchant_id}</span>
                          )}
                        </td>
                        <td className="px-3 py-2.5 text-slate-300">{m.category || "—"}</td>
                        <td className="px-3 py-2.5 text-right font-mono text-slate-100">
                          {fmtNum(m.payments_today)}
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono text-mist">
                          {fmtNum(m.expected_today)}
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono text-slate-200">
                          {fmtRate(m.declined_rate)}
                        </td>
                        <td className="py-2.5 pl-3">
                          <Badge tone={st.tone}>{st.label}</Badge>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      )}

      {/* Latest live payments */}
      {!isEmptyLive && (
        <Panel
          title="Latest live payments"
          subtitle={`Showing ${fmtNum(transactions.length)} of ${fmtNum(totalTx)} received live payments (tokenized card_ref only).`}
          action={
            totalPages > 1 ? (
              <div className="flex items-center gap-2 text-xs">
                <button
                  type="button"
                  onClick={() => setTxPage((p) => Math.max(1, p - 1))}
                  disabled={txPage <= 1}
                  className="rounded-lg border border-line bg-ink-800 p-1 text-slate-200 hover:bg-ink-700 disabled:opacity-40"
                  aria-label="Previous page"
                >
                  <ChevronLeft className="h-4 w-4" aria-hidden />
                </button>
                <span className="font-mono text-mist">
                  Page {txPage} / {totalPages}
                </span>
                <button
                  type="button"
                  onClick={() => setTxPage((p) => Math.min(totalPages, p + 1))}
                  disabled={txPage >= totalPages}
                  className="rounded-lg border border-line bg-ink-800 p-1 text-slate-200 hover:bg-ink-700 disabled:opacity-40"
                  aria-label="Next page"
                >
                  <ChevronRight className="h-4 w-4" aria-hidden />
                </button>
              </div>
            ) : null
          }
        >
          {loading && !txData ? (
            <Skeleton className="h-40" />
          ) : transactions.length === 0 ? (
            <p className="py-4 text-center text-xs text-mist">No live payments received yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[540px] text-left text-xs">
                <thead className="border-b border-line text-mist">
                  <tr>
                    <th className="py-2 pr-3 font-medium">Timestamp</th>
                    <th className="px-3 py-2 font-medium">Merchant</th>
                    <th className="px-3 py-2 font-medium">Card Ref</th>
                    <th className="px-3 py-2 text-right font-medium">Amount</th>
                    <th className="px-3 py-2 font-medium">Channel</th>
                    <th className="px-3 py-2 font-medium">Status</th>
                    <th className="py-2 pl-3 font-medium">Category</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line/60">
                  {transactions.map((tx, idx) => {
                    const st = String(tx.status || "").toLowerCase();
                    const statusTone =
                      st === "approved" || st === "completed"
                        ? "green"
                        : st === "declined" || st === "failed"
                          ? "red"
                          : "amber";
                    return (
                      <tr key={`${tx.ts}-${tx.card_ref}-${idx}`} className="hover:bg-ink-800/30">
                        <td className="py-2 pr-3 font-mono text-slate-300">
                          {fmtTimestamp(tx.ts)}
                        </td>
                        <td className="px-3 py-2 font-mono text-slate-100">{tx.merchant_id}</td>
                        <td className="px-3 py-2 font-mono text-mist">{tx.card_ref || "—"}</td>
                        <td className="px-3 py-2 text-right font-mono text-slate-100">
                          <span>{fmtDzd(tx.amount)}</span>
                          {tx.amount_valid === false && (
                            <span className="ml-1.5 text-[10px] text-amber-300">(invalid)</span>
                          )}
                        </td>
                        <td className="px-3 py-2 text-slate-300">{tx.channel || "—"}</td>
                        <td className="px-3 py-2">
                          <Badge tone={statusTone}>{tx.status || "—"}</Badge>
                        </td>
                        <td className="py-2 pl-3 text-slate-300">{tx.category || "—"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      )}

      {/* Closed-day live anomalies (GET /api/v1/live/anomalies) */}
      {!isEmptyLive && (
        <Panel
          title="Closed-day live anomalies"
          subtitle={
            anomaliesData?.closed_through
              ? `Final day results evaluated through ${fmtDay(anomaliesData.closed_through)}.`
              : "Final day results appear once a live day closes."
          }
        >
          {loading && !anomaliesData ? (
            <Skeleton className="h-28" />
          ) : liveAnomalies.length === 0 ? (
            <p className="py-4 text-center text-xs text-mist">
              No closed-day live anomalies recorded yet.
            </p>
          ) : (
            <div className="divide-y divide-line/70">
              {liveAnomalies.map((anom) => (
                <div key={anom.anomaly_id} className="space-y-1.5 py-3 text-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={CRITICALITY_TONES[anom.criticality] || "slate"}>
                      {anom.criticality}
                    </Badge>
                    <ExplainedByBadges item={anom} />
                    <span className="font-semibold text-slate-100">{anom.signal_label}</span>
                    {anom.merchant_id &&
                      (onOpenMerchant ? (
                        <button
                          type="button"
                          onClick={() => onOpenMerchant(anom.merchant_id)}
                          className="font-mono text-brass hover:underline"
                        >
                          {anom.merchant_id}
                        </button>
                      ) : (
                        <span className="font-mono text-slate-200">{anom.merchant_id}</span>
                      ))}
                    {anom.day && <span className="text-mist">· {fmtDay(anom.day)}</span>}
                  </div>
                  {anom.explanation && <p className="text-slate-300">{anom.explanation}</p>}
                  <p className="text-mist">
                    Action: <span className="text-slate-200">{anom.recommended_action}</span> · Team:{" "}
                    <span className="text-slate-200">{anom.owner_team}</span>
                  </p>
                </div>
              ))}
            </div>
          )}
        </Panel>
      )}
    </div>
  );
}
