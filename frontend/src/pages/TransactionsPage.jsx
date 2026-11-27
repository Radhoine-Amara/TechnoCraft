import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowDownUp, ChevronLeft, ChevronRight, X } from "lucide-react";
import { getTransactions, isAbortError, parseTransactionsQuery } from "../api/client";
import { Badge, ErrorBanner, Panel, Select, Skeleton } from "../components/ui";
import { fmtNum, fmtTimestamp, resolvePeriodBounds } from "../lib/format";

const PAGE_SIZE = 25;

const STATUS_TONE = {
  accepted: "green",
  declined: "red",
  cancelled: "amber",
  refunded: "amber",
  other: "slate",
};

const SORT_OPTIONS = [
  { value: "ts", label: "Timestamp" },
  { value: "amount", label: "Amount (DZD)" },
  { value: "merchant_id", label: "Merchant ID" },
];

export default function TransactionsPage({
  filterState,
  onRetryMeta,
  drilldownQuery = "",
  onClearDrilldown,
  onOpenMerchant,
  asOf = "",
  refreshTick = 0,
}) {
  const meta = filterState.data;
  const parsedDrilldown = useMemo(
    () => (drilldownQuery ? parseTransactionsQuery(drilldownQuery) : null),
    [drilldownQuery]
  );

  // When "All dates" is selected, omit `from` and `to` completely so backend returns newest first.
  const [period, setPeriod] = useState("all_dates");
  const [customFrom, setCustomFrom] = useState("");
  const [customTo, setCustomTo] = useState("");
  const [channel, setChannel] = useState("");
  const [category, setCategory] = useState("");
  const [status, setStatus] = useState("");
  const [merchantId, setMerchantId] = useState("");
  const [hour, setHour] = useState("");
  const [sort, setSort] = useState("ts");
  const [order, setOrder] = useState("desc");
  const [page, setPage] = useState(1);
  const [reloadTick, setReloadTick] = useState(0);

  const [txRes, setTxRes] = useState({ key: "", data: null, error: null });

  const effectivePeriod = parsedDrilldown?.from || parsedDrilldown?.to ? "custom" : period;
  const effectiveFrom = parsedDrilldown?.from || customFrom;
  const effectiveTo = parsedDrilldown?.to || customTo;
  const effectiveMerchant = parsedDrilldown?.merchant_id ?? merchantId;
  const effectiveChannel = parsedDrilldown?.channel ?? channel;
  const effectiveCategory = parsedDrilldown?.category ?? category;
  const effectiveStatus = parsedDrilldown?.status ?? status;
  const effectiveHour = parsedDrilldown?.hour ?? hour;

  const clearDrilldownState = () => {
    onClearDrilldown?.();
    setPeriod("all_dates");
    setCustomFrom("");
    setCustomTo("");
    setMerchantId("");
    setChannel("");
    setCategory("");
    setStatus("");
    setHour("");
    setPage(1);
  };

  const windowBounds = useMemo(() => {
    if (effectivePeriod === "all_dates") return {};
    return resolvePeriodBounds(
      { period: effectivePeriod, customFrom: effectiveFrom, customTo: effectiveTo },
      meta,
      asOf
    );
  }, [effectivePeriod, effectiveFrom, effectiveTo, meta, asOf]);

  const queryParams = useMemo(
    () => ({
      ...windowBounds,
      as_of: asOf || undefined,
      channel: effectiveChannel || undefined,
      category: effectiveCategory || undefined,
      status: effectiveStatus || undefined,
      merchant_id: effectiveMerchant ? [effectiveMerchant] : undefined,
      hour: effectiveHour !== "" ? Number(effectiveHour) : undefined,
      sort,
      order,
      page,
      page_size: PAGE_SIZE,
    }),
    [
      windowBounds,
      asOf,
      effectiveChannel,
      effectiveCategory,
      effectiveStatus,
      effectiveMerchant,
      effectiveHour,
      sort,
      order,
      page,
    ]
  );

  const txKey = JSON.stringify({ queryParams, reloadTick, refreshTick });

  useEffect(() => {
    const controller = new AbortController();
    getTransactions(queryParams, controller.signal)
      .then((data) => setTxRes({ key: txKey, data, error: null }))
      .catch((err) => {
        if (!isAbortError(err)) setTxRes({ key: txKey, data: null, error: err });
      });
    return () => controller.abort();
  }, [queryParams, txKey]);

  const retryAll = useCallback(() => {
    onRetryMeta?.();
    setReloadTick((t) => t + 1);
  }, [onRetryMeta]);

  const channelLabels = useMemo(
    () => Object.fromEntries((meta?.channels ?? []).map((c) => [c.value, c.label])),
    [meta]
  );

  const loading = txRes.key !== txKey;
  const pageData = txRes.data;
  const pages = pageData ? Math.max(1, Math.ceil(pageData.total / PAGE_SIZE)) : 1;

  const maxDate = asOf && (!meta?.date_max || asOf < meta.date_max) ? asOf : meta?.date_max;
  const canShowTest = Boolean(meta?.test_start) && (!asOf || asOf >= meta.test_start);

  const periodOptions = [
    { value: "all_dates", label: "All dates (newest first)" },
    { value: "7", label: "Last 7 days" },
    { value: "14", label: "Last 14 days" },
    { value: "30", label: "Last 30 days" },
    ...(canShowTest ? [{ value: "test", label: `Test period (${meta.test_start}+)` }] : []),
    { value: "custom", label: "Custom dates" },
  ];

  const hourOptions = [
    { value: "", label: "All hours" },
    ...Array.from({ length: 24 }, (_, h) => ({ value: String(h), label: `${String(h).padStart(2, "0")}:00` })),
  ];

  return (
    <div className="space-y-5">
      {parsedDrilldown && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-brass/40 bg-brass/10 px-4 py-2.5 text-xs text-amber-100">
          <span>
            Showing drill-down payments for <strong>{effectiveMerchant || "selected flagged day"}</strong>
            {!effectiveFrom
              ? ""
              : effectiveTo && effectiveTo !== effectiveFrom
                ? ` from ${effectiveFrom} to ${effectiveTo}`
                : ` on ${effectiveFrom}`}
          </span>
          <button
            type="button"
            onClick={clearDrilldownState}
            className="inline-flex items-center gap-1 rounded-md border border-brass/40 px-2.5 py-1 text-xs font-medium hover:bg-brass/20"
          >
            <X className="h-3.5 w-3.5" aria-hidden />
            Clear drill-down
          </button>
        </div>
      )}

      <div className="flex flex-wrap items-end gap-3 rounded-xl border border-line bg-ink-900 p-3">
        <Select
          label="Dates"
          value={effectivePeriod}
          onChange={(v) => {
            onClearDrilldown?.();
            setPeriod(v);
            setPage(1);
          }}
          options={periodOptions}
        />
        {effectivePeriod === "custom" && (
          <>
            <label className="flex min-w-36 flex-1 flex-col gap-1 text-xs text-mist">
              From
              <input
                type="date"
                value={effectiveFrom}
                min={meta?.date_min || undefined}
                max={effectiveTo && maxDate && effectiveTo < maxDate ? effectiveTo : maxDate || undefined}
                onChange={(e) => {
                  onClearDrilldown?.();
                  setPeriod("custom");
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
                value={effectiveTo && maxDate && effectiveTo > maxDate ? maxDate : effectiveTo}
                min={effectiveFrom || meta?.date_min || undefined}
                max={maxDate || undefined}
                onChange={(e) => {
                  onClearDrilldown?.();
                  setPeriod("custom");
                  setCustomTo(e.target.value);
                  setPage(1);
                }}
                className="rounded-lg border border-line bg-ink-800 px-3 py-2 text-sm text-slate-100"
              />
            </label>
          </>
        )}
        <Select
          label="Channel"
          value={effectiveChannel}
          onChange={(v) => {
            onClearDrilldown?.();
            setChannel(v);
            setPage(1);
          }}
          options={[{ value: "", label: "All channels" }, ...(meta?.channels ?? [])]}
        />
        <Select
          label="Category"
          value={effectiveCategory}
          onChange={(v) => {
            onClearDrilldown?.();
            setCategory(v);
            setPage(1);
          }}
          options={[{ value: "", label: "All categories" }, ...(meta?.categories ?? [])]}
        />
        <Select
          label="Status"
          value={effectiveStatus}
          onChange={(v) => {
            onClearDrilldown?.();
            setStatus(v);
            setPage(1);
          }}
          options={[{ value: "", label: "All statuses" }, ...(meta?.statuses ?? [])]}
        />
        <Select
          label="Hour"
          value={effectiveHour}
          onChange={(v) => {
            onClearDrilldown?.();
            setHour(v);
            setPage(1);
          }}
          options={hourOptions}
        />
        <Select
          label="Merchant"
          value={effectiveMerchant}
          onChange={(v) => {
            onClearDrilldown?.();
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
      </div>

      <Panel
        title="Cleaned payments"
        subtitle={
          pageData
            ? `${fmtNum(pageData.total)} transactions match (pseudonymous card tokens only)`
            : "Loading transactions…"
        }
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
        {txRes.error ? (
          <ErrorBanner title="Failed to load transactions" error={txRes.error} onRetry={retryAll} />
        ) : loading || !pageData ? (
          <Skeleton className="h-96" />
        ) : pageData.items.length === 0 ? (
          <p className="text-sm text-mist">No transactions match these filters.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-left text-sm">
              <thead className="text-xs text-mist">
                <tr className="border-b border-line">
                  <th className="py-2 pr-3 font-medium">Timestamp</th>
                  <th className="py-2 pr-3 font-medium">Merchant</th>
                  <th className="py-2 pr-3 font-medium">Card Token</th>
                  <th className="py-2 pr-3 font-medium">Category</th>
                  <th className="py-2 pr-3 font-medium">Channel</th>
                  <th className="py-2 pr-3 text-right font-medium">Amount (DZD)</th>
                  <th className="py-2 font-medium">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {pageData.items.map((tx) => (
                  <tr key={tx.tx_id} className="hover:bg-ink-800/50">
                    <td className="py-2 pr-3 whitespace-nowrap text-xs text-slate-300">
                      {fmtTimestamp(tx.ts)}
                    </td>
                    <td className="py-2 pr-3">
                      <button
                        type="button"
                        onClick={() => onOpenMerchant(tx.merchant_id)}
                        className="font-medium text-sky-300 hover:underline"
                      >
                        {tx.merchant_id}
                      </button>
                    </td>
                    <td className="py-2 pr-3 font-mono text-xs text-mist">{tx.card_ref || "—"}</td>
                    <td className="py-2 pr-3 text-slate-300">{tx.category || "—"}</td>
                    <td className="py-2 pr-3 text-slate-300">{channelLabels[tx.channel] || tx.channel}</td>
                    <td className="py-2 pr-3 text-right">
                      {tx.amount_valid && tx.amount != null ? (
                        fmtNum(tx.amount)
                      ) : (
                        <span className="text-xs text-amber-300">Invalid</span>
                      )}
                    </td>
                    <td className="py-2">
                      <Badge tone={STATUS_TONE[tx.status] ?? "slate"}>{tx.status}</Badge>
                    </td>
                  </tr>
                ))}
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
    </div>
  );
}
