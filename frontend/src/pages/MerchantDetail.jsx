import { useCallback, useEffect, useMemo, useState } from "react";
import { Calendar, FileText, Layers } from "lucide-react";
import {
  getAnomalies,
  getForecast,
  getMerchantHourly,
  getMerchantProfile,
  getMerchantTimeseries,
  isAbortError,
} from "../api/client";
import ExplainedByBadges from "../components/ExplainedByBadges";
import ForecastChart from "../components/ForecastChart";
import MerchantReportModal from "../components/MerchantReportModal";
import TimeseriesChart from "../components/TimeseriesChart";
import MerchantContactCard from "../components/MerchantContactCard";
import { Badge, ErrorBanner, KpiCard, Panel, Select, Skeleton } from "../components/ui";
import {
  addDays,
  benchmarkBadge,
  benchmarkNote,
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

function Picker({ merchants, loading, error, onRetry, onPick }) {
  const [search, setSearch] = useState("");
  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return merchants;
    return merchants.filter(
      (m) => m.merchant_id.toLowerCase().includes(q) || (m.category || "").toLowerCase().includes(q)
    );
  }, [merchants, search]);

  if (error) {
    return <ErrorBanner title="Could not load merchants list" error={error} onRetry={onRetry} />;
  }
  if (loading) {
    return <Skeleton className="h-40" />;
  }

  return (
    <Panel title="Choose a merchant" subtitle="Select any merchant from the directory or open one from Command Center.">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="flex flex-col gap-1 text-xs text-muted">
          Filter merchants
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search ID or category…"
            className="rounded-lg border border-line bg-surface-2 px-3 py-2 text-sm text-fg placeholder:text-subtle"
          />
        </label>
        <Select
          label="Merchant"
          value=""
          onChange={onPick}
          options={[
            { value: "", label: `Select (${filtered.length} matching)…` },
            ...filtered.map((m) => ({
              value: m.merchant_id,
              label: m.category ? `${m.merchant_id} · ${m.category}` : m.merchant_id,
            })),
          ]}
        />
      </div>
    </Panel>
  );
}

