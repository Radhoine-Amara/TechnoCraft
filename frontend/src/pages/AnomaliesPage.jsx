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
import { Badge, ErrorBanner, Panel, Select, Skeleton } from "../components/ui";
import {
  CRITICALITY_LEVELS,
  CRITICALITY_TONES,
  EVIDENCE_LABELS,
  fmtDay,
  fmtMetric,
  fmtNum,
  resolvePeriodBounds,
} from "../lib/format";

const PAGE_SIZE = 20;
const BASELINE_LABELS = { own: "Own history", network: "Network benchmark" };

const SORT_OPTIONS = [
  { value: "anomaly_score", label: "Surprise score" },
  { value: "day", label: "Day" },
  { value: "merchant_id", label: "Merchant ID" },
];

export default function AnomaliesPage({
  filterState,
  onRetryMeta,
  initialAnomalyId = "",
  onClearInitialAnomaly,
  onOpenMerchant,
  onDrilldownPayments,
  refreshTick = 0,
}) {
  const meta = filterState.data;
  const defaultPeriod = meta?.test_start ? "test" : "30";

  const [periodChoice, setPeriodChoice] = useState("");
  const [customFrom, setCustomFrom] = useState("");
  const [customTo, setCustomTo] = useState("");
  const [category, setCategory] = useState("");
  const [merchantId, setMerchantId] = useState("");
  const [criticality, setCriticality] = useState("");
  const [signal, setSignal] = useState("");
  const [minScore, setMinScore] = useState("");
  const [sort, setSort] = useState("anomaly_score");
  const [order, setOrder] = useState("desc");
  const [page, setPage] = useState(1);
  const [selectedId, setSelectedId] = useState(initialAnomalyId);
  const [reloadTick, setReloadTick] = useState(0);

  const [listRes, setListRes] = useState({ key: "", data: null, error: null });
  const [detailRes, setDetailRes] = useState({ key: "", data: null, error: null });

  const activeAnomalyId = initialAnomalyId || selectedId;
  const activePeriod = periodChoice || defaultPeriod;

  const windowBounds = useMemo(() => {
    const bounds = resolvePeriodBounds({ period: activePeriod, customFrom, customTo }, meta);
    // Guarantee test-period default even while meta resolves cleanly
    if (activePeriod === "test" && meta?.test_start && meta?.date_max) {
      return { from: meta.test_start, to: meta.date_max };
    }
    return bounds;
  }, [activePeriod, customFrom, customTo, meta]);

  // Do NOT send channel or status to /anomalies.
  // Wait for meta when period is "test" so we never leak training-period rows before test_start is known.
  const canFetch = Boolean(meta || activePeriod !== "test");
  const queryParams = useMemo(
    () => ({
      ...windowBounds,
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
    [windowBounds, category, merchantId, criticality, signal, minScore, sort, order, page]
  );

  const listKey = JSON.stringify({ queryParams, reloadTick, refreshTick, canFetch });
  const detailKey = activeAnomalyId ? `${activeAnomalyId}|${reloadTick}|${refreshTick}` : "";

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
    if (!activeAnomalyId) return;
    const controller = new AbortController();
    getAnomalyDetail(activeAnomalyId, controller.signal)
      .then((data) => setDetailRes({ key: detailKey, data, error: null }))
      .catch((err) => {
        if (!isAbortError(err)) setDetailRes({ key: detailKey, data: null, error: err });
      });
    return () => controller.abort();
  }, [activeAnomalyId, detailKey]);

  const retryAll = useCallback(() => {
    onRetryMeta?.();
    setReloadTick((t) => t + 1);
  }, [onRetryMeta]);

  const listLoading = !canFetch || listRes.key !== listKey;
  const pageData = listRes.data;
  const pages = pageData ? Math.max(1, Math.ceil(pageData.total / PAGE_SIZE)) : 1;

  const detailLoading = Boolean(activeAnomalyId) && detailRes.key !== detailKey;
  const detail = detailRes.data;

  const periodOptions = [
    ...(meta?.test_start ? [{ value: "test", label: `Test period (${meta.test_start} – ${meta.date_max})` }] : []),
    { value: "7", label: "Last 7 days" },
    { value: "14", label: "Last 14 days" },
    { value: "30", label: "Last 30 days" },
    { value: "all", label: "All available days" },
    { value: "custom", label: "Custom range" },
  ];

  const closeDetail = () => {
    setSelectedId("");
    onClearInitialAnomaly?.();
  };

  return (
    <div className="space-y-5">
      {filterState.error && (
        <ErrorBanner title="Could not load filter options" error={filterState.error} onRetry={onRetryMeta} />
      )}

      <div className="space-y-2 rounded-xl border border-line bg-ink-900 p-3">
        <div className="flex flex-wrap items-end gap-3">
          <Select
            label="Period"
            value={activePeriod}
            onChange={(v) => {
              setPeriodChoice(v);
              setPage(1);
            }}
            options={periodOptions}
          />
          {activePeriod === "custom" && (
            <>
              <label className="flex min-w-36 flex-1 flex-col gap-1 text-xs text-mist">
                From
                <input
                  type="date"
                  value={customFrom || meta?.test_start || meta?.date_min || ""}
                  min={meta?.date_min || undefined}
                  max={customTo || meta?.date_max || undefined}
                  onChange={(e) => {
                    setCustomFrom(e.target.value);
                    setPage(1);
                  }}
                  className="rounded-lg border border-line bg-ink-800 px-3 py-2 text-sm text-slate-100"
                />
              </label>
              <label className="flex min-w-36 flex-1 flex-col gap-1 text-xs text-mist">
                To
                <input
                  type="date"
                  value={customTo || meta?.date_max || ""}
                  min={customFrom || meta?.date_min || undefined}
                  max={meta?.date_max || undefined}
                  onChange={(e) => {
                    setCustomTo(e.target.value);
                    setPage(1);
                  }}
                  className="rounded-lg border border-line bg-ink-800 px-3 py-2 text-sm text-slate-100"
                />
              </label>
            </>
          )}
          <Select
            label="Category"
            value={category}
            onChange={(v) => {
              setCategory(v);
              setPage(1);
            }}
            options={[{ value: "", label: "All categories" }, ...(meta?.categories ?? [])]}
          />
          <Select
            label="Merchant"
            value={merchantId}
            onChange={(v) => {
              setMerchantId(v);
              setPage(1);
            }}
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
            onChange={(v) => {
              setCriticality(v);
              setPage(1);
            }}
            options={[
              { value: "", label: "All criticalities" },
              ...CRITICALITY_LEVELS.map((c) => ({ value: c, label: c })),
            ]}
          />
          <label className="flex min-w-36 flex-1 flex-col gap-1 text-xs text-mist">
            Signal code
            <input
              value={signal}
              maxLength={40}
              onChange={(e) => {
                setSignal(e.target.value);
                setPage(1);
              }}
              placeholder="e.g. S3_decline"
              className="rounded-lg border border-line bg-ink-800 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500"
            />
          </label>
          <Select
            label="Min score"
            value={minScore}
            onChange={(v) => {
              setMinScore(v);
              setPage(1);
            }}
            options={[
              { value: "", label: "Any score" },
              { value: "0.5", label: "≥ 0.50" },
              { value: "0.7", label: "≥ 0.70" },
              { value: "0.85", label: "≥ 0.85" },
            ]}
          />
        </div>
        <p className="flex items-center gap-1.5 text-xs text-mist">
          <Info className="h-3.5 w-3.5 shrink-0" aria-hidden />
          <span>
            Defaulting to the test period so training-period days are excluded. Channel and payment status filters do not apply to merchant-day anomalies.
          </span>
        </p>
      </div>

      <div className="grid gap-5 lg:grid-cols-5">
        <Panel
          title="Flagged merchant-days"
          subtitle={pageData ? `${fmtNum(pageData.total)} anomalies match` : "Loading anomalies…"}
          className={activeAnomalyId ? "lg:col-span-3" : "lg:col-span-5"}
          action={
            <div className="flex items-end gap-2">
              <Select
                label="Sort"
                value={sort}
                onChange={(v) => {
                  setSort(v);
                  setPage(1);
                }}
                options={SORT_OPTIONS}
                className="min-w-36"
              />
              <button
                type="button"
                onClick={() => {
                  setOrder((o) => (o === "asc" ? "desc" : "asc"));
                  setPage(1);
                }}
                className="inline-flex h-[38px] items-center gap-1.5 rounded-lg border border-line bg-ink-800 px-3 text-xs font-medium text-slate-100 hover:bg-ink-700"
              >
                <ArrowDownUp className="h-3.5 w-3.5 text-mist" aria-hidden />
                {order === "asc" ? "Asc" : "Desc"}
              </button>
            </div>
          }
        >
          {listRes.error ? (
            <ErrorBanner title="Failed to load anomalies" error={listRes.error} onRetry={retryAll} />
          ) : listLoading || !pageData ? (
            <Skeleton className="h-80" />
          ) : pageData.items.length === 0 ? (
            <p className="text-sm text-mist">No anomalies match these filters.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[600px] text-left text-sm">
                <thead className="text-xs text-mist">
                  <tr className="border-b border-line">
                    <th className="py-2 pr-3 font-medium">Day</th>
                    <th className="py-2 pr-3 font-medium">Merchant</th>
                    <th className="py-2 pr-3 font-medium">Signal</th>
                    <th className="py-2 pr-3 font-medium">Criticality</th>
                    <th className="py-2 pr-3 text-right font-medium">Score</th>
                    <th className="py-2 font-medium">Baseline</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {pageData.items.map((a) => {
                    const isSelected = a.anomaly_id === activeAnomalyId;
                    return (
                      <tr
                        key={a.anomaly_id}
                        onClick={() => {
                          onClearInitialAnomaly?.();
                          setSelectedId(a.anomaly_id);
                        }}
                        className={`cursor-pointer ${
                          isSelected ? "bg-ink-700/70" : "hover:bg-ink-800/60"
                        }`}
                      >
                        <td className="py-2.5 pr-3 whitespace-nowrap">{fmtDay(a.day)}</td>
                        <td className="py-2.5 pr-3">
                          <span className="font-medium text-slate-100">{a.merchant_id}</span>
                          {a.category && <span className="block text-xs text-mist">{a.category}</span>}
                        </td>
                        <td className="py-2.5 pr-3">
                          <span className="text-slate-200">{a.signal_label}</span>
                          <span className="block text-[11px] text-mist">{a.signal_type}</span>
                        </td>
                        <td className="py-2.5 pr-3">
                          <Badge tone={CRITICALITY_TONES[a.criticality] ?? "slate"}>{a.criticality}</Badge>
                        </td>
                        <td className="py-2.5 pr-3 text-right font-semibold text-brass">
                          {fmtMetric(a.anomaly_score, 2)}
                        </td>
                        <td className="py-2.5">
                          {a.baseline_source === "network" ? (
                            <Badge tone="blue">Network</Badge>
                          ) : (
                            <span className="text-xs text-mist">{a.baseline_source || "own"}</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          <div className="mt-4 flex items-center justify-between text-sm text-mist">
            <span>
              Page {page} of {pages}
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setPage((p) => p - 1)}
                disabled={page <= 1}
                aria-label="Previous page"
                className="rounded-lg border border-line p-1.5 disabled:opacity-40"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={() => setPage((p) => p + 1)}
                disabled={page >= pages}
                aria-label="Next page"
                className="rounded-lg border border-line p-1.5 disabled:opacity-40"
              >
                <ChevronRight className="h-4 w-4" />
              </button>
            </div>
          </div>
        </Panel>

        {activeAnomalyId && (
          <Panel
            title="Anomaly evidence & drill-down"
            subtitle={activeAnomalyId}
            className="lg:col-span-2"
            action={
              <button
                type="button"
                onClick={closeDetail}
                aria-label="Close anomaly detail"
                className="rounded-lg p-1 text-mist hover:bg-ink-800 hover:text-slate-100"
              >
                <X className="h-4 w-4" />
              </button>
            }
          >
            {detailRes.error ? (
              <ErrorBanner title="Failed to load anomaly detail" error={detailRes.error} onRetry={retryAll} />
            ) : detailLoading || !detail ? (
              <Skeleton className="h-72" />
            ) : (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={CRITICALITY_TONES[detail.criticality] ?? "slate"}>{detail.criticality}</Badge>
                  <Badge tone="slate">{detail.signal_type}</Badge>
                  {detail.baseline_source === "network" && <Badge tone="blue">Network Benchmark</Badge>}
                  <span className="ml-auto text-xs font-semibold text-brass">
                    Score {fmtMetric(detail.anomaly_score, 2)}
                  </span>
                </div>

                <div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => onOpenMerchant(detail.merchant_id)}
                      className="inline-flex items-center gap-1 text-base font-semibold text-sky-300 hover:underline"
                    >
                      {detail.merchant_id}
                      <ExternalLink className="h-3.5 w-3.5" aria-hidden />
                    </button>
                    <span className="text-xs text-mist">
                      {fmtDay(detail.day)} · {detail.category || "Uncategorized"}
                    </span>
                  </div>
                  <p className="mt-2 text-sm leading-relaxed text-slate-200">{detail.explanation}</p>
                </div>

                <dl className="space-y-2 rounded-lg bg-ink-950/60 p-3 text-xs">
                  <div className="flex gap-2">
                    <User className="mt-0.5 h-3.5 w-3.5 shrink-0 text-mist" aria-hidden />
                    <div>
                      <dt className="sr-only">Owner team</dt>
                      <dd className="text-slate-200">
                        <span className="text-mist">Owner: </span>
                        {detail.owner_team}
                      </dd>
                    </div>
                  </div>
                  <div className="flex gap-2">
                    <Wrench className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brass" aria-hidden />
                    <div>
                      <dt className="sr-only">Recommended action</dt>
                      <dd className="text-slate-200">
                        <span className="text-mist">Action: </span>
                        {detail.recommended_action}
                      </dd>
                    </div>
                  </div>
                </dl>

                {detail.evidence && Object.keys(detail.evidence).length > 0 && (
                  <div>
                    <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-mist">
                      Supporting evidence
                    </h3>
                    <dl className="grid grid-cols-2 gap-2 text-xs">
                      {Object.entries(EVIDENCE_LABELS)
                        .filter(([k]) => detail.evidence[k] != null && detail.evidence[k] !== "")
                        .map(([k, label]) => [k, label, detail.evidence[k]])
                        .map(([k, label, v]) => (
                        <div key={k} className="rounded-lg border border-line/60 bg-ink-800/60 px-2.5 py-2">
                          <dt className="truncate text-[11px] text-mist">{label}</dt>
                          <dd className="mt-0.5 font-semibold text-slate-100">
                            {k === "baseline_source" ? (BASELINE_LABELS[v] ?? String(v)) : String(v)}
                          </dd>
                        </div>
                      ))}
                    </dl>
                  </div>
                )}

                {detail.drilldown?.transactions_query && (
                  <button
                    type="button"
                    onClick={() => onDrilldownPayments(detail.drilldown.transactions_query)}
                    className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-brass px-4 py-2 text-sm font-semibold text-ink-950 hover:brightness-110"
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
