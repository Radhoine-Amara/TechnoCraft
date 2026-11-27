import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowDownUp, ChevronLeft, ChevronRight, Search } from "lucide-react";
import { getMerchants, getOverviewBreakdown, isAbortError } from "../api/client";
import FilterBar from "../components/FilterBar";
import SideBySideComparison from "../components/SideBySideComparison";
import { Badge, ErrorBanner, Panel, Select, Skeleton } from "../components/ui";
import {
  benchmarkBadge,
  fmtDay,
  fmtDeltaPct,
  fmtDzd,
  fmtNum,
  fmtRate,
  healthTone,
  resolvePeriodBounds,
} from "../lib/format";

const PAGE_SIZE = 20;

const SORT_OPTIONS = [
  { value: "health", label: "Health score" },
  { value: "tx_count", label: "Transactions" },
  { value: "delta_tx", label: "Volume change (%)" },
  { value: "decline_rate", label: "Decline rate" },
  { value: "anomalies", label: "Flagged days" },
  { value: "merchant_id", label: "Merchant ID" },
];

export default function NetworkExplorer({
  filters,
  onFiltersChange,
  onResetFilters,
  filterState,
  onRetryMeta,
  onOpenMerchant,
  compare,
  onCompareChange,
  onClearCompare,
  asOf = "",
  asOfPending = false,
  refreshTick = 0,
}) {
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState("health");
  const [order, setOrder] = useState("asc");
  const [page, setPage] = useState(1);
  const [breakdownBy, setBreakdownBy] = useState("category");
  const [reloadTick, setReloadTick] = useState(0);

  const [merchantsRes, setMerchantsRes] = useState({ key: "", data: null, error: null });
  const [breakdownRes, setBreakdownRes] = useState({ key: "", data: null, error: null });

  const retryAll = useCallback(() => {
    onRetryMeta?.();
    setReloadTick((t) => t + 1);
  }, [onRetryMeta]);

  const windowBounds = useMemo(
    () => resolvePeriodBounds(filters, filterState.data, asOf),
    [filters, filterState.data, asOf]
  );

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

  const merchantsKey = JSON.stringify({ baseParams, search, sort, order, page, reloadTick, refreshTick, asOfPending });
  const breakdownKey = JSON.stringify({ baseParams, breakdownBy, reloadTick, refreshTick, asOfPending });

  useEffect(() => {
    if (asOfPending) return;
    const controller = new AbortController();
    getMerchants(
      {
        ...baseParams,
        search: search.trim() || undefined,
        sort,
        order,
        page,
        page_size: PAGE_SIZE,
      },
      controller.signal
    )
      .then((data) => setMerchantsRes({ key: merchantsKey, data, error: null }))
      .catch((err) => {
        if (!isAbortError(err)) setMerchantsRes({ key: merchantsKey, data: null, error: err });
      });
    return () => controller.abort();
  }, [asOfPending, baseParams, search, sort, order, page, merchantsKey]);

  useEffect(() => {
    if (asOfPending) return;
    const controller = new AbortController();
    getOverviewBreakdown({ ...baseParams, by: breakdownBy }, controller.signal)
      .then((data) => setBreakdownRes({ key: breakdownKey, data, error: null }))
      .catch((err) => {
        if (!isAbortError(err)) setBreakdownRes({ key: breakdownKey, data: null, error: err });
      });
    return () => controller.abort();
  }, [asOfPending, baseParams, breakdownBy, breakdownKey]);

  const merchantsLoading = asOfPending || merchantsRes.key !== merchantsKey;
  const breakdownLoading = asOfPending || breakdownRes.key !== breakdownKey;
  const pageData = merchantsRes.data;
  const pages = pageData ? Math.max(1, Math.ceil(pageData.total / PAGE_SIZE)) : 1;

  const handleFilterChange = (next) => {
    setPage(1);
    onFiltersChange(next);
  };

  const toggleSort = (col) => {
    if (sort === col) {
      setOrder((o) => (o === "asc" ? "desc" : "asc"));
    } else {
      setSort(col);
      setOrder(col === "health" || col === "merchant_id" ? "asc" : "desc");
    }
    setPage(1);
  };

  const selectedCompare = compare?.merchants || [];

  const toggleCompareMerchant = (merchantId) => {
    onCompareChange?.((prev) => {
      const current = prev?.merchants || [];
      const exists = current.includes(merchantId);
      let next;
      if (exists) {
        next = current.filter((id) => id !== merchantId);
      } else {
        if (current.length >= 3) return prev;
        next = [...current, merchantId];
      }
      return {
        ...prev,
        mode: "merchants",
        merchants: next,
      };
    });
  };

  return (
    <div className="space-y-5">
      <FilterBar
        filters={filters}
        onChange={handleFilterChange}
        onReset={() => {
          setPage(1);
          onResetFilters();
        }}
        filterOptions={filterState.data}
        asOf={asOf}
        loading={filterState.loading}
      />

      <SideBySideComparison
        compare={compare}
        onCompareChange={onCompareChange}
        onClearCompare={onClearCompare}
        filterState={filterState}
        windowBounds={windowBounds}
        asOf={asOf}
        asOfPending={asOfPending}
        refreshTick={refreshTick}
        onOpenMerchant={onOpenMerchant}
      />

      <Panel
        title="Merchant health directory"
        subtitle={
          !pageData
            ? "Loading merchants…"
            : `${fmtNum(pageData.total)} merchants match${
                filters.channel || filters.status
                  ? ". Counts show the selected payments only; health covers all activity."
                  : ""
              }`
        }
        action={
          <div className="flex flex-wrap items-end gap-2">
            <label className="relative flex items-center text-xs text-mist">
              <Search className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-mist" aria-hidden />
              <input
                value={search}
                maxLength={40}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                placeholder="Search ID or category"
                aria-label="Search merchants"
                className="w-48 rounded-lg border border-line bg-ink-800 py-1.5 pl-8 pr-3 text-sm text-slate-100 placeholder:text-slate-500"
              />
            </label>
            <Select
              label="Sort by"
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
        {merchantsRes.error ? (
          <ErrorBanner title="Failed to load merchant directory" error={merchantsRes.error} onRetry={retryAll} />
        ) : merchantsLoading || !pageData ? (
          <Skeleton className="h-80" />
        ) : pageData.items.length === 0 ? (
          <p className="text-sm text-mist">No merchants match these filters.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left text-sm">
              <thead className="text-xs text-mist">
                <tr className="border-b border-line">
                  <th className="py-2 pr-3 font-medium">Compare</th>
                  <th className="py-2 pr-3 font-medium">
                    <button type="button" onClick={() => toggleSort("merchant_id")} className="hover:text-slate-100">
                      Merchant
                    </button>
                  </th>
                  <th className="py-2 pr-3 font-medium">Category</th>
                  <th className="py-2 pr-3 font-medium">
                    <button type="button" onClick={() => toggleSort("health")} className="hover:text-slate-100">
                      Health
                    </button>
                  </th>
                  <th className="py-2 pr-3 text-right font-medium">
                    <button type="button" onClick={() => toggleSort("tx_count")} className="hover:text-slate-100">
                      Transactions
                    </button>
                  </th>
                  <th className="py-2 pr-3 text-right font-medium">
                    <button type="button" onClick={() => toggleSort("delta_tx")} className="hover:text-slate-100">
                      Δ Txns
                    </button>
                  </th>
                  <th className="py-2 pr-3 text-right font-medium">
                    <button type="button" onClick={() => toggleSort("decline_rate")} className="hover:text-slate-100">
                      Decline rate
                    </button>
                  </th>
                  <th className="py-2 pr-3 text-right font-medium">
                    <button type="button" onClick={() => toggleSort("anomalies")} className="hover:text-slate-100">
                      Flagged days
                    </button>
                  </th>
                  <th className="py-2 font-medium">Last flagged</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {pageData.items.map((m) => {
                  const h = healthTone(m.health_band);
                  const checked = selectedCompare.includes(m.merchant_id);
                  const limitReached = !checked && selectedCompare.length >= 3;
                  return (
                    <tr
                      key={m.merchant_id}
                      onClick={() => onOpenMerchant(m.merchant_id)}
                      className="cursor-pointer hover:bg-ink-800/60"
                    >
                      <td
                        className="py-2.5 pr-3"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <label
                          className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-mist"
                          title={
                            limitReached
                              ? "Maximum 3 merchants can be compared at once"
                              : `Compare ${m.merchant_id}`
                          }
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            disabled={limitReached}
                            onChange={() => toggleCompareMerchant(m.merchant_id)}
                            aria-label={`Select ${m.merchant_id} for comparison`}
                            className="h-3.5 w-3.5 accent-amber-400 disabled:opacity-40"
                          />
                        </label>
                      </td>
                      <td className="py-2.5 pr-3">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-medium text-slate-100">{m.merchant_id}</span>
                          {benchmarkBadge(m) && <Badge tone="blue">{benchmarkBadge(m)}</Badge>}
                        </div>
                      </td>
                      <td className="py-2.5 pr-3 text-slate-300">{m.category || "—"}</td>
                      <td className="py-2.5 pr-3">
                        <div className="flex items-center gap-2">
                          <span className={`w-8 font-semibold ${h.text}`}>{m.health_score.toFixed(0)}</span>
                          <Badge tone={h.tone}>{h.label}</Badge>
                        </div>
                      </td>
                      <td className="py-2.5 pr-3 text-right">{fmtNum(m.tx_count)}</td>
                      <td className="py-2.5 pr-3 text-right text-mist">{fmtDeltaPct(m.delta_tx_pct)}</td>
                      <td className="py-2.5 pr-3 text-right">{fmtRate(m.decline_rate)}</td>
                      <td className="py-2.5 pr-3 text-right">
                        {m.anomalies > 0 ? <Badge tone="amber">{m.anomalies}</Badge> : <span className="text-mist">0</span>}
                      </td>
                      <td className="py-2.5 text-mist">
                        {m.last_anomaly_day ? fmtDay(m.last_anomaly_day) : "—"}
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

      <Panel
        title="Full network breakdown"
        subtitle="Totals by channel, category, or merchant across the selected window."
        action={
          <div className="flex gap-1 rounded-lg bg-ink-800 p-1" role="group" aria-label="Breakdown dimension">
            {[
              { key: "channel", label: "Channel" },
              { key: "category", label: "Category" },
              { key: "merchant", label: "Merchant" },
            ].map((tab) => (
              <button
                key={tab.key}
                type="button"
                onClick={() => setBreakdownBy(tab.key)}
                aria-pressed={breakdownBy === tab.key}
                className={`rounded-md px-2.5 py-1 text-xs ${
                  breakdownBy === tab.key ? "bg-ink-700 text-slate-50" : "text-mist hover:text-slate-100"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        }
      >
        {breakdownRes.error ? (
          <ErrorBanner title="Failed to load breakdown" error={breakdownRes.error} onRetry={retryAll} />
        ) : breakdownLoading || !breakdownRes.data ? (
          <Skeleton className="h-48" />
        ) : breakdownRes.data.rows.length === 0 ? (
          <p className="text-sm text-mist">No breakdown rows match these filters.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-mist">
                <tr className="border-b border-line">
                  <th className="py-2 pr-3 font-medium">Segment</th>
                  <th className="py-2 pr-3 font-medium">Code</th>
                  <th className="py-2 pr-3 text-right font-medium">Transactions</th>
                  <th className="py-2 pr-3 text-right font-medium">Accepted volume</th>
                  <th className="py-2 pr-3 text-right font-medium">Decline rate</th>
                  <th className="py-2 text-right font-medium">Flagged merchant-days</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {breakdownRes.data.rows.map((row) => {
                  const clickable = breakdownBy === "merchant";
                  return (
                    <tr
                      key={row.key}
                      onClick={clickable ? () => onOpenMerchant(row.key) : undefined}
                      className={clickable ? "cursor-pointer hover:bg-ink-800/60" : "hover:bg-ink-800/40"}
                    >
                      <td className="py-2 pr-3 font-medium text-slate-100">{row.label}</td>
                      <td className="py-2 pr-3 text-xs text-mist">{row.key}</td>
                      <td className="py-2 pr-3 text-right">{fmtNum(row.tx_count)}</td>
                      <td className="py-2 pr-3 text-right">{fmtDzd(row.amount_sum)}</td>
                      <td className="py-2 pr-3 text-right">{fmtRate(row.reject_rate)}</td>
                      <td className="py-2 text-right">
                        {row.anomalies == null ? "—" : fmtNum(row.anomalies)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}