function HourlyHeatmap({ hourlyRes, loading, error, onRetry, clamped }) {
  const [mode, setMode] = useState("tx_count");

  const { days, cellMap, maxVal } = useMemo(() => {
    const cells = hourlyRes?.cells ?? [];
    const daySet = new Set();
    const map = new Map();
    let max = 0;
    for (const c of cells) {
      daySet.add(c.day);
      map.set(`${c.day}|${c.hour}`, c);
      const val = mode === "declined" ? c.declined : c.tx_count;
      if (val > max) max = val;
    }
    return { days: [...daySet].sort(), cellMap: map, maxVal: max };
  }, [hourlyRes, mode]);

  const cellBg = (val) => {
    if (!val || maxVal === 0) return "bg-surface-2/70";
    const ratio = val / maxVal;
    if (mode === "declined") {
      if (ratio > 0.75) return "bg-critical";
      if (ratio > 0.5) return "bg-critical/75";
      if (ratio > 0.25) return "bg-critical/50";
      return "bg-critical/25";
    }
    if (ratio > 0.75) return "bg-info";
    if (ratio > 0.5) return "bg-info/75";
    if (ratio > 0.25) return "bg-info/45";
    return "bg-info/20";
  };

  return (
    <Panel
      title="Day × hour activity heatmap"
      subtitle={
        clamped
          ? "Backend limits heatmaps to 31 days; showing the latest 31 days of the selected window."
          : "Hourly distribution across the selected window."
      }
      action={
        <div className="flex gap-1 rounded-lg bg-surface-2 p-1" role="group" aria-label="Heatmap metric">
          <button
            type="button"
            onClick={() => setMode("tx_count")}
            aria-pressed={mode === "tx_count"}
            className={`rounded-md px-2.5 py-1 text-xs ${mode === "tx_count" ? "bg-surface-3 text-fg" : "text-muted"}`}
          >
            All transactions
          </button>
          <button
            type="button"
            onClick={() => setMode("declined")}
            aria-pressed={mode === "declined"}
            className={`rounded-md px-2.5 py-1 text-xs ${mode === "declined" ? "bg-surface-3 text-fg" : "text-muted"}`}
          >
            Declined only
          </button>
        </div>
      }
    >
      {error ? (
        <ErrorBanner title="Failed to load hourly heatmap" error={error} onRetry={onRetry} />
      ) : loading || !hourlyRes ? (
        <Skeleton className="h-56" />
      ) : days.length === 0 ? (
        <p className="text-sm text-muted">No hourly data in this window.</p>
      ) : (
        <div className="overflow-x-auto">
          <div className="min-w-[640px]">
            <div className="mb-1 grid grid-cols-[72px_repeat(24,minmax(0,1fr))] gap-1 text-[10px] text-muted">
              <span />
              {Array.from({ length: 24 }, (_, h) => (
                <span key={h} className="text-center">
                  {String(h).padStart(2, "0")}
                </span>
              ))}
            </div>
            <div className="space-y-1">
              {days.map((day) => (
                <div key={day} className="grid grid-cols-[72px_repeat(24,minmax(0,1fr))] items-center gap-1">
                  <span className="text-[11px] text-muted">{fmtDay(day)}</span>
                  {Array.from({ length: 24 }, (_, h) => {
                    const cell = cellMap.get(`${day}|${h}`);
                    const val = cell ? (mode === "declined" ? cell.declined : cell.tx_count) : 0;
                    const title = cell
                      ? `${day} ${String(h).padStart(2, "0")}:00 — ${cell.tx_count} txns (${cell.declined} declined)`
                      : `${day} ${String(h).padStart(2, "0")}:00 — 0 txns`;
                    return (
                      <div
                        key={h}
                        title={title}
                        className={`h-4 rounded-[3px] border border-line/40 ${cellBg(val)}`}
                      />
                    );
                  })}
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </Panel>
  );
}

export default function MerchantDetail({
  merchantId,
  onPick,
  merchantFilters,
  onMerchantFiltersChange,
  filterState,
  onRetryMeta,
  asOf = "",
  asOfPending = false,
  refreshTick = 0,
}) {
  const { period, channel, status } = merchantFilters;
  const [metric, setMetric] = useState("tx_count");
  const [granularity, setGranularity] = useState("day");
  const [reportOpen, setReportOpen] = useState(false);
  const [reloadTick, setReloadTick] = useState(0);

  const [profileRes, setProfileRes] = useState({ key: "", data: null, error: null });
  const [seriesRes, setSeriesRes] = useState({ key: "", data: null, error: null });
  const [hourlyRes, setHourlyRes] = useState({ key: "", data: null, error: null });
  const [forecastRes, setForecastRes] = useState({ key: "", data: null, error: null });
  const [anomaliesRes, setAnomaliesRes] = useState({ key: "", data: null, error: null });

  const setFilter = (key) => (value) =>
    onMerchantFiltersChange((prev) => ({ ...prev, [key]: value }));

  const retryAll = useCallback(() => {
    onRetryMeta?.();
    setReloadTick((t) => t + 1);
  }, [onRetryMeta]);

  const meta = filterState.data;
  const merchants = meta?.merchants ?? [];
  const channelLabels = useMemo(
    () => Object.fromEntries((meta?.channels ?? []).map((c) => [c.value, c.label])),
    [meta]
  );

  const windowBounds = useMemo(() => resolvePeriodBounds({ period }, meta, asOf), [period, meta, asOf]);
  const windowDays = useMemo(() => {
    if (windowBounds.from && windowBounds.to) return daysBetween(windowBounds.from, windowBounds.to);
    return Math.max(1, parseInt(period, 10) || 14);
  }, [windowBounds, period]);

  const effectiveGranularity = windowDays <= 14 ? granularity : "day";

  const scopedParams = useMemo(
    () => ({
      ...windowBounds,
      as_of: asOf || undefined,
      channel: channel || undefined,
      status: status || undefined,
    }),
    [windowBounds, asOf, channel, status]
  );

  const heatmapClamped = windowDays > 31 && Boolean(windowBounds.to);
  const heatmapParams = useMemo(() => {
    if (!heatmapClamped) return scopedParams;
    const minDate = meta?.date_min || "";
    const thirtyOneStart = addDays(windowBounds.to, -30);
    return {
      ...scopedParams,
      from: minDate && thirtyOneStart < minDate ? minDate : thirtyOneStart,
      to: windowBounds.to,
    };
  }, [heatmapClamped, scopedParams, windowBounds.to, meta?.date_min]);

  const profileKey = JSON.stringify({ merchantId, scopedParams, reloadTick, refreshTick, asOfPending });
  const seriesKey = JSON.stringify({ merchantId, scopedParams, metric, effectiveGranularity, reloadTick, refreshTick, asOfPending });
  const hourlyKey = JSON.stringify({ merchantId, heatmapParams, reloadTick, refreshTick, asOfPending });
  const forecastKey = JSON.stringify({ merchantId, reloadTick, refreshTick });
  const anomaliesKey = JSON.stringify({ merchantId, windowBounds, asOf, reloadTick, refreshTick, asOfPending });

  useEffect(() => {
    if (!merchantId || asOfPending) return;
    const controller = new AbortController();
    getMerchantProfile(merchantId, scopedParams, controller.signal)
      .then((data) => setProfileRes({ key: profileKey, data, error: null }))
      .catch((err) => {
        if (!isAbortError(err)) setProfileRes({ key: profileKey, data: null, error: err });
      });
    return () => controller.abort();
  }, [merchantId, asOfPending, scopedParams, profileKey]);

  useEffect(() => {
    if (!merchantId || asOfPending) return;
    const controller = new AbortController();
    getMerchantTimeseries(
      merchantId,
      { ...scopedParams, metric, granularity: effectiveGranularity },
      controller.signal
    )
      .then((data) => setSeriesRes({ key: seriesKey, data, error: null }))
      .catch((err) => {
        if (!isAbortError(err)) setSeriesRes({ key: seriesKey, data: null, error: err });
      });
    return () => controller.abort();
  }, [merchantId, asOfPending, scopedParams, metric, effectiveGranularity, seriesKey]);

  useEffect(() => {
    if (!merchantId || asOfPending) return;
    const controller = new AbortController();
    getMerchantHourly(merchantId, heatmapParams, controller.signal)
      .then((data) => setHourlyRes({ key: hourlyKey, data, error: null }))
      .catch((err) => {
        if (!isAbortError(err)) setHourlyRes({ key: hourlyKey, data: null, error: err });
      });
    return () => controller.abort();
  }, [merchantId, asOfPending, heatmapParams, hourlyKey]);

  useEffect(() => {
    if (!merchantId) return;
    const controller = new AbortController();
    getForecast({ merchant_id: merchantId, history_days: 28 }, controller.signal)
      .then((data) => setForecastRes({ key: forecastKey, data, error: null }))
      .catch((err) => {
        if (!isAbortError(err)) setForecastRes({ key: forecastKey, data: null, error: err });
      });
    return () => controller.abort();
  }, [merchantId, forecastKey]);

  useEffect(() => {
    if (!merchantId || asOfPending) return;
    const controller = new AbortController();
    getAnomalies(
      {
        merchant_id: [merchantId],
        ...windowBounds,
        as_of: asOf || undefined,
        page_size: 20,
      },
      controller.signal
    )
      .then((data) => setAnomaliesRes({ key: anomaliesKey, data, error: null }))
      .catch((err) => {
        if (!isAbortError(err)) setAnomaliesRes({ key: anomaliesKey, data: null, error: err });
      });
    return () => controller.abort();
  }, [merchantId, asOfPending, windowBounds, asOf, anomaliesKey]);

  if (!merchantId) {
    return (
      <Picker
        merchants={merchants}
        loading={filterState.loading}
        error={filterState.error}
        onRetry={onRetryMeta}
        onPick={onPick}
      />
    );
  }

  const profileLoading = asOfPending || profileRes.key !== profileKey;
  const seriesLoading = asOfPending || seriesRes.key !== seriesKey;
  const hourlyLoading = asOfPending || hourlyRes.key !== hourlyKey;
  const forecastLoading = forecastRes.key !== forecastKey;
  const anomaliesLoading = asOfPending || anomaliesRes.key !== anomaliesKey;
  const profile = profileRes.data;
  const merchantAnomalies = anomaliesRes.data?.items ?? [];

  const canShowTest = Boolean(meta?.test_start) && (!asOf || asOf >= meta.test_start);
  const periodOptions = [
    { value: "7", label: "Last 7 days" },
    { value: "14", label: "Last 14 days" },
    { value: "30", label: "Last 30 days" },
    ...(canShowTest ? [{ value: "test", label: `Test period (${meta.test_start}+)` }] : []),
    { value: "all", label: "All available days" },
  ];

  const mixEntries = Object.entries(profile?.channel_mix ?? {}).sort((a, b) => b[1] - a[1]);
  const totalAnomalies = profile ? sumAnomalies(profile.kpis.anomalies) : 0;

  return (
    <>
      <div className={reportOpen ? "no-print space-y-5" : "space-y-5"}>
        <div className="flex flex-wrap items-end gap-3 rounded-xl border border-line bg-surface p-3">
          <Select
            label="Merchant"
            value={merchantId}
            onChange={onPick}
            options={
              merchants.length
                ? merchants.map((m) => ({
                    value: m.merchant_id,
                    label: m.category ? `${m.merchant_id} · ${m.category}` : m.merchant_id,
                  }))
                : [{ value: merchantId, label: merchantId }]
            }
          />
          <Select label="Period" value={period} onChange={setFilter("period")} options={periodOptions} />
          <Select
            label="Payment channel"
            value={channel}
            onChange={setFilter("channel")}
            options={[{ value: "", label: "All channels" }, ...(meta?.channels ?? [])]}
          />
          <Select
            label="Status"
            value={status}
            onChange={setFilter("status")}
            options={[{ value: "", label: "All statuses" }, ...(meta?.statuses ?? [])]}
          />
          <button
            type="button"
            onClick={() => setReportOpen(true)}
            className="inline-flex h-[38px] items-center gap-1.5 rounded-lg bg-brand px-3.5 text-xs font-semibold text-on-brand hover:brightness-110"
          >
            <FileText className="h-4 w-4" aria-hidden />
            {asOf ? "Merchant report (latest run)" : "Merchant report"}
          </button>
        </div>

        {profileRes.error ? (
          <ErrorBanner title={`Failed to load merchant ${merchantId}`} error={profileRes.error} onRetry={retryAll} />
        ) : profileLoading || !profile ? (
          <div className="space-y-4">
            <Skeleton className="h-28" />
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              {Array.from({ length: 4 }, (_, i) => (
                <Skeleton key={i} className="h-24" />
              ))}
            </div>
          </div>
        ) : (
          <>
            <Panel>
              <div className="flex flex-wrap items-center gap-4">
                {profile.health ? (
                  (() => {
                    const h = healthTone(profile.health.health_band);
                    return (
                      <div className={`flex h-16 w-20 flex-col items-center justify-center rounded-xl bg-surface-2 ${h.text}`}>
                        <span className="text-2xl font-bold leading-none">{profile.health.health_score.toFixed(0)}</span>
                        <span className="mt-1 text-[10px] uppercase tracking-wide">{h.label}</span>
                      </div>
                    );
                  })()
                ) : (
                  <div className="flex h-16 w-24 flex-col items-center justify-center rounded-xl bg-surface-2 px-2 text-center text-muted">
                    <span className="text-xs font-semibold">No activity</span>
                    <span className="text-[10px]">in window</span>
                  </div>
                )}

                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h1 className="text-xl font-semibold">{profile.merchant_id}</h1>
                    {profile.is_new_in_test && <Badge tone="blue">New in test</Badge>}
                    {benchmarkBadge(profile.health) && (
                      <Badge tone="blue">{benchmarkBadge(profile.health)}</Badge>
                    )}
                  </div>
                  <p className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted">
                    <span>{profile.category || "Uncategorized"}</span>
                    <span className="inline-flex items-center gap-1 text-xs">
                      <Calendar className="h-3.5 w-3.5" aria-hidden />
                      Active {fmtDay(profile.first_seen)} – {fmtDay(profile.last_seen)}
                    </span>
                  </p>
                  {benchmarkNote(profile.health?.benchmark) && (
                    <p className="mt-1 text-xs text-muted">{benchmarkNote(profile.health.benchmark)}</p>
                  )}
                </div>

                <div className="min-w-[220px] flex-1 sm:flex-none">
                  <p className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-muted">
                    <Layers className="h-3.5 w-3.5" aria-hidden />
                    Channel mix
                  </p>
                  {mixEntries.length === 0 ? (
                    <p className="text-xs text-muted">No transactions in window</p>
                  ) : (
                    <div className="flex flex-wrap gap-1.5">
                      {mixEntries.map(([code, share]) => (
                        <Badge key={code} tone="slate">
                          {channelLabels[code] || code}: {fmtRate(share)}
                        </Badge>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </Panel>

            <MerchantContactCard merchantId={profile.merchant_id} />

            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <KpiCard
                label="Transactions"
                value={fmtNum(profile.kpis.tx_count)}
                delta={fmtDeltaPct(profile.kpis.deltas?.tx_count)}
                hint={profile.kpis.reference_label}
              />
              <KpiCard
                label="Accepted volume"
                value={fmtDzd(profile.kpis.amount_sum)}
                delta={fmtDeltaPct(profile.kpis.deltas?.amount_sum)}
                hint={profile.kpis.reference_label}
              />
              <KpiCard
                label="Decline rate"
                value={fmtRate(profile.kpis.reject_rate)}
                delta={fmtDeltaPp(profile.kpis.deltas?.reject_rate)}
                deltaTone={profile.kpis.deltas?.reject_rate > 0 ? "red" : profile.kpis.deltas?.reject_rate < 0 ? "green" : undefined}
                hint={`Approval ${fmtRate(profile.kpis.approval_rate)} · Cancel ${fmtRate(profile.kpis.cancel_rate)}`}
              />
              <KpiCard
                label="Flagged days"
                value={fmtNum(totalAnomalies)}
                tone={totalAnomalies > 0 ? "amber" : "green"}
                hint={`Critical ${profile.kpis.anomalies?.Critical ?? 0} · High ${profile.kpis.anomalies?.High ?? 0}`}
              />
            </div>
          </>
        )}

        <TimeseriesChart
          title="Merchant activity trend"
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
          title="7-day transaction outlook"
          data={forecastRes.data}
          loading={forecastLoading}
          error={forecastRes.error}
          onRetry={() => setReloadTick((t) => t + 1)}
          isReplay={Boolean(asOf)}
        />

        <HourlyHeatmap
          hourlyRes={hourlyRes.data}
          loading={hourlyLoading}
          error={hourlyRes.error}
          onRetry={() => setReloadTick((t) => t + 1)}
          clamped={heatmapClamped}
        />

        <Panel
          title="Flagged merchant-days in window"
          subtitle="All flagged days for this merchant, including event attributions."
        >
          {anomaliesRes.error ? (
            <ErrorBanner
              title="Failed to load merchant flagged days"
              error={anomaliesRes.error}
              onRetry={() => setReloadTick((t) => t + 1)}
            />
          ) : anomaliesLoading && !anomaliesRes.data ? (
            <Skeleton className="h-28" />
          ) : merchantAnomalies.length === 0 ? (
            <p className="py-2 text-xs text-muted">No flagged days in this window.</p>
          ) : (
            <div className="divide-y divide-line/70">
              {merchantAnomalies.map((item) => (
                <div key={item.anomaly_id} className="space-y-1 py-2.5 text-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={CRITICALITY_TONES[item.criticality] ?? "slate"}>
                      {item.criticality}
                    </Badge>
                    <ExplainedByBadges item={item} />
                    <span className="font-semibold text-fg">{item.signal_label}</span>
                    <span className="text-muted">· {fmtDay(item.day)}</span>
                  </div>
                  {item.explanation && <p className="text-fg-2">{item.explanation}</p>}
                </div>
              ))}
            </div>
          )}
        </Panel>
      </div>

      <MerchantReportModal
        merchantId={merchantId}
        open={reportOpen}
        onClose={() => setReportOpen(false)}
        isReplay={Boolean(asOf)}
      />
    </>
  );
}
