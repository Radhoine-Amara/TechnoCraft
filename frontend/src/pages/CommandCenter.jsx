import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowRight, ChevronRight, CircleCheck, ShieldAlert } from "lucide-react";
import {
  getForecast,
  getIncidents,
  getMerchants,
  getOverviewBreakdown,
  getOverviewKpis,
  getOverviewTimeseries,
  isAbortError,
} from "../api/client";
import FilterBar from "../components/FilterBar";
import ForecastChart from "../components/ForecastChart";
import IncidentDetailDrawer from "../components/IncidentDetailDrawer";
import IncidentQueue from "../components/IncidentQueue";
import TimeseriesChart from "../components/TimeseriesChart";
import { Badge, ErrorBanner, KpiCard, Panel, Skeleton } from "../components/ui";
import {
  benchmarkBadge,
  CRITICALITY_LEVELS,
  CRITICALITY_TONES,
  daysBetween,
  fmtDay,
  fmtDeltaPp,
  fmtDeltaPct,
  fmtDzd,
  fmtNum,
  fmtRate,
  healthTone,
  resolvePeriodBounds,
  sumAnomalies,
} from "../lib/format";

const BREAKDOWN_TABS = [
  { key: "channel", label: "By channel" },
  { key: "category", label: "By category" },
  { key: "merchant", label: "By merchant" },
];

const INCIDENT_PAGE_SIZE = 10;

