import { Download, FileText, Loader2, Printer, RefreshCw } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { downloadReportSummaryCsv, getReportSummary, isAbortError } from "../api/client";
import ExplainedByBadges from "../components/ExplainedByBadges";
import ReportSchedules from "../components/ReportSchedules";
import { ErrorBanner, Panel, Select, Skeleton } from "../components/ui";
import { useAuth } from "../context/useAuth";
import {
  addDays,
  categoryNames,
  daysBetween,
  fmtDay,
  fmtDzd,
  fmtIsoDateTime,
  fmtNum,
  fmtRate,
} from "../lib/format";

export default function ReportsPage({ filterState, onRetryMeta }) {
  const { isManager, category: managerCategory } = useAuth();
  const meta = filterState?.data;
  const categories = useMemo(() => categoryNames(meta?.categories), [meta]);
  const merchants = useMemo(() => meta?.merchants || [], [meta]);

  const [scope, setScope] = useState(() =>
    isManager && managerCategory ? "category" : "network"
  );
  const [value, setValue] = useState(() => (isManager && managerCategory ? managerCategory : ""));
  const [customFrom, setCustomFrom] = useState("");
  const [customTo, setCustomTo] = useState("");
  const [detail, setDetail] = useState("summary");
  const [reloadTick, setReloadTick] = useState(0);

  const [reportRes, setReportRes] = useState({ key: "", data: null, error: null });
  const [csvBusy, setCsvBusy] = useState(false);
  const [csvError, setCsvError] = useState(null);
  const [csvInfo, setCsvInfo] = useState("");

  const defaultWindow = useMemo(() => {
    if (!meta?.date_max) return { from: "", to: "" };
    const candidateFrom = addDays(meta.date_max, -29);
    const minDate = meta.date_min || candidateFrom;
    return {
      from: candidateFrom < minDate ? minDate : candidateFrom,
      to: meta.date_max,
    };
  }, [meta]);

  const effectiveFrom = customFrom || defaultWindow.from;
  const effectiveTo = customTo || defaultWindow.to;
  const periodTooLong =
    Boolean(effectiveFrom && effectiveTo) && daysBetween(effectiveFrom, effectiveTo) > 366;

  const effectiveValue = useMemo(() => {
    if (scope === "network") return "";
    if (scope === "category") {
      return categories.includes(value) ? value : categories[0] || "";
    }
    if (scope === "merchant") {
      return merchants.some((m) => m.merchant_id === value)
        ? value
        : merchants[0]?.merchant_id || "";
    }
    return value;
  }, [scope, value, categories, merchants]);

  const queryParams = useMemo(
    () => ({
      scope,
      value: scope === "network" ? undefined : effectiveValue || undefined,
      from: effectiveFrom || undefined,
      to: effectiveTo || undefined,
      detail,
    }),
    [scope, effectiveValue, effectiveFrom, effectiveTo, detail]
  );

  const reqKey = JSON.stringify({ queryParams, reloadTick });

  useEffect(() => {
    if (scope !== "network" && !effectiveValue) return;
    if (periodTooLong) return;
    const controller = new AbortController();
    getReportSummary(queryParams, controller.signal)
      .then((data) => setReportRes({ key: reqKey, data, error: null }))
      .catch((err) => {
        if (!isAbortError(err)) setReportRes({ key: reqKey, data: null, error: err });
      });
    return () => controller.abort();
  }, [scope, effectiveValue, periodTooLong, queryParams, reqKey]);

  const handleScopeChange = (nextScope) => {
    setScope(nextScope);
    if (nextScope === "network") {
      setValue("");
    } else if (nextScope === "category") {
      setValue(isManager && managerCategory ? managerCategory : categories[0] || "");
    } else if (nextScope === "merchant") {
      const preferred = isManager
        ? merchants.find((m) => m.category === managerCategory)
        : merchants[0];
      setValue(preferred?.merchant_id || merchants[0]?.merchant_id || "");
    }
  };

  const handleDownloadCsv = async () => {
    setCsvBusy(true);
    setCsvError(null);
    setCsvInfo("");
    try {
      const res = await downloadReportSummaryCsv(queryParams);
      setCsvInfo(`Downloaded ${res.filename}`);
    } catch (err) {
      setCsvError(err);
    } finally {
      setCsvBusy(false);
    }
  };

  const loading = reportRes.key !== reqKey && !reportRes.error;
  const report = reportRes.data;

  return (
    <div className="space-y-5">
      <div className="no-print flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-fg">Operational Summary Reports</h1>
          <p className="mt-0.5 text-xs text-muted">
            Build network, category, or merchant operational reports and export as PDF or CSV.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleDownloadCsv}
            disabled={csvBusy || (scope !== "network" && !effectiveValue)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface-2 px-3 py-1.5 text-xs font-semibold text-fg hover:bg-surface-3 disabled:opacity-50"
          >
            {csvBusy ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-brand-fg" aria-hidden />
            ) : (
              <Download className="h-3.5 w-3.5 text-brand-fg" aria-hidden />
            )}
            Download CSV
          </button>
          <button
            type="button"
            onClick={() => window.print()}
            disabled={loading || Boolean(reportRes.error) || !report}
            className="inline-flex items-center gap-1.5 rounded-lg bg-brand px-3.5 py-1.5 text-xs font-semibold text-on-brand hover:brightness-110 disabled:opacity-50"
          >
            <Printer className="h-3.5 w-3.5" aria-hidden />
            Save as PDF
          </button>
        </div>
      </div>

      <Panel
        title="Report scope & window"
        className="no-print"
        action={
          <button
            type="button"
            onClick={() => {
              onRetryMeta?.();
              setReloadTick((t) => t + 1);
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface-2 px-2.5 py-1 text-xs text-fg hover:bg-surface-3"
          >
            <RefreshCw className="h-3.5 w-3.5 text-brand-fg" aria-hidden />
            Refresh
          </button>
        }
      >
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <Select
            label="Scope"
            value={scope}
            onChange={handleScopeChange}
            options={[
              { value: "network", label: "Whole network" },
              { value: "category", label: "Merchant category" },
              { value: "merchant", label: "Single merchant" },
            ]}
          />

          {scope !== "network" && (
            <Select
              label={scope === "category" ? "Category" : "Merchant"}
              value={effectiveValue}
              onChange={setValue}
              options={
                scope === "category"
                  ? categories.map((c) => ({ value: c, label: c }))
                  : merchants.map((m) => ({
                      value: m.merchant_id,
                      label: m.category ? `${m.merchant_id} · ${m.category}` : m.merchant_id,
                    }))
              }
            />
          )}

          <label className="flex min-w-36 flex-1 flex-col gap-1 text-xs text-muted">
            From day
            <input
              type="date"
              value={effectiveFrom}
              min={meta?.date_min || undefined}
              max={effectiveTo || meta?.date_max || undefined}
              onChange={(e) => setCustomFrom(e.target.value)}
              className="rounded-lg border border-line bg-surface-2 px-3 py-2 text-sm text-fg"
            />
          </label>

          <label className="flex min-w-36 flex-1 flex-col gap-1 text-xs text-muted">
            To day
            <input
              type="date"
              value={effectiveTo}
              min={effectiveFrom || meta?.date_min || undefined}
              max={meta?.date_max || undefined}
              onChange={(e) => setCustomTo(e.target.value)}
              className="rounded-lg border border-line bg-surface-2 px-3 py-2 text-sm text-fg"
            />
          </label>

          <Select
            label="Detail level"
            value={detail}
            onChange={setDetail}
            options={[
              { value: "summary", label: "Summary" },
              { value: "detailed", label: "Detailed (with anomalies)" },
            ]}
          />
        </div>

        {periodTooLong && (
          <ErrorBanner
            title="Date window too wide"
            error="Summary reports support at most 366 days at a time."
            className="mt-3"
          />
        )}
        {csvError && <ErrorBanner title="CSV export failed" error={csvError} className="mt-3" />}
        {csvInfo && <p className="mt-3 text-xs text-success-fg">{csvInfo}</p>}
      </Panel>

      <ReportSchedules scope={scope} value={effectiveValue} detail={detail} />

      {periodTooLong ? null : reportRes.error ? (
        <ErrorBanner
          title="Failed to generate summary report"
          error={reportRes.error}
          onRetry={() => setReloadTick((t) => t + 1)}
        />
      ) : loading || !report ? (
        <Skeleton className="h-96" />
      ) : (
        <article className="mx-auto max-w-4xl rounded-xl border border-slate-200 bg-white p-6 text-slate-900 shadow-2xl sm:p-8 print:max-w-none print:rounded-none print:border-0 print:p-0 print:shadow-none">
          <header className="border-b border-slate-300 pb-4">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <div>
                <p className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
                  <FileText className="h-3.5 w-3.5" aria-hidden />
                  SATIM Payment Anomaly Intelligence — Operational Report
                </p>
                <h2 className="mt-1 text-2xl font-bold text-slate-950 capitalize">
                  {report.scope === "network"
                    ? "Network Summary"
                    : `${report.scope}: ${report.value || effectiveValue || "—"}`}
                </h2>
              </div>
              <div className="text-right text-xs text-slate-600">
                <p>
                  Window: {report.window?.start ? fmtDay(report.window.start) : "—"} –{" "}
                  {report.window?.end ? fmtDay(report.window.end) : "—"}
                </p>
                <p>Generated: {fmtIsoDateTime(report.generated_at)}</p>
              </div>
            </div>

            {report.kpis && (
              <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <dt className="text-xs text-slate-500">Transactions</dt>
                  <dd className="mt-0.5 text-lg font-bold text-slate-900">
                    {fmtNum(report.kpis.tx_count)}
                  </dd>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <dt className="text-xs text-slate-500">Accepted volume</dt>
                  <dd className="mt-0.5 text-lg font-bold text-slate-900">
                    {fmtDzd(report.kpis.amount_sum)}
                  </dd>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <dt className="text-xs text-slate-500">Approval rate</dt>
                  <dd className="mt-0.5 text-lg font-bold text-slate-900">
                    {fmtRate(report.kpis.approval_rate)}
                  </dd>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <dt className="text-xs text-slate-500">Decline rate</dt>
                  <dd className="mt-0.5 text-lg font-bold text-slate-900">
                    {fmtRate(report.kpis.reject_rate)}
                  </dd>
                </div>
              </dl>
            )}
          </header>

          <div className="mt-6 space-y-6">
            {(report.sections || []).map((section) => (
              <section key={section.id} className="print-avoid-break space-y-2">
                <h3 className="border-b border-slate-200 pb-1 text-base font-semibold text-slate-900">
                  {section.title}
                </h3>
                {section.items?.length > 0 ? (
                  <ul className="list-disc space-y-1 pl-5 text-sm leading-relaxed text-slate-700">
                    {section.items.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-sm text-slate-500">No items recorded in this section.</p>
                )}
              </section>
            ))}

            <section className="print-avoid-break space-y-2">
              <h3 className="border-b border-slate-200 pb-1 text-base font-semibold text-slate-900">
                Incidents ({report.incidents?.length ?? 0})
              </h3>
              {(report.incidents || []).length === 0 ? (
                <p className="text-sm text-slate-500">No incidents in selected scope and window.</p>
              ) : (
                <div className="space-y-2">
                  {report.incidents.map((inc) => (
                    <div
                      key={inc.incident_id}
                      className="print-avoid-break rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-800"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1.5 font-semibold">
                          <span>
                            {inc.rank != null ? `#${inc.rank} · ` : ""}
                            {inc.title}
                          </span>
                          <span className="rounded border border-slate-300 bg-white px-1.5 py-0.5 text-[11px] text-slate-700">
                            {inc.criticality}
                          </span>
                          <ExplainedByBadges item={inc} light />
                        </div>
                        <span className="text-slate-500">
                          {inc.status} · {inc.start_day ? fmtDay(inc.start_day) : ""}
                          {inc.end_day ? ` – ${fmtDay(inc.end_day)}` : ""}
                        </span>
                      </div>
                      {inc.first_action && (
                        <p className="mt-1 text-slate-600">
                          <strong>Recommended action:</strong> {inc.first_action}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>

            {detail === "detailed" && (
              <section className="print-avoid-break space-y-2">
                <h3 className="border-b border-slate-200 pb-1 text-base font-semibold text-slate-900">
                  Flagged merchant-days ({report.anomalies?.length ?? 0})
                </h3>
                {(report.anomalies || []).length === 0 ? (
                  <p className="text-sm text-slate-500">
                    No flagged merchant-days recorded in selected window.
                  </p>
                ) : (
                  <div className="space-y-2">
                    {report.anomalies.map((anom) => (
                      <div
                        key={anom.anomaly_id}
                        className="print-avoid-break rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-800"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5 font-semibold">
                            <span>
                              {anom.day ? fmtDay(anom.day) : ""} · {anom.merchant_id} ·{" "}
                              {anom.signal_label} ({anom.criticality})
                            </span>
                            <ExplainedByBadges item={anom} light />
                          </div>
                          {anom.category && <span className="text-slate-500">{anom.category}</span>}
                        </div>
                        {anom.explanation && (
                          <p className="mt-1 text-slate-700">{anom.explanation}</p>
                        )}
                        {anom.recommended_action && (
                          <p className="mt-1 text-slate-600">
                            <strong>Recommended action:</strong> {anom.recommended_action}
                          </p>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </section>
            )}
          </div>
        </article>
      )}
    </div>
  );
}
