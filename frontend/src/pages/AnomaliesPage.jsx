import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowDownUp,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Info,
  ReceiptText,
  User,
  Wrench,
  X,
} from "lucide-react";
import { getAnomalies, getAnomalyDetail, isAbortError } from "../api/client";
import ExplainedByBadges from "../components/ExplainedByBadges";
import MerchantContactCard from "../components/MerchantContactCard";
import { Badge, ErrorBanner, Panel, Select, Skeleton } from "../components/ui";
import {
  BASELINE_LABELS,
  CRITICALITY_LEVELS,
  CRITICALITY_TONES,
  EVIDENCE_LABELS,
  fmtDay,
  fmtMetric,
  fmtNum,
  resolvePeriodBounds,
} from "../lib/format";

const PAGE_SIZE = 20;

const SORT_OPTIONS = [
  { value: "day", label: "Day" },
  { value: "merchant_id", label: "Merchant ID" },
  { value: "anomaly_score", label: "Anomaly score" },
];

export default function AnomaliesPage({
  filterState,
  onRetryMeta,
  anomalyId = "",
  onSelectAnomaly,
  anomalyFilters,
  onAnomalyFiltersChange,
  onOpenMerchant,
  onDrilldownPayments,
  asOf = "",
  asOfPending = false,
  refreshTick = 0,
}) {
  const meta = filterState.data;
  const canShowTest = Boolean(meta?.test_start) && (!asOf || asOf >= meta.test_start);
  const defaultPeriod = canShowTest ? "test" : "30";

  const {
    period: periodChoice,
    customFrom,
    customTo,
    category,
    merchantId,
    criticality,
    signal,
    minScore,
    sort,
    order,
    page,
  } = anomalyFilters;

  const [reloadTick, setReloadTick] = useState(0);
  const [listRes, setListRes] = useState({ key: "", data: null, error: null });
  const [detailRes, setDetailRes] = useState({ key: "", data: null, error: null });

  const updateFilter = (patch, options) => {
    onAnomalyFiltersChange((prev) => ({ ...prev, ...patch, page: patch.page ?? 1 }), options);
  };

  const activePeriod =
    periodChoice === "test" && !canShowTest ? "30" : periodChoice || defaultPeriod;

  const windowBounds = useMemo(
    () => resolvePeriodBounds({ period: activePeriod, customFrom, customTo }, meta, asOf),
    [activePeriod, customFrom, customTo, meta, asOf]
  );

  // Do NOT send channel or status to /anomalies.
  // Wait for meta when period is "test" or asOf is pending validation.
  const canFetch = !asOfPending && Boolean(meta || activePeriod !== "test");
  const queryParams = useMemo(
    () => ({
      ...windowBounds,
      as_of: asOf || undefined,
      category: category || undefined,
      merchant_id: merchantId ? [merchantId] : undefined,
      criticality: criticality || undefined,
      signal: signal.trim() || undefined,
      min_score: minScore !== "" ? Number(minScore) : undefined,
      sort,
      order,
      page,
      page_size: PAGE_SIZE,
    }),
    [windowBounds, asOf, category, merchantId, criticality, signal, minScore, sort, order, page]
  );

  const listKey = JSON.stringify({ queryParams, reloadTick, refreshTick, canFetch });
  const detailKey = anomalyId ? `${anomalyId}|${asOf}|${reloadTick}|${refreshTick}|${asOfPending}` : "";

  useEffect(() => {
    if (!canFetch) return;
    const controller = new AbortController();
    getAnomalies(queryParams, controller.signal)
      .then((data) => setListRes({ key: listKey, data, error: null }))
      .catch((err) => {
        if (!isAbortError(err)) setListRes({ key: listKey, data: null, error: err });
      });
    return () => controller.abort();
  }, [canFetch, queryParams, listKey]);

  useEffect(() => {
    if (!anomalyId || asOfPending) return;
    const controller = new AbortController();
    getAnomalyDetail(anomalyId, asOf ? { as_of: asOf } : undefined, controller.signal)
      .then((data) => setDetailRes({ key: detailKey, data, error: null }))
      .catch((err) => {
        if (!isAbortError(err)) setDetailRes({ key: detailKey, data: null, error: err });
      });
    return () => controller.abort();
  }, [anomalyId, asOf, asOfPending, detailKey]);

  const retryAll = useCallback(() => {
    onRetryMeta?.();
    setReloadTick((t) => t + 1);
  }, [onRetryMeta]);

  const listLoading = !canFetch || listRes.key !== listKey;
  const pageData = listRes.data;
  const pages = pageData ? Math.max(1, Math.ceil(pageData.total / PAGE_SIZE)) : 1;

  const detailLoading = Boolean(anomalyId) && (asOfPending || detailRes.key !== detailKey);
  const detail = detailRes.data;

  const maxDate = asOf && (!meta?.date_max || asOf < meta.date_max) ? asOf : meta?.date_max;

  const periodOptions = [
    ...(canShowTest ? [{ value: "test", label: `Test period (${meta.test_start} – ${maxDate})` }] : []),
    { value: "7", label: "Last 7 days" },
    { value: "14", label: "Last 14 days" },
    { value: "30", label: "Last 30 days" },
    { value: "all", label: "All available days" },
    { value: "custom", label: "Custom range" },
  ];

  const closeDetail = () => {
    onSelectAnomaly?.("");
  };

  return (
    <div className="space-y-5">
      {filterState.error && (
        <ErrorBanner title="Could not load filter options" error={filterState.error} onRetry={onRetryMeta} />
      )}

      <div className="space-y-2 rounded-xl border border-line bg-surface p-3">
        <div className="flex flex-wrap items-end gap-3">
          <Select
            label="Period"
            value={activePeriod}
            onChange={(v) => updateFilter({ period: v })}
            options={periodOptions}
          />
          {activePeriod === "custom" && (
            <>
              <label className="flex min-w-36 flex-1 flex-col gap-1 text-xs text-muted">
                From
                <input
                  type="date"
                  value={customFrom || meta?.test_start || meta?.date_min || ""}
                  min={meta?.date_min || undefined}
                  max={customTo && maxDate && customTo < maxDate ? customTo : maxDate || undefined}
                  onChange={(e) => updateFilter({ period: "custom", customFrom: e.target.value })}
                  className="rounded-lg border border-line bg-surface-2 px-3 py-2 text-sm text-fg"
                />
              </label>
              <label className="flex min-w-36 flex-1 flex-col gap-1 text-xs text-muted">
                To
                <input
                  type="date"
                  value={customTo && maxDate && customTo > maxDate ? maxDate : customTo || maxDate || ""}
                  min={customFrom || meta?.date_min || undefined}
                  max={maxDate || undefined}
                  onChange={(e) => updateFilter({ period: "custom", customTo: e.target.value })}
                  className="rounded-lg border border-line bg-surface-2 px-3 py-2 text-sm text-fg"
                />
              </label>
            </>
          )}
          <Select
            label="Category"
            value={category}
            onChange={(v) => updateFilter({ category: v })}
            options={[{ value: "", label: "All categories" }, ...(meta?.categories ?? [])]}
          />
          <Select
            label="Merchant"
            value={merchantId}
            onChange={(v) => updateFilter({ merchantId: v })}
            options={[
              { value: "", label: "All merchants" },
              ...(meta?.merchants ?? []).map((m) => ({
                value: m.merchant_id,
                label: m.category ? `${m.merchant_id} · ${m.category}` : m.merchant_id,
              })),
            ]}
          />
          <Select
            label="Criticality"
            value={criticality}
            onChange={(v) => updateFilter({ criticality: v })}
            options={[
              { value: "", label: "All criticalities" },
              ...CRITICALITY_LEVELS.map((c) => ({ value: c, label: c })),
            ]}
          />
          <label className="flex min-w-36 flex-1 flex-col gap-1 text-xs text-muted">
            Signal code
            <input
              value={signal}
              maxLength={40}
              onChange={(e) => updateFilter({ signal: e.target.value }, { replace: true })}
              placeholder="e.g. S3_decline"
              className="rounded-lg border border-line bg-surface-2 px-3 py-2 text-sm text-fg placeholder:text-subtle"
            />
          </label>
          <Select
            label="Min score"
            value={minScore}
            onChange={(v) => updateFilter({ minScore: v })}
            options={[
              { value: "", label: "Any score" },
              { value: "0.5", label: "≥ 0.50" },
              { value: "0.7", label: "≥ 0.70" },
              { value: "0.85", label: "≥ 0.85" },
            ]}
          />
        </div>
        <p className="flex items-center gap-1.5 text-xs text-muted">
          <Info className="h-3.5 w-3.5 shrink-0" aria-hidden />
          <span>
            Defaulting to the test period so training-period days are excluded. Channel and payment status filters do not apply to merchant-day anomalies.
          </span>
        </p>
      </div>

      <div className="grid gap-5 lg:grid-cols-5">
        <Panel
          title="Flagged merchant-days"
          subtitle={pageData ? `${fmtNum(pageData.total)} flagged days match` : "Loading flagged days…"}
          className={anomalyId ? "lg:col-span-3" : "lg:col-span-5"}
          action={
            <div className="flex items-end gap-2">
              <Select
                label="Sort"
                value={sort}
                onChange={(v) => updateFilter({ sort: v })}
                options={SORT_OPTIONS}
                className="min-w-36"
              />
              <button
                type="button"
                onClick={() => updateFilter({ order: order === "asc" ? "desc" : "asc" })}
                className="inline-flex h-[38px] items-center gap-1.5 rounded-lg border border-line bg-surface-2 px-3 text-xs font-medium text-fg hover:bg-surface-3"
              >
                <ArrowDownUp className="h-3.5 w-3.5 text-muted" aria-hidden />
                {order === "asc" ? "Asc" : "Desc"}
              </button>
            </div>
          }
        >
          {listRes.error ? (
            <ErrorBanner title="Failed to load flagged days" error={listRes.error} onRetry={retryAll} />
          ) : listLoading || !pageData ? (
            <Skeleton className="h-80" />
          ) : pageData.items.length === 0 ? (
            <p className="text-sm text-muted">No flagged days match these filters.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[600px] text-left text-sm">
                <thead className="text-xs text-muted">
                  <tr className="border-b border-line">
                    <th className="py-2 pr-3 font-medium">Criticality</th>
                    <th className="py-2 pr-3 font-medium">Observed signal</th>
                    <th className="py-2 pr-3 font-medium">Merchant</th>
                    <th className="py-2 pr-3 font-medium">Day</th>
                    <th
                      className="py-2 pr-3 text-right font-medium"
                      title="How unusual the day is, from 0 to 1. Flagged days score 0.5 or more."
                    >
                      Anomaly score
                    </th>
                    <th className="py-2 font-medium">Baseline</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {pageData.items.map((a) => {
                    const isSelected = a.anomaly_id === anomalyId;
                    return (
                      <tr
                        key={a.anomaly_id}
                        onClick={() => onSelectAnomaly?.(a.anomaly_id)}
                        className={`cursor-pointer ${
                          isSelected ? "bg-surface-3/70" : "hover:bg-surface-2/60"
                        }`}
                      >
                        <td className="py-2.5 pr-3">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge tone={CRITICALITY_TONES[a.criticality] ?? "slate"}>{a.criticality}</Badge>
                            <ExplainedByBadges item={a} />
                          </div>
                        </td>
                        <td className="py-2.5 pr-3">
                          <span className="font-medium text-fg">{a.signal_label}</span>
                          <span className="block text-[11px] text-muted">{a.signal_type}</span>
                        </td>
                        <td className="py-2.5 pr-3">
                          <span className="font-medium text-fg">{a.merchant_id}</span>
                          {a.category && <span className="block text-xs text-muted">{a.category}</span>}
                        </td>
                        <td className="py-2.5 pr-3 whitespace-nowrap">{fmtDay(a.day)}</td>
                        <td className="py-2.5 pr-3 text-right tabular-nums font-medium text-fg">
                          {fmtMetric(a.anomaly_score, 2)}
                        </td>
                        <td className="py-2.5">
                          {a.baseline_source && a.baseline_source !== "own" ? (
                            <Badge tone="blue">{BASELINE_LABELS[a.baseline_source] ?? "Benchmark"}</Badge>
                          ) : (
                            <span className="text-xs text-muted">{BASELINE_LABELS.own}</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          <div className="mt-4 flex items-center justify-between text-sm text-muted">
            <span>
              Page {page} of {pages}
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => updateFilter({ page: page - 1 })}
                disabled={page <= 1}
                aria-label="Previous page"
                className="rounded-lg border border-line p-1.5 disabled:opacity-40"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={() => updateFilter({ page: page + 1 })}
                disabled={page >= pages}
                aria-label="Next page"
                className="rounded-lg border border-line p-1.5 disabled:opacity-40"
              >
                <ChevronRight className="h-4 w-4" />
              </button>
            </div>
          </div>
        </Panel>

        {anomalyId && (
          <Panel
            title="Observed vs usual & drill-down"
            subtitle={anomalyId}
            className="lg:col-span-2"
            action={
              <button
                type="button"
                onClick={closeDetail}
                aria-label="Close detail"
                className="rounded-lg p-1 text-muted hover:bg-surface-2 hover:text-fg"
              >
                <X className="h-4 w-4" />
              </button>
            }
          >
            {detailRes.error ? (
              <ErrorBanner title="Failed to load detail" error={detailRes.error} onRetry={retryAll} />
            ) : detailLoading || !detail ? (
              <Skeleton className="h-72" />
            ) : (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={CRITICALITY_TONES[detail.criticality] ?? "slate"}>{detail.criticality}</Badge>
                  <Badge tone="slate">{detail.signal_label}</Badge>
                  {detail.baseline_source && detail.baseline_source !== "own" && (
                    <Badge tone="blue">{BASELINE_LABELS[detail.baseline_source] ?? "Benchmark"}</Badge>
                  )}
                  <ExplainedByBadges item={detail} />
                </div>

                <div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => onOpenMerchant(detail.merchant_id)}
                      className="inline-flex items-center gap-1 text-base font-semibold text-info-fg hover:underline"
                    >
                      {detail.merchant_id}
                      <ExternalLink className="h-3.5 w-3.5" aria-hidden />
                    </button>
                    <span className="text-xs text-muted">
                      {fmtDay(detail.day)} · {detail.category || "Uncategorized"}
                    </span>
                  </div>
                  <p className="mt-2 text-sm leading-relaxed text-fg">{detail.explanation}</p>
                  {detail.evidence?.rarity && (
                    <p className="mt-1.5 text-xs font-medium text-warning-fg">
                      Rarity: {String(detail.evidence.rarity)}
                    </p>
                  )}
                </div>

                <dl className="space-y-2 rounded-lg bg-canvas/60 p-3 text-xs">
                  <div className="flex gap-2">
                    <User className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted" aria-hidden />
                    <div>
                      <dt className="sr-only">Owner team</dt>
                      <dd className="text-fg">
                        <span className="text-muted">Owner: </span>
                        {detail.owner_team}
                      </dd>
                    </div>
                  </div>
                  <div className="flex gap-2">
                    <Wrench className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand-fg" aria-hidden />
                    <div>
                      <dt className="sr-only">Recommended action</dt>
                      <dd className="text-fg">
                        <span className="text-muted">Action: </span>
                        {detail.recommended_action}
                      </dd>
                    </div>
                  </div>
                </dl>

                <MerchantContactCard merchantId={detail.merchant_id} compact />

                {detail.evidence && Object.keys(detail.evidence).length > 0 && (
                  <div>
                    <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted">
                      Observed vs expected figures
                    </h3>
                    <dl className="grid grid-cols-2 gap-2 text-xs">
                      {Object.entries(EVIDENCE_LABELS)
                        .filter(([k]) => detail.evidence[k] != null && detail.evidence[k] !== "")
                        .map(([k, label]) => [k, label, detail.evidence[k]])
                        .map(([k, label, v]) => (
                          <div key={k} className="rounded-lg border border-line/60 bg-surface-2/60 px-2.5 py-2">
                            <dt className="truncate text-[11px] text-muted">{label}</dt>
                            <dd className="mt-0.5 font-semibold text-fg">
                              {k === "baseline_source" ? (BASELINE_LABELS[v] ?? String(v)) : String(v)}
                            </dd>
                          </div>
                        ))}
                    </dl>
                  </div>
                )}

                <p className="text-[11px] text-muted">
                  Signal code: {detail.signal_type} · Anomaly score: {fmtMetric(detail.anomaly_score, 2)}
                </p>

                {detail.drilldown?.transactions_query && (
                  <button
                    type="button"
                    onClick={() =>
                      onDrilldownPayments(detail.drilldown.transactions_query, detail.anomaly_id)
                    }
                    className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-brand px-4 py-2 text-sm font-semibold text-on-brand hover:brightness-110"
                  >
                    <ReceiptText className="h-4 w-4" aria-hidden />
                    Show me the payments
                  </button>
                )}
              </div>
            )}
          </Panel>
        )}
      </div>
    </div>
  );
}