export default function CommandCenter({
  filters,
  onFiltersChange,
  onResetFilters,
  filterState,
  onRetryMeta,
  onOpenMerchant,
  onOpenExplorer,
  onOpenAnomaly,
  asOf = "",
  asOfPending = false,
  refreshTick = 0,
}) {
  const [metric, setMetric] = useState("tx_count");
  const [granularity, setGranularity] = useState("day");
  const [breakdownBy, setBreakdownBy] = useState("channel");

  // Incident queue controls (defaults to Active only per operational spec)
  const [showRecovered, setShowRecovered] = useState(false);
  const [incCriticality, setIncCriticality] = useState("");
  const [incGroupBy, setIncGroupBy] = useState("");
  const [incPage, setIncPage] = useState(1);
  const [selectedIncidentId, setSelectedIncidentId] = useState("");

  const [reloadTick, setReloadTick] = useState(0);

  const [overviewRes, setOverviewRes] = useState({
    key: "",
    kpis: null,
    breakdown: null,
    merchants: null,
    error: null,
  });
  const [seriesRes, setSeriesRes] = useState({ key: "", data: null, error: null });
  const [incidentsRes, setIncidentsRes] = useState({ key: "", data: null, error: null });
  const [forecastRes, setForecastRes] = useState({ key: "", data: null, error: null });

  const retryAll = useCallback(() => {
    onRetryMeta?.();
    setReloadTick((t) => t + 1);
  }, [onRetryMeta]);

  const windowBounds = useMemo(
    () => resolvePeriodBounds(filters, filterState.data, asOf),
    [filters, filterState.data, asOf]
  );

  const windowDays = useMemo(() => {
    if (windowBounds.from && windowBounds.to) return daysBetween(windowBounds.from, windowBounds.to);
    return Math.max(1, parseInt(filters.period, 10) || 7);
  }, [windowBounds, filters.period]);

  const effectiveGranularity = windowDays <= 14 ? granularity : "day";

  const baseParams = useMemo(
    () => ({
      ...windowBounds,
      as_of: asOf || undefined,
      channel: filters.channel || undefined,
      category: filters.category || undefined,
      status: filters.status || undefined,
      merchant_id: filters.merchant_id ? [filters.merchant_id] : undefined,
    }),
    [windowBounds, asOf, filters.channel, filters.category, filters.status, filters.merchant_id]
  );

  // Do NOT send channel or transaction status to /incidents
  const incidentParams = useMemo(
    () => ({
      ...windowBounds,
      as_of: asOf || undefined,
      category: filters.category || undefined,
      merchant_id: filters.merchant_id ? [filters.merchant_id] : undefined,
      status: showRecovered ? undefined : "Active",
      criticality: incCriticality || undefined,
      group_by: incGroupBy || undefined,
      page: incPage,
      page_size: INCIDENT_PAGE_SIZE,
    }),
    [windowBounds, asOf, filters.category, filters.merchant_id, showRecovered, incCriticality, incGroupBy, incPage]
  );

  const overviewKey = JSON.stringify({ baseParams, breakdownBy, reloadTick, refreshTick, asOfPending });
  const seriesKey = JSON.stringify({ baseParams, metric, effectiveGranularity, reloadTick, refreshTick, asOfPending });
  const incidentsKey = JSON.stringify({ incidentParams, reloadTick, refreshTick, asOfPending });
  const forecastKey = JSON.stringify({ reloadTick, refreshTick });

  useEffect(() => {
    if (asOfPending) return;
    const controller = new AbortController();
    Promise.all([
      getOverviewKpis(baseParams, controller.signal),
      getOverviewBreakdown({ ...baseParams, by: breakdownBy }, controller.signal),
      getMerchants({ ...baseParams, sort: "health", order: "asc", page: 1, page_size: 8 }, controller.signal),
    ])
      .then(([kpis, breakdown, merchants]) => {
        setOverviewRes({ key: overviewKey, kpis, breakdown, merchants, error: null });
      })
      .catch((err) => {
        if (!isAbortError(err)) {
          setOverviewRes({ key: overviewKey, kpis: null, breakdown: null, merchants: null, error: err });
        }
      });
    return () => controller.abort();
  }, [asOfPending, baseParams, breakdownBy, overviewKey]);

  useEffect(() => {
    if (asOfPending) return;
    const controller = new AbortController();
    getOverviewTimeseries({ ...baseParams, metric, granularity: effectiveGranularity }, controller.signal)
      .then((data) => {
        setSeriesRes({ key: seriesKey, data, error: null });
      })
      .catch((err) => {
        if (!isAbortError(err)) {
          setSeriesRes({ key: seriesKey, data: null, error: err });
        }
      });
    return () => controller.abort();
  }, [asOfPending, baseParams, metric, effectiveGranularity, seriesKey]);

  useEffect(() => {
    if (asOfPending) return;
    const controller = new AbortController();
    getIncidents(incidentParams, controller.signal)
      .then((data) => setIncidentsRes({ key: incidentsKey, data, error: null }))
      .catch((err) => {
        if (!isAbortError(err)) setIncidentsRes({ key: incidentsKey, data: null, error: err });
      });
    return () => controller.abort();
  }, [asOfPending, incidentParams, incidentsKey]);

  useEffect(() => {
    const controller = new AbortController();
    getForecast({ history_days: 28 }, controller.signal)
      .then((data) => setForecastRes({ key: forecastKey, data, error: null }))
      .catch((err) => {
        if (!isAbortError(err)) setForecastRes({ key: forecastKey, data: null, error: err });
      });
    return () => controller.abort();
  }, [forecastKey]);

  const overviewLoading = asOfPending || overviewRes.key !== overviewKey;
  const seriesLoading = asOfPending || seriesRes.key !== seriesKey;
  const incidentsLoading = asOfPending || incidentsRes.key !== incidentsKey;
  const forecastLoading = forecastRes.key !== forecastKey;
  const kpis = overviewRes.kpis;
  const breakdown = overviewRes.breakdown;
  const merchantPage = overviewRes.merchants;

  const totalAnomalies = kpis ? sumAnomalies(kpis.anomalies) : 0;
  const severeCount = (kpis?.anomalies?.Critical ?? 0) + (kpis?.anomalies?.High ?? 0);

  return (
    <div className="space-y-5">
      {filterState.error && (
        <ErrorBanner title="Could not load filter options" error={filterState.error} onRetry={onRetryMeta} />
      )}

      <FilterBar
        filters={filters}
        onChange={(next) => {
          setIncPage(1);
          onFiltersChange(next);
        }}
        onReset={() => {
          setIncPage(1);
          onResetFilters();
        }}
        filterOptions={filterState.data}
        asOf={asOf}
        loading={filterState.loading}
      />

      {overviewRes.error ? (
        <ErrorBanner title="Failed to load overview metrics" error={overviewRes.error} onRetry={retryAll} />
      ) : overviewLoading || !kpis ? (
        <Skeleton className="h-24" />
      ) : (
        <section
          aria-live="polite"
          className={`rounded-xl border p-5 ${
            severeCount > 0
              ? "border-rose-400/30 bg-rose-500/10"
              : totalAnomalies > 0
                ? "border-amber-300/30 bg-amber-400/10"
                : "border-emerald-400/30 bg-emerald-500/10"
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="flex items-center gap-2 text-xl font-semibold sm:text-2xl">
                {totalAnomalies > 0 ? (
                  <>
                    <ShieldAlert className="h-5 w-5 text-rose-300" aria-hidden />
                    {totalAnomalies} flagged {totalAnomalies === 1 ? "merchant-day" : "merchant-days"} in window
                  </>
                ) : (
                  <>
                    <CircleCheck className="h-5 w-5 text-emerald-300" aria-hidden />
                    No flagged merchant-days for this selection
                  </>
                )}
              </p>
              <p className="mt-1 text-xs text-slate-300">
                Window: {fmtDay(kpis.window.start)} – {fmtDay(kpis.window.end)} ({kpis.reference_label})
              </p>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {CRITICALITY_LEVELS.map((level) => (
                <Badge key={level} tone={CRITICALITY_TONES[level]}>
                  {level}: {kpis.anomalies?.[level] ?? 0}
                </Badge>
              ))}
            </div>
          </div>
        </section>
      )}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {overviewLoading || !kpis ? (
          Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-24" />)
        ) : (
          <>
            <KpiCard
              label="Accepted volume"
              value={fmtDzd(kpis.amount_sum)}
              delta={fmtDeltaPct(kpis.deltas?.amount_sum)}
              deltaTone={kpis.deltas?.amount_sum < 0 ? "amber" : kpis.deltas?.amount_sum > 0 ? "green" : undefined}
              hint={kpis.reference_label}
            />
            <KpiCard
              label="Monitored transactions"
              value={fmtNum(kpis.tx_count)}
              delta={fmtDeltaPct(kpis.deltas?.tx_count)}
              deltaTone={kpis.deltas?.tx_count < 0 ? "amber" : kpis.deltas?.tx_count > 0 ? "green" : undefined}
              hint={`${fmtNum(kpis.active_merchants)} active merchants (${fmtDeltaPct(kpis.deltas?.active_merchants)})`}
            />
            <KpiCard
              label="Network decline rate"
              value={fmtRate(kpis.reject_rate)}
              delta={fmtDeltaPp(kpis.deltas?.reject_rate)}
              deltaTone={kpis.deltas?.reject_rate > 0 ? "red" : kpis.deltas?.reject_rate < 0 ? "green" : undefined}
              hint={`Approval ${fmtRate(kpis.approval_rate)} · Cancel ${fmtRate(kpis.cancel_rate)}`}
            />
            <KpiCard
              label="Flagged merchant-days"
              value={fmtNum(totalAnomalies)}
              tone={severeCount > 0 ? "red" : totalAnomalies > 0 ? "amber" : "green"}
              hint={`Critical ${kpis.anomalies?.Critical ?? 0} · High ${kpis.anomalies?.High ?? 0}`}
            />
          </>
        )}
      </div>

      <IncidentQueue
        pageData={incidentsRes.data}
        loading={incidentsLoading}
        error={incidentsRes.error}
        onRetry={() => setReloadTick((t) => t + 1)}
        showRecovered={showRecovered}
        onToggleShowRecovered={(checked) => {
          setShowRecovered(checked);
          setIncPage(1);
        }}
        criticality={incCriticality}
        onCriticalityChange={(v) => {
          setIncCriticality(v);
          setIncPage(1);
        }}
        groupBy={incGroupBy}
        onGroupByChange={(v) => {
          setIncGroupBy(v);
          setIncPage(1);
        }}
        page={incPage}
        pageSize={INCIDENT_PAGE_SIZE}
        onPageChange={setIncPage}
        onSelectIncident={setSelectedIncidentId}
      />

      <div className="grid gap-5 xl:grid-cols-2">
        <TimeseriesChart
          title="Network activity trend"
          data={seriesRes.data}
          loading={seriesLoading}
          error={seriesRes.error}
          onRetry={() => setReloadTick((t) => t + 1)}
          metric={metric}
          onMetricChange={setMetric}
          granularity={effectiveGranularity}
          onGranularityChange={setGranularity}
          windowDays={windowDays}
        />

        <ForecastChart
          title="Network 7-day transaction outlook"
          data={forecastRes.data}
          loading={forecastLoading}
          error={forecastRes.error}
          onRetry={() => setReloadTick((t) => t + 1)}
          isReplay={Boolean(asOf)}
        />
      </div>

      <div className="grid gap-5 lg:grid-cols-5">
        <Panel
          title="Activity breakdown"
          subtitle="Aggregated over the selected window and filters."
          className="lg:col-span-3"
          action={
            <div className="flex gap-1 rounded-lg bg-ink-800 p-1" role="group" aria-label="Breakdown dimension">
              {BREAKDOWN_TABS.map((tab) => (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => setBreakdownBy(tab.key)}
                  aria-pressed={breakdownBy === tab.key}
                  className={`rounded-md px-2.5 py-1 text-xs transition-colors ${
                    breakdownBy === tab.key ? "bg-ink-700 text-slate-50" : "text-mist hover:text-slate-100"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          }
        >
          {overviewRes.error ? (
            <ErrorBanner title="Failed to load breakdown" error={overviewRes.error} onRetry={retryAll} />
          ) : overviewLoading || !breakdown ? (
            <Skeleton className="h-64" />
          ) : breakdown.rows.length === 0 ? (
            <p className="text-sm text-mist">No breakdown rows match these filters.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-xs text-mist">
                  <tr className="border-b border-line">
                    <th className="py-2 pr-3 font-medium">Segment</th>
                    <th className="py-2 pr-3 text-right font-medium">Transactions</th>
                    <th className="py-2 pr-3 text-right font-medium">Volume</th>
                    <th className="py-2 pr-3 text-right font-medium">Decline rate</th>
                    <th className="py-2 text-right font-medium">Flagged days</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {breakdown.rows.slice(0, 10).map((row) => {
                    const clickable = breakdownBy === "merchant";
                    return (
                      <tr
                        key={row.key}
                        onClick={clickable ? () => onOpenMerchant(row.key) : undefined}
                        className={clickable ? "cursor-pointer hover:bg-ink-800/60" : "hover:bg-ink-800/40"}
                      >
                        <td className="py-2 pr-3 font-medium text-slate-100">{row.label}</td>
                        <td className="py-2 pr-3 text-right">{fmtNum(row.tx_count)}</td>
                        <td className="py-2 pr-3 text-right">{fmtDzd(row.amount_sum)}</td>
                        <td className="py-2 pr-3 text-right">{fmtRate(row.reject_rate)}</td>
                        <td className="py-2 text-right">
                          {row.anomalies == null ? (
                            <span className="text-mist">—</span>
                          ) : row.anomalies > 0 ? (
                            <Badge tone="amber">{row.anomalies}</Badge>
                          ) : (
                            <span className="text-mist">0</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Panel>

        <Panel
          title="Merchant health watchlist"
          subtitle={
            filters.channel || filters.status
              ? "Counts show the selected payments only. Health scores cover all of a merchant's activity."
              : "Lowest health scores first. Select a merchant for detail."
          }
          className="lg:col-span-2"
          action={
            <button
              type="button"
              onClick={onOpenExplorer}
              className="inline-flex items-center gap-1 rounded-lg border border-line px-2.5 py-1 text-xs text-mist hover:bg-ink-800 hover:text-slate-100"
            >
              View all{merchantPage ? ` (${fmtNum(merchantPage.total)})` : ""}
              <ArrowRight className="h-3.5 w-3.5" aria-hidden />
            </button>
          }
        >
          {overviewRes.error ? (
            <ErrorBanner title="Failed to load merchants" error={overviewRes.error} onRetry={retryAll} />
          ) : overviewLoading || !merchantPage ? (
            <Skeleton className="h-64" />
          ) : merchantPage.items.length === 0 ? (
            <p className="text-sm text-mist">No merchants match these filters.</p>
          ) : (
            <ul className="divide-y divide-line">
              {merchantPage.items.map((m) => {
                const h = healthTone(m.health_band);
                return (
                  <li key={m.merchant_id}>
                    <button
                      type="button"
                      onClick={() => onOpenMerchant(m.merchant_id)}
                      className="flex w-full items-center gap-3 py-2.5 text-left hover:bg-ink-800/60"
                    >
                      <span className={`w-11 text-right text-lg font-semibold ${h.text}`}>
                        {m.health_score.toFixed(0)}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="flex flex-wrap items-center gap-1.5">
                          <span className="font-medium text-slate-100">{m.merchant_id}</span>
                          <Badge tone={h.tone}>{h.label}</Badge>
                          {benchmarkBadge(m) && <Badge tone="blue">{benchmarkBadge(m)}</Badge>}
                        </span>
                        <span className="mt-0.5 block truncate text-xs text-mist">
                          {m.category || "Uncategorized"} · {fmtNum(m.tx_count)} txns · {fmtRate(m.decline_rate)} declined
                          {m.anomalies > 0 ? ` · ${m.anomalies} flagged` : ""}
                        </span>
                        <span className="mt-1.5 block h-1.5 overflow-hidden rounded-full bg-ink-700">
                          <span className={`block h-full rounded-full ${h.bar}`} style={{ width: `${m.health_score}%` }} />
                        </span>
                      </span>
                      <ChevronRight className="h-4 w-4 shrink-0 text-mist" aria-hidden />
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </Panel>
      </div>

      <IncidentDetailDrawer
        incidentId={selectedIncidentId}
        asOf={asOf}
        onClose={() => setSelectedIncidentId("")}
        onActionSuccess={() => setReloadTick((t) => t + 1)}
        onOpenMerchant={onOpenMerchant}
        onOpenAnomaly={onOpenAnomaly}
      />
    </div>
  );
}
