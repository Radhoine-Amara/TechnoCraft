import { useCallback, useEffect, useMemo, useState } from "react";
import { CheckCircle2, Download, Loader2, Lock, Play, RefreshCw, Search, ShieldAlert } from "lucide-react";
import {
  downloadPredictionsCsv,
  getDataQuality,
  getForecastBacktest,
  getModelReport,
  getTraceability,
  isAbortError,
} from "../api/client";
import { useAuth } from "../context/useAuth";
import { Badge, ErrorBanner, KpiCard, Panel, Skeleton } from "../components/ui";
import { fmtIsoDateTime, fmtMetric, fmtNum, fmtPctValue, fmtRate } from "../lib/format";

const RUN_STATE_TONE = {
  idle: "slate",
  running: "blue",
  succeeded: "green",
  failed: "red",
};

const ISSUE_ACTION_TONE = {
  dropped: "red",
  fixed: "amber",
  flagged: "blue",
};

export default function GovernancePage({
  pipelineState,
  onStartPipeline,
  onRefreshPipeline,
  refreshTick = 0,
}) {
  const { isSupervisor, openSignIn } = useAuth();
  const [reloadTick, setReloadTick] = useState(0);
  const [reqSearch, setReqSearch] = useState("");
  const [modelRes, setModelRes] = useState({ key: "", data: null, error: null });
  const [qualityRes, setQualityRes] = useState({ key: "", data: null, error: null });
  const [backtestRes, setBacktestRes] = useState({ key: "", data: null, error: null });
  const [traceRes, setTraceRes] = useState({ key: "", data: null, error: null });
  const [exportState, setExportState] = useState({ busy: false, error: "", info: "" });

  const key = `${reloadTick}|${refreshTick}`;

  useEffect(() => {
    const controller = new AbortController();
    Promise.allSettled([
      getModelReport(controller.signal),
      getDataQuality(controller.signal),
      getForecastBacktest(controller.signal),
      getTraceability(controller.signal),
    ]).then(([mRes, qRes, bRes, tRes]) => {
      if (controller.signal.aborted) return;

      if (mRes.status === "fulfilled") {
        setModelRes({ key, data: mRes.value, error: null });
      } else if (!isAbortError(mRes.reason)) {
        setModelRes({ key, data: null, error: mRes.reason });
      }

      if (qRes.status === "fulfilled") {
        setQualityRes({ key, data: qRes.value, error: null });
      } else if (!isAbortError(qRes.reason)) {
        setQualityRes({ key, data: null, error: qRes.reason });
      }

      if (bRes.status === "fulfilled") {
        setBacktestRes({ key, data: bRes.value, error: null });
      } else if (!isAbortError(bRes.reason)) {
        setBacktestRes({ key, data: null, error: bRes.reason });
      }

      if (tRes.status === "fulfilled") {
        setTraceRes({ key, data: tRes.value, error: null });
      } else if (!isAbortError(tRes.reason)) {
        setTraceRes({ key, data: null, error: tRes.reason });
      }
    });
    return () => controller.abort();
  }, [key]);

  const handleExport = useCallback(async () => {
    setExportState({ busy: true, error: "", info: "" });
    try {
      const { filename, sha256 } = await downloadPredictionsCsv();
      setExportState({
        busy: false,
        error: "",
        info: sha256 ? `Downloaded ${filename} (SHA-256: ${sha256.slice(0, 12)}…)` : `Downloaded ${filename}`,
      });
    } catch (err) {
      setExportState({ busy: false, error: err?.message || "Failed to export predictions CSV.", info: "" });
    }
  }, []);

  const modelLoading = modelRes.key !== key;
  const qualityLoading = qualityRes.key !== key;
  const backtestLoading = backtestRes.key !== key;
  const traceLoading = traceRes.key !== key;

  const model = modelRes.data;
  const quality = qualityRes.data;
  const backtest = backtestRes.data;
  const trace = traceRes.data;

  const currentRun = pipelineState.data?.current;
  const runs = pipelineState.data?.runs ?? [];
  const isRunning = pipelineState.isRunning || currentRun?.state === "running";

  const retention = quality && quality.rows_in > 0 ? quality.rows_out / quality.rows_in : null;

  const filteredReqs = useMemo(() => {
    const list = trace?.requirements ?? [];
    const q = reqSearch.trim().toLowerCase();
    if (!q) return list;
    return list.filter(
      (r) =>
        r.id.toLowerCase().includes(q) ||
        r.title.toLowerCase().includes(q) ||
        r.endpoints.some((e) => e.toLowerCase().includes(q)) ||
        r.tests.some((t) => t.toLowerCase().includes(q))
    );
  }, [trace, reqSearch]);

  return (
    <div className="space-y-5">
      <Panel
        title="Pipeline execution & submission export"
        subtitle="Trigger a fresh pipeline run or download the exact committed y_pred_anomalies.csv output."
        action={
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={handleExport}
              disabled={exportState.busy}
              className="inline-flex items-center gap-2 rounded-lg border border-line bg-ink-800 px-3 py-2 text-xs font-semibold text-slate-100 hover:bg-ink-700 disabled:opacity-50"
            >
              {exportState.busy ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />
              ) : (
                <Download className="h-3.5 w-3.5 text-brass" aria-hidden />
              )}
              Download predictions CSV
            </button>
            <button
              type="button"
              onClick={onStartPipeline}
              disabled={isRunning || !isSupervisor}
              title={
                isSupervisor
                  ? "Trigger a fresh pipeline run"
                  : "Supervisor sign-in required to re-run the pipeline"
              }
              className="inline-flex items-center gap-2 rounded-lg bg-brass px-3 py-2 text-xs font-semibold text-ink-950 hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isRunning ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />
              ) : !isSupervisor ? (
                <Lock className="h-3.5 w-3.5" aria-hidden />
              ) : (
                <Play className="h-3.5 w-3.5" aria-hidden />
              )}
              {isRunning ? "Pipeline running…" : "Re-run Pipeline"}
            </button>
          </div>
        }
      >
        {!isSupervisor ? (
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line/70 bg-ink-950/60 px-3 py-2 text-xs text-slate-300">
            <span className="inline-flex items-center gap-1.5">
              <Lock className="h-3.5 w-3.5 text-slate-400" aria-hidden />
              Supervisor sign-in required to trigger a pipeline re-run.
            </span>
            <button
              type="button"
              onClick={() => openSignIn()}
              className="font-medium text-brass hover:underline"
            >
              Sign in as supervisor
            </button>
          </div>
        ) : null}
        {exportState.error && <ErrorBanner title="Export failed" error={exportState.error} className="mb-3" />}
        {exportState.info && <p className="mb-3 text-xs text-emerald-300">{exportState.info}</p>}
        {pipelineState.startError && (
          <ErrorBanner title="Pipeline trigger error" error={pipelineState.startError} className="mb-3" />
        )}
        {pipelineState.error ? (
          <ErrorBanner title="Failed to load pipeline runs" error={pipelineState.error} onRetry={onRefreshPipeline} />
        ) : pipelineState.loading && !pipelineState.data ? (
          <Skeleton className="h-28" />
        ) : (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-3 rounded-lg border border-line/70 bg-ink-950/60 px-4 py-3 text-xs">
              <span className="text-mist">Current runner state:</span>
              <Badge tone={RUN_STATE_TONE[currentRun?.state] ?? "slate"}>
                {currentRun?.state || "idle"}
              </Badge>
              {currentRun?.started_at && (
                <span className="text-mist">Started: {fmtIsoDateTime(currentRun.started_at)}</span>
              )}
              {currentRun?.finished_at && (
                <span className="text-mist">Finished: {fmtIsoDateTime(currentRun.finished_at)}</span>
              )}
              <button
                type="button"
                onClick={onRefreshPipeline}
                className="ml-auto inline-flex items-center gap-1 text-mist hover:text-slate-100"
              >
                <RefreshCw className="h-3.5 w-3.5" aria-hidden />
                Refresh
              </button>
            </div>

            {runs.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="text-mist">
                    <tr className="border-b border-line">
                      <th className="py-2 pr-3 font-medium">Run ID</th>
                      <th className="py-2 pr-3 font-medium">Status</th>
                      <th className="py-2 pr-3 font-medium">Finished</th>
                      <th className="py-2 pr-3 text-right font-medium">Threshold S*</th>
                      <th className="py-2 font-medium">Submission SHA-256</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {runs.map((r) => (
                      <tr key={r.run_id}>
                        <td className="py-2 pr-3 font-mono text-slate-100">{r.run_id}</td>
                        <td className="py-2 pr-3">
                          <Badge tone={RUN_STATE_TONE[r.status] ?? "slate"}>{r.status}</Badge>
                        </td>
                        <td className="py-2 pr-3 text-mist">{fmtIsoDateTime(r.finished_at)}</td>
                        <td className="py-2 pr-3 text-right font-semibold">
                          {r.threshold == null ? "—" : fmtMetric(r.threshold, 3)}
                        </td>
                        <td className="py-2 font-mono text-mist">
                          {r.submission_sha256 ? `${r.submission_sha256.slice(0, 16)}…` : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="text-sm text-mist">No pipeline runs stored yet.</p>
            )}
          </div>
        )}
      </Panel>

      <Panel
        title="7-day forecast backtest"
        subtitle="Rolling-origin evaluation comparing the forecast model against the seasonal-naive baseline."
      >
        {backtestRes.error ? (
          <ErrorBanner
            title="Failed to load forecast backtest"
            error={backtestRes.error}
            onRetry={() => setReloadTick((t) => t + 1)}
          />
        ) : backtestLoading || !backtest ? (
          <Skeleton className="h-48" />
        ) : (
          <div className="space-y-4">
            <div className="grid gap-3 md:grid-cols-2">
              <div className="rounded-xl border border-line bg-ink-800/60 p-4">
                <p className="text-xs font-medium uppercase tracking-wide text-mist">Network total</p>
                <p className="mt-1 text-base font-semibold text-slate-50">
                  average error {fmtPctValue(backtest.network.wape)}, simple baseline{" "}
                  {fmtPctValue(backtest.network.baseline_wape)}
                </p>
                <p className="mt-1 text-xs text-mist">
                  MAPE: {fmtPctValue(backtest.network.mape)} (baseline {fmtPctValue(backtest.network.baseline_mape)}) ·
                  90% coverage: {fmtRate(backtest.network.coverage)} · {fmtNum(backtest.network.n_days)} days
                </p>
              </div>
              <div className="rounded-xl border border-line bg-ink-800/60 p-4">
                <p className="text-xs font-medium uppercase tracking-wide text-mist">All merchants (pooled)</p>
                <p className="mt-1 text-base font-semibold text-slate-50">
                  average error {fmtPctValue(backtest.all_merchants.wape)}, simple baseline{" "}
                  {fmtPctValue(backtest.all_merchants.baseline_wape)}
                </p>
                <p className="mt-1 text-xs text-mist">
                  MAPE: {fmtPctValue(backtest.all_merchants.mape)} (baseline{" "}
                  {fmtPctValue(backtest.all_merchants.baseline_mape)}) · 90% coverage:{" "}
                  {fmtRate(backtest.all_merchants.coverage)} · {fmtNum(backtest.all_merchants.n_days)} days
                </p>
              </div>
            </div>

            {backtest.rows?.length === 0 ? (
              <p className="text-sm text-mist">No per-merchant backtest rows available.</p>
            ) : (
              <div className="max-h-80 overflow-auto">
                <table className="w-full min-w-[720px] text-left text-xs">
                  <thead className="sticky top-0 bg-ink-900 text-mist">
                    <tr className="border-b border-line">
                      <th className="py-2 pr-3 font-medium">Merchant</th>
                      <th className="py-2 pr-3 font-medium">Model</th>
                      <th className="py-2 pr-3 text-right font-medium">Days</th>
                      <th className="py-2 pr-3 text-right font-medium">WAPE</th>
                      <th className="py-2 pr-3 text-right font-medium">Baseline WAPE</th>
                      <th className="py-2 pr-3 text-right font-medium">MAPE</th>
                      <th className="py-2 pr-3 text-right font-medium">Baseline MAPE</th>
                      <th className="py-2 pr-3 text-right font-medium">90% Coverage</th>
                      <th className="py-2 text-right font-medium">Zero days excl.</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {backtest.rows.map((r) => (
                      <tr key={r.merchant_id || "row"} className="hover:bg-ink-800/40">
                        <td className="py-2 pr-3 font-medium text-slate-100">{r.merchant_id || "—"}</td>
                        <td className="py-2 pr-3 text-mist">{r.model || "—"}</td>
                        <td className="py-2 pr-3 text-right">{fmtNum(r.n_days)}</td>
                        <td className="py-2 pr-3 text-right font-semibold text-brass">{fmtPctValue(r.wape)}</td>
                        <td className="py-2 pr-3 text-right text-mist">{fmtPctValue(r.baseline_wape)}</td>
                        <td className="py-2 pr-3 text-right">{fmtPctValue(r.mape)}</td>
                        <td className="py-2 pr-3 text-right text-mist">{fmtPctValue(r.baseline_mape)}</td>
                        <td className="py-2 pr-3 text-right">{fmtRate(r.coverage)}</td>
                        <td className="py-2 text-right text-mist">{fmtNum(r.mape_excluded_days)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </Panel>

      <Panel
        title="Model quality report"
        subtitle={
          model?.run_id
            ? `Calibrated detector metrics for run ${model.run_id}`
            : "Validation metrics across evaluated models."
        }
      >
        {modelRes.error ? (
          <ErrorBanner
            title="Failed to load model report"
            error={modelRes.error}
            onRetry={() => setReloadTick((t) => t + 1)}
          />
        ) : modelLoading || !model ? (
          <Skeleton className="h-56" />
        ) : (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-3">
              <KpiCard
                label="Calibrated threshold S*"
                value={model.threshold == null ? "—" : fmtMetric(model.threshold, 3)}
                hint="FPR-calibrated surprise cutoff"
              />
              <KpiCard
                label="Train flag rate"
                value={fmtRate(model.flag_rate_train, 2)}
                hint="Share of training merchant-days flagged"
              />
              <KpiCard
                label="Test flag rate"
                value={fmtRate(model.flag_rate_test, 2)}
                hint="Share of test merchant-days flagged"
              />
            </div>

            {model.models?.length === 0 ? (
              <p className="text-sm text-mist">No model validation rows stored for this run.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[820px] text-left text-xs">
                  <thead className="text-mist">
                    <tr className="border-b border-line">
                      <th className="py-2 pr-3 font-medium">Model</th>
                      <th className="py-2 pr-3 font-medium">Split</th>
                      <th className="py-2 pr-3 text-right font-medium">Precision</th>
                      <th className="py-2 pr-3 text-right font-medium">Recall</th>
                      <th className="py-2 pr-3 text-right font-medium">F1</th>
                      <th className="py-2 pr-3 text-right font-medium">FPR</th>
                      <th className="py-2 pr-3 text-right font-medium">PR-AUC</th>
                      <th className="py-2 pr-3 text-right font-medium">Ep. Prec (Overlap / Strict)</th>
                      <th className="py-2 pr-3 text-right font-medium">Ep. Recall</th>
                      <th className="py-2 text-right font-medium">TP / FP / FN</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {model.models.map((m) => (
                      <tr key={`${m.model_name}-${m.split_name}`} className="hover:bg-ink-800/40">
                        <td className="py-2 pr-3 font-semibold text-slate-100">{m.model_name}</td>
                        <td className="py-2 pr-3 text-mist">{m.split_name}</td>
                        <td className="py-2 pr-3 text-right">{fmtRate(m.precision)}</td>
                        <td className="py-2 pr-3 text-right">{fmtRate(m.recall)}</td>
                        <td className="py-2 pr-3 text-right font-semibold text-brass">{fmtMetric(m.f1, 3)}</td>
                        <td className="py-2 pr-3 text-right">{fmtRate(m.fpr, 2)}</td>
                        <td className="py-2 pr-3 text-right">{fmtMetric(m.pr_auc, 3)}</td>
                        <td className="py-2 pr-3 text-right">
                          {fmtRate(m.episode_precision_overlap)} / {fmtRate(m.episode_precision_strict)}
                        </td>
                        <td className="py-2 pr-3 text-right">{fmtRate(m.episode_recall)}</td>
                        <td className="py-2 text-right text-mist">
                          {m.tp ?? "—"} / {m.fp ?? "—"} / {m.fn ?? "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </Panel>

      <Panel
        title="Data cleaning & quality summary"
        subtitle="Audit of rows ingested from official files, cleaned, and flagged."
      >
        {qualityRes.error ? (
          <ErrorBanner
            title="Failed to load data quality summary"
            error={qualityRes.error}
            onRetry={() => setReloadTick((t) => t + 1)}
          />
        ) : qualityLoading || !quality ? (
          <Skeleton className="h-44" />
        ) : (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <KpiCard label="Rows read" value={fmtNum(quality.rows_in)} />
              <KpiCard label="Rows kept" value={fmtNum(quality.rows_out)} tone="green" />
              <KpiCard
                label="Rows dropped"
                value={fmtNum(quality.rows_dropped)}
                tone={quality.rows_dropped > 0 ? "amber" : undefined}
              />
              <KpiCard label="Retention rate" value={fmtRate(retention, 2)} />
            </div>

            {quality.issues?.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="text-xs text-mist">
                    <tr className="border-b border-line">
                      <th className="py-2 pr-3 font-medium">Issue type</th>
                      <th className="py-2 pr-3 font-medium">Action taken</th>
                      <th className="py-2 text-right font-medium">Count</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {quality.issues.map((issue) => (
                      <tr key={`${issue.issue_type}-${issue.action}`}>
                        <td className="py-2 pr-3 font-medium text-slate-100">
                          {issue.issue_type.replaceAll("_", " ")}
                        </td>
                        <td className="py-2 pr-3">
                          <Badge tone={ISSUE_ACTION_TONE[issue.action] ?? "slate"}>{issue.action}</Badge>
                        </td>
                        <td className="py-2 text-right">{fmtNum(issue.count)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="text-sm text-mist">No data quality issues recorded.</p>
            )}
          </div>
        )}
      </Panel>

      <Panel
        title="Requirements traceability & submission verification"
        subtitle="Live mapping between specification requirements, API endpoints, and automated tests."
        action={
          <label className="relative flex items-center text-xs text-mist">
            <Search className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-mist" aria-hidden />
            <input
              value={reqSearch}
              onChange={(e) => setReqSearch(e.target.value)}
              placeholder="Filter requirements…"
              aria-label="Filter traced requirements"
              className="w-52 rounded-lg border border-line bg-ink-800 py-1.5 pl-8 pr-3 text-sm text-slate-100 placeholder:text-slate-500"
            />
          </label>
        }
      >
        {traceRes.error ? (
          <ErrorBanner
            title="Failed to load traceability map"
            error={traceRes.error}
            onRetry={() => setReloadTick((t) => t + 1)}
          />
        ) : traceLoading || !trace ? (
          <Skeleton className="h-56" />
        ) : (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-ink-950/60 p-4 text-xs">
              <div className="flex items-center gap-2">
                {trace.submission_matches_run ? (
                  <Badge tone="green">
                    <CheckCircle2 className="h-3.5 w-3.5" aria-hidden />
                    Submission matches this run
                  </Badge>
                ) : (
                  <Badge tone="red">
                    <ShieldAlert className="h-3.5 w-3.5" aria-hidden />
                    Submission does not match run
                  </Badge>
                )}
                <span className="text-mist">
                  Run ID: <strong className="font-mono text-slate-100">{trace.run_id || "—"}</strong>
                </span>
              </div>
              <div className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-[11px] text-mist">
                <span>
                  Run SHA-256: {trace.submission_sha256 ? `${trace.submission_sha256.slice(0, 16)}…` : "—"}
                </span>
                <span>
                  Export file SHA-256:{" "}
                  {trace.submission_file_sha256 ? `${trace.submission_file_sha256.slice(0, 16)}…` : "—"}
                </span>
              </div>
            </div>

            {filteredReqs.length === 0 ? (
              <p className="text-sm text-mist">No traced requirements match your search.</p>
            ) : (
              <div className="max-h-96 overflow-auto">
                <table className="w-full min-w-[740px] text-left text-xs">
                  <thead className="sticky top-0 bg-ink-900 text-mist">
                    <tr className="border-b border-line">
                      <th className="py-2 pr-3 font-medium">ID</th>
                      <th className="py-2 pr-3 font-medium">Requirement</th>
                      <th className="py-2 pr-3 font-medium">Endpoints</th>
                      <th className="py-2 font-medium">Automated tests</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {filteredReqs.map((req) => (
                      <tr key={req.id} className="align-top hover:bg-ink-800/40">
                        <td className="py-2 pr-3 font-mono font-semibold text-brass whitespace-nowrap">
                          {req.id}
                        </td>
                        <td className="py-2 pr-3 text-slate-100">{req.title}</td>
                        <td className="py-2 pr-3 font-mono text-[11px] text-sky-300">
                          {req.endpoints?.length ? req.endpoints.join("\n") : "—"}
                        </td>
                        <td className="py-2 font-mono text-[11px] text-mist">
                          {req.tests?.length ? (
                            <ul className="space-y-0.5">
                              {req.tests.map((t) => (
                                <li key={t}>{t}</li>
                              ))}
                            </ul>
                          ) : (
                            "—"
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </Panel>
    </div>
  );
}
