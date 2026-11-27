import {
  ArrowLeftRight,
  Calendar,
  ExternalLink,
  GitCompare,
  Plus,
  TrendingUp,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  getAnomalies,
  getCalendarEvents,
  getIncidents,
  getMerchantProfile,
  getMerchantTimeseries,
  getReportSummary,
  isAbortError,
} from "../api/client";
import ExplainedByBadges from "./ExplainedByBadges";
import { Badge, ErrorBanner, Panel, Select, Skeleton } from "./ui";
import {
  addDays,
  CRITICALITY_TONES,
  daysBetween,
  fmtDay,
  fmtDeltaPct,
  fmtDeltaPp,
  fmtNum,
  fmtRate,
  healthTone,
} from "../lib/format";

const COMPARE_COLORS = ["#38bdf8", "#e3b45c", "#34d399"];
const SEVERITY_ORDER = { Critical: 4, High: 3, Medium: 2, Low: 1 };

function pickPrimaryChannel(channelMix = {}, channelLabels = {}) {
  const entries = Object.entries(channelMix || {});
  if (entries.length === 0) return "—";
  entries.sort((a, b) => b[1] - a[1]);
  const [code, share] = entries[0];
  return `${channelLabels[code] || code} (${fmtRate(share, 0)})`;
}

function collectAttributedItems(incidents = [], anomalies = []) {
  const out = [];
  const seen = new Set();
  for (const item of [...incidents, ...anomalies]) {
    const hasExp = Array.isArray(item?.explained_by) && item.explained_by.length > 0;
    const hasOrig =
      Boolean(item?.original_criticality) && item.original_criticality !== item?.criticality;
    if (!hasExp && !hasOrig) continue;
    const key = [
      (item.explained_by || []).map((e) => e.name).sort().join("|"),
      item.original_criticality || "",
      item.criticality || "",
    ].join("::");
    if (!seen.has(key)) {
      seen.add(key);
      out.push(item);
    }
  }
  return out;
}

function highestCriticality(incidents = [], anomalies = []) {
  let best = null;
  let bestRank = 0;
  for (const item of [...incidents, ...anomalies]) {
    const rank = SEVERITY_ORDER[item?.criticality] || 0;
    if (rank > bestRank) {
      bestRank = rank;
      best = item.criticality;
    }
  }
  return best;
}

function formatSignedCount(n) {
  if (n == null || Number.isNaN(n)) return "—";
  if (n > 0) return `+${fmtNum(n)}`;
  if (n < 0) return `−${fmtNum(Math.abs(n))}`;
  return "0";
}

function countSevere(items = []) {
  return items.filter((it) => it?.criticality === "Critical" || it?.criticality === "High").length;
}

function filterCalendarForScope(events = [], scope, value, merchantCategory) {
  if (scope === "network") return events;
  if (scope === "category") {
    return events.filter(
      (ev) => ev.scope === "network" || (ev.scope === "category" && ev.scope_value === value)
    );
  }
  if (scope === "merchant") {
    return events.filter(
      (ev) =>
        ev.scope === "network" ||
        (ev.scope === "merchant" && ev.scope_value === value) ||
        (ev.scope === "category" && merchantCategory && ev.scope_value === merchantCategory)
    );
  }
  return events;
}

function MerchantCompareView({
  selectedIds,
  onChangeMerchants,
  allMerchants,
  channelLabels,
  windowBounds,
  asOf,
  asOfPending,
  refreshTick,
  onOpenMerchant,
}) {
  const [swapSlot, setSwapSlot] = useState("");
  const [reloadTick, setReloadTick] = useState(0);
  const [res, setRes] = useState({ key: "", cards: [], error: null });

  const reqKey = JSON.stringify({
    selectedIds,
    windowBounds,
    asOf,
    refreshTick,
    reloadTick,
    asOfPending,
  });

  useEffect(() => {
    if (asOfPending || selectedIds.length < 2) return;
    const controller = new AbortController();

    Promise.all(
      selectedIds.map(async (id) => {
        const scopedParams = {
          ...windowBounds,
          as_of: asOf || undefined,
        };
        const [profile, series, incRes, anomRes] = await Promise.all([
          getMerchantProfile(id, scopedParams, controller.signal),
          getMerchantTimeseries(
            id,
            { ...scopedParams, metric: "tx_count", granularity: "day" },
            controller.signal
          ),
          getIncidents(
            {
              merchant_id: [id],
              ...windowBounds,
              as_of: asOf || undefined,
              status: "Active",
              page_size: 20,
            },
            controller.signal
          ),
          getAnomalies(
            {
              merchant_id: [id],
              ...windowBounds,
              as_of: asOf || undefined,
              page_size: 20,
            },
            controller.signal
          ),
        ]);
        return {
          merchant_id: id,
          profile,
          series,
          incidents: incRes?.items || [],
          incidentsTotal: incRes?.total ?? (incRes?.items?.length || 0),
          anomalies: anomRes?.items || [],
        };
      })
    )
      .then((cards) => {
        if (!controller.signal.aborted) {
          setRes({ key: reqKey, cards, error: null });
        }
      })
      .catch((err) => {
        if (!isAbortError(err)) {
          setRes({ key: reqKey, cards: [], error: err });
        }
      });

    return () => controller.abort();
  }, [asOfPending, selectedIds, windowBounds, asOf, reqKey]);

  const availableToAdd = useMemo(
    () => allMerchants.filter((m) => !selectedIds.includes(m.merchant_id)),
    [allMerchants, selectedIds]
  );

  const chartRows = useMemo(() => {
    if (res.cards.length < 2) return [];
    const byDay = new Map();
    for (const card of res.cards) {
      for (const pt of card.series?.points || []) {
        const day = pt.t.slice(0, 10);
        const existing = byDay.get(day) || { day };
        existing[card.merchant_id] = pt.value;
        byDay.set(day, existing);
      }
    }
    return Array.from(byDay.values()).sort((a, b) => a.day.localeCompare(b.day));
  }, [res.cards]);

  const loading = asOfPending || (selectedIds.length >= 2 && res.key !== reqKey && !res.error);

  const addMerchant = (id) => {
    if (!id || selectedIds.includes(id) || selectedIds.length >= 3) return;
    onChangeMerchants([...selectedIds, id]);
    setSwapSlot("");
  };

  const swapMerchant = (index, nextId) => {
    if (!nextId || selectedIds.includes(nextId)) return;
    const copy = [...selectedIds];
    copy[index] = nextId;
    onChangeMerchants(copy);
  };

  const removeMerchant = (id) => {
    onChangeMerchants(selectedIds.filter((m) => m !== id));
  };

  return (
    <div className="space-y-4">
      {/* Selection bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-ink-950/60 p-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-medium text-mist">Selected ({selectedIds.length}/3):</span>
          {selectedIds.length === 0 ? (
            <span className="text-xs text-slate-400">None yet</span>
          ) : (
            selectedIds.map((id, idx) => (
              <span
                key={id}
                className="inline-flex items-center gap-1.5 rounded-full border border-line bg-ink-800 py-1 pl-2.5 pr-1.5 text-xs font-medium text-slate-100"
              >
                <span
                  aria-hidden
                  className="h-2 w-2 rounded-full"
                  style={{ backgroundColor: COMPARE_COLORS[idx % COMPARE_COLORS.length] }}
                />
                <span className="font-mono">{id}</span>
                <button
                  type="button"
                  onClick={() => removeMerchant(id)}
                  aria-label={`Remove ${id} from comparison`}
                  className="rounded-full p-0.5 text-slate-400 hover:bg-ink-700 hover:text-slate-100"
                >
                  <X className="h-3 w-3" aria-hidden />
                </button>
              </span>
            ))
          )}
        </div>

        {selectedIds.length < 3 && availableToAdd.length > 0 && (
          <div className="flex items-center gap-2">
            <select
              aria-label="Add merchant to comparison"
              value={swapSlot}
              onChange={(e) => addMerchant(e.target.value)}
              className="rounded-lg border border-line bg-ink-800 px-2.5 py-1.5 text-xs text-slate-100"
            >
              <option value="">+ Add merchant…</option>
              {availableToAdd.map((m) => (
                <option key={m.merchant_id} value={m.merchant_id}>
                  {m.merchant_id}
                  {m.category ? ` · ${m.category}` : ""}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {selectedIds.length < 2 ? (
        <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-line bg-ink-950/40 px-4 py-8 text-center">
          <Plus className="h-6 w-6 text-slate-500" aria-hidden />
          <p className="mt-2 text-sm font-medium text-slate-200">
            Select 2 to 3 merchants to compare side by side
          </p>
          <p className="mt-1 max-w-md text-xs text-mist">
            Tick the Compare checkbox on rows in the Merchant health directory below, or add
            merchants using the selector above.
          </p>
        </div>
      ) : res.error ? (
        <ErrorBanner
          title="Failed to load merchant comparison"
          error={res.error}
          onRetry={() => setReloadTick((t) => t + 1)}
        />
      ) : loading ? (
        <div className="space-y-4">
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {selectedIds.map((id) => (
              <Skeleton key={id} className="h-64" />
            ))}
          </div>
          <Skeleton className="h-56" />
        </div>
      ) : (
        <>
          <div
            className={`grid gap-4 ${
              res.cards.length === 2 ? "md:grid-cols-2" : "md:grid-cols-2 lg:grid-cols-3"
            }`}
          >
            {res.cards.map((card, idx) => {
              const p = card.profile;
              const h = p?.health ? healthTone(p.health.health_band) : null;
              const points = card.series?.points || [];
              const baselinePts = points.filter((pt) => pt.baseline != null);
              const expectedBaseline =
                p?.kpis?.reference?.tx_count != null
                  ? p.kpis.reference.tx_count
                  : baselinePts.length > 0
                    ? baselinePts.reduce((sum, pt) => sum + pt.baseline, 0)
                    : null;
              const deltaPct = p?.kpis?.deltas?.tx_count;
              const declineRate = p?.kpis?.reject_rate;
              const highDeviation = deltaPct != null && Math.abs(deltaPct) >= 20;
              const highDecline = declineRate != null && declineRate >= 0.15;
              const topCrit = highestCriticality(card.incidents, card.anomalies);
              const attributed = collectAttributedItems(card.incidents, card.anomalies);

              return (
                <div
                  key={card.merchant_id}
                  className="flex flex-col justify-between space-y-3 rounded-xl border border-line bg-ink-950/60 p-4"
                >
                  <div className="space-y-2.5">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span
                            aria-hidden
                            className="h-2.5 w-2.5 shrink-0 rounded-full"
                            style={{ backgroundColor: COMPARE_COLORS[idx % COMPARE_COLORS.length] }}
                          />
                          <button
                            type="button"
                            onClick={() => onOpenMerchant?.(card.merchant_id)}
                            className="inline-flex items-center gap-1 truncate font-mono text-sm font-semibold text-sky-300 hover:underline"
                          >
                            {card.merchant_id}
                            <ExternalLink className="h-3 w-3 shrink-0" aria-hidden />
                          </button>
                        </div>
                        <p className="mt-0.5 text-xs text-mist">
                          {p?.category || "Uncategorized"} ·{" "}
                          {pickPrimaryChannel(p?.channel_mix, channelLabels)}
                        </p>
                      </div>

                      <select
                        aria-label={`Swap merchant ${card.merchant_id}`}
                        value={card.merchant_id}
                        onChange={(e) => swapMerchant(idx, e.target.value)}
                        className="max-w-32 rounded-md border border-line bg-ink-800 px-2 py-1 text-[11px] text-slate-200"
                      >
                        <option value={card.merchant_id}>{card.merchant_id}</option>
                        {availableToAdd.map((m) => (
                          <option key={m.merchant_id} value={m.merchant_id}>
                            {m.merchant_id}
                          </option>
                        ))}
                      </select>
                    </div>

                    {/* Volume & Baseline */}
                    <dl className="grid grid-cols-2 gap-2 rounded-lg border border-line/70 bg-ink-900/70 p-2.5 text-xs">
                      <div>
                        <dt className="text-mist">Observed txns</dt>
                        <dd className="mt-0.5 font-mono text-sm font-semibold text-slate-100">
                          {fmtNum(p?.kpis?.tx_count ?? 0)}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-mist">Expected baseline</dt>
                        <dd className="mt-0.5 font-mono text-sm font-semibold text-slate-200">
                          {expectedBaseline == null ? "—" : fmtNum(expectedBaseline)}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-mist">Deviation (%)</dt>
                        <dd
                          className={`mt-0.5 font-mono font-semibold ${
                            highDeviation ? "text-amber-300" : "text-slate-100"
                          }`}
                        >
                          {fmtDeltaPct(deltaPct)}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-mist">Decline rate</dt>
                        <dd
                          className={`mt-0.5 font-mono font-semibold ${
                            highDecline ? "text-rose-300" : "text-slate-100"
                          }`}
                        >
                          {fmtRate(declineRate)}
                        </dd>
                      </div>
                    </dl>

                    {/* Status & Attribution */}
                    <div className="space-y-1.5 text-xs">
                      <div className="flex flex-wrap items-center gap-1.5">
                        {h && (
                          <Badge tone={h.tone}>
                            {h.label} ({p.health.health_score.toFixed(0)})
                          </Badge>
                        )}
                        {topCrit && (
                          <Badge tone={CRITICALITY_TONES[topCrit] || "slate"}>{topCrit}</Badge>
                        )}
                        <Badge tone={card.incidentsTotal > 0 ? "red" : "slate"}>
                          {card.incidentsTotal} active{" "}
                          {card.incidentsTotal === 1 ? "incident" : "incidents"}
                        </Badge>
                      </div>

                      {attributed.length > 0 && (
                        <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                          {attributed.map((it, aIdx) => (
                            <ExplainedByBadges key={aIdx} item={it} />
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Overlaid daily activity trend */}
          <div className="rounded-xl border border-line bg-ink-950/60 p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <TrendingUp className="h-4 w-4 text-brass" aria-hidden />
                <h3 className="text-sm font-semibold text-slate-100">
                  Daily transaction trend overlay
                </h3>
              </div>
              <span className="text-xs text-mist">Observed daily tx_count across selected merchants</span>
            </div>
            {chartRows.length === 0 ? (
              <p className="py-6 text-center text-xs text-mist">
                No daily timeseries points in this window.
              </p>
            ) : (
              <div className="h-64 w-full min-w-0">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chartRows} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
                    <CartesianGrid stroke="#1e2b47" strokeDasharray="3 3" />
                    <XAxis
                      dataKey="day"
                      tickFormatter={(v) => fmtDay(v)}
                      tick={{ fill: "#9fb0cf", fontSize: 11 }}
                      stroke="#2a3856"
                    />
                    <YAxis
                      tickFormatter={(v) => fmtNum(v)}
                      tick={{ fill: "#9fb0cf", fontSize: 11 }}
                      stroke="#2a3856"
                      width={52}
                    />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#090e1a",
                        borderColor: "#2a3856",
                        borderRadius: "8px",
                        fontSize: "12px",
                      }}
                      labelFormatter={(v) => fmtDay(v)}
                    />
                    <Legend wrapperStyle={{ fontSize: "12px" }} />
                    {res.cards.map((card, idx) => (
                      <Line
                        key={card.merchant_id}
                        type="monotone"
                        dataKey={card.merchant_id}
                        name={card.merchant_id}
                        stroke={COMPARE_COLORS[idx % COMPARE_COLORS.length]}
                        strokeWidth={2}
                        dot={false}
                        connectNulls
                      />
                    ))}
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}

function PeriodCompareView({ compare, onCompareChange, filterState, asOf }) {
  const meta = filterState?.data;
  const categories = useMemo(
    () =>
      meta?.categories || [
        "telecom",
        "electronics",
        "food",
        "groceries",
        "health",
        "retail",
        "travel",
      ],
    [meta]
  );
  const merchants = useMemo(() => meta?.merchants || [], [meta]);

  const maxDate = asOf && meta?.date_max && asOf < meta.date_max ? asOf : meta?.date_max || "";
  const minDate = meta?.date_min || "";

  const defaultPeriods = useMemo(() => {
    if (!maxDate) return { fromA: "", toA: "", fromB: "", toB: "" };
    const bTo = maxDate;
    const rawBFrom = addDays(bTo, -6);
    const bFrom = minDate && rawBFrom < minDate ? minDate : rawBFrom;
    const rawATo = addDays(bFrom, -1);
    const aTo = minDate && rawATo < minDate ? minDate : rawATo;
    const rawAFrom = addDays(aTo, -6);
    const aFrom = minDate && rawAFrom < minDate ? minDate : rawAFrom;
    return { fromA: aFrom, toA: aTo, fromB: bFrom, toB: bTo };
  }, [maxDate, minDate]);

  const scope = compare.scope || "network";
  const effectiveValue = useMemo(() => {
    if (scope === "network") return "";
    if (scope === "category") {
      return categories.includes(compare.value) ? compare.value : categories[0] || "";
    }
    if (scope === "merchant") {
      return merchants.some((m) => m.merchant_id === compare.value)
        ? compare.value
        : merchants[0]?.merchant_id || "";
    }
    return "";
  }, [scope, compare.value, categories, merchants]);

  const fromA = compare.fromA || defaultPeriods.fromA;
  const toA = compare.toA || defaultPeriods.toA;
  const fromB = compare.fromB || defaultPeriods.fromB;
  const toB = compare.toB || defaultPeriods.toB;

  const merchantCategory = useMemo(() => {
    if (scope !== "merchant" || !effectiveValue) return null;
    return merchants.find((m) => m.merchant_id === effectiveValue)?.category || null;
  }, [scope, effectiveValue, merchants]);

  const dateError = useMemo(() => {
    if (!fromA || !toA || !fromB || !toB) return "";
    if (fromA > toA) return "Period A start date cannot be after its end date.";
    if (fromB > toB) return "Period B start date cannot be after its end date.";
    if (daysBetween(fromA, toA) > 366 || daysBetween(fromB, toB) > 366) {
      return "Each comparison period can span at most 366 days.";
    }
    return "";
  }, [fromA, toA, fromB, toB]);

  const [reloadTick, setReloadTick] = useState(0);
  const [res, setRes] = useState({
    key: "",
    repA: null,
    repB: null,
    calA: [],
    calB: [],
    error: null,
  });

  const canFetch =
    Boolean(fromA && toA && fromB && toB) &&
    !dateError &&
    (scope === "network" || Boolean(effectiveValue));

  const reqKey = JSON.stringify({
    scope,
    effectiveValue,
    fromA,
    toA,
    fromB,
    toB,
    reloadTick,
  });

  useEffect(() => {
    if (!canFetch) return;
    const controller = new AbortController();
    const common = {
      scope,
      value: scope === "network" ? undefined : effectiveValue,
      detail: "detailed",
    };

    Promise.all([
      getReportSummary({ ...common, from: fromA, to: toA }, controller.signal),
      getReportSummary({ ...common, from: fromB, to: toB }, controller.signal),
      getCalendarEvents({ from: fromA, to: toA }, controller.signal),
      getCalendarEvents({ from: fromB, to: toB }, controller.signal),
    ])
      .then(([repA, repB, calARes, calBRes]) => {
        if (!controller.signal.aborted) {
          setRes({
            key: reqKey,
            repA,
            repB,
            calA: filterCalendarForScope(calARes?.items || [], scope, effectiveValue, merchantCategory),
            calB: filterCalendarForScope(calBRes?.items || [], scope, effectiveValue, merchantCategory),
            error: null,
          });
        }
      })
      .catch((err) => {
        if (!isAbortError(err)) {
          setRes({ key: reqKey, repA: null, repB: null, calA: [], calB: [], error: err });
        }
      });

    return () => controller.abort();
  }, [canFetch, scope, effectiveValue, fromA, toA, fromB, toB, merchantCategory, reqKey]);

  const updatePeriodField = (patch) => {
    onCompareChange((prev) => ({
      ...prev,
      mode: "periods",
      fromA,
      toA,
      fromB,
      toB,
      ...patch,
    }));
  };

  const applyTrailingPreset = (days) => {
    if (!maxDate) return;
    const bTo = maxDate;
    const rawBFrom = addDays(bTo, -(days - 1));
    const bFrom = minDate && rawBFrom < minDate ? minDate : rawBFrom;
    const rawATo = addDays(bFrom, -1);
    const aTo = minDate && rawATo < minDate ? minDate : rawATo;
    const rawAFrom = addDays(aTo, -(days - 1));
    const aFrom = minDate && rawAFrom < minDate ? minDate : rawAFrom;
    updatePeriodField({ fromA: aFrom, toA: aTo, fromB: bFrom, toB: bTo });
  };

  const applyTestPreset = () => {
    if (!meta?.test_start || !maxDate) return;
    const bFrom = meta.test_start <= maxDate ? meta.test_start : minDate;
    const bTo = maxDate;
    const span = Math.max(1, Math.min(30, daysBetween(bFrom, bTo)));
    const rawATo = addDays(bFrom, -1);
    const aTo = minDate && rawATo < minDate ? minDate : rawATo;
    const rawAFrom = addDays(aTo, -(span - 1));
    const aFrom = minDate && rawAFrom < minDate ? minDate : rawAFrom;
    updatePeriodField({ fromA: aFrom, toA: aTo, fromB: bFrom, toB: bTo });
  };

  const loading = canFetch && res.key !== reqKey && !res.error;
  const repA = res.repA;
  const repB = res.repB;

  const kpiA = repA?.kpis || {};
  const kpiB = repB?.kpis || {};

  const txA = kpiA.tx_count;
  const txB = kpiB.tx_count;
  const txDeltaPct = txA > 0 && txB != null ? ((txB - txA) / txA) * 100 : null;

  const baseA = kpiA.reference?.tx_count ?? null;
  const baseB = kpiB.reference?.tx_count ?? null;
  const baseDeltaPct = baseA > 0 && baseB != null ? ((baseB - baseA) / baseA) * 100 : null;

  const devA = kpiA.deltas?.tx_count ?? null;
  const devB = kpiB.deltas?.tx_count ?? null;
  const devDeltaPp = devA != null && devB != null ? devB - devA : null;

  const declA = kpiA.reject_rate;
  const declB = kpiB.reject_rate;
  const declDeltaPp = declA != null && declB != null ? (declB - declA) * 100 : null;

  const incA = repA?.incidents || [];
  const incB = repB?.incidents || [];
  const anomA = repA?.anomalies || [];
  const anomB = repB?.anomalies || [];

  const sevA = countSevere(incA) + countSevere(anomA);
  const sevB = countSevere(incB) + countSevere(anomB);

  const attrA = collectAttributedItems(incA, anomA);
  const attrB = collectAttributedItems(incB, anomB);

  return (
    <div className="space-y-4">
      <div className="space-y-3 rounded-lg border border-line bg-ink-950/60 p-3">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="font-medium text-mist">Presets:</span>
          <button
            type="button"
            disabled={!maxDate}
            onClick={() => applyTrailingPreset(7)}
            className="rounded-lg border border-line bg-ink-800 px-2.5 py-1 text-slate-200 hover:bg-ink-700 disabled:opacity-40"
          >
            Last 7 days vs. Prior 7 days
          </button>
          <button
            type="button"
            disabled={!maxDate}
            onClick={() => applyTrailingPreset(14)}
            className="rounded-lg border border-line bg-ink-800 px-2.5 py-1 text-slate-200 hover:bg-ink-700 disabled:opacity-40"
          >
            Last 14 days vs. Prior 14 days
          </button>
          {meta?.test_start && (
            <button
              type="button"
              disabled={!maxDate}
              onClick={applyTestPreset}
              className="rounded-lg border border-line bg-ink-800 px-2.5 py-1 text-slate-200 hover:bg-ink-700 disabled:opacity-40"
            >
              Test period vs. Pre-test window
            </button>
          )}
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
          <Select
            label="Target scope"
            value={scope}
            onChange={(nextScope) => {
              let nextValue = "";
              if (nextScope === "category") nextValue = categories[0] || "";
              if (nextScope === "merchant") nextValue = merchants[0]?.merchant_id || "";
              updatePeriodField({ scope: nextScope, value: nextValue });
            }}
            options={[
              { value: "network", label: "Network" },
              { value: "category", label: "Category" },
              { value: "merchant", label: "Merchant" },
            ]}
          />

          {scope !== "network" && (
            <Select
              label={scope === "category" ? "Category" : "Merchant"}
              value={effectiveValue}
              onChange={(val) => updatePeriodField({ value: val })}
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

          <label className="flex flex-col gap-1 text-xs text-mist">
            Period A from
            <input
              type="date"
              value={fromA}
              min={minDate || undefined}
              max={maxDate || undefined}
              onChange={(e) => updatePeriodField({ fromA: e.target.value })}
              className="rounded-lg border border-line bg-ink-800 px-2.5 py-2 text-xs text-slate-100"
            />
          </label>
          <label className="flex flex-col gap-1 text-xs text-mist">
            Period A to
            <input
              type="date"
              value={toA}
              min={fromA || minDate || undefined}
              max={maxDate || undefined}
              onChange={(e) => updatePeriodField({ toA: e.target.value })}
              className="rounded-lg border border-line bg-ink-800 px-2.5 py-2 text-xs text-slate-100"
            />
          </label>
          <label className="flex flex-col gap-1 text-xs text-mist">
            Period B from
            <input
              type="date"
              value={fromB}
              min={minDate || undefined}
              max={maxDate || undefined}
              onChange={(e) => updatePeriodField({ fromB: e.target.value })}
              className="rounded-lg border border-line bg-ink-800 px-2.5 py-2 text-xs text-slate-100"
            />
          </label>
          <label className="flex flex-col gap-1 text-xs text-mist">
            Period B to
            <input
              type="date"
              value={toB}
              min={fromB || minDate || undefined}
              max={maxDate || undefined}
              onChange={(e) => updatePeriodField({ toB: e.target.value })}
              className="rounded-lg border border-line bg-ink-800 px-2.5 py-2 text-xs text-slate-100"
            />
          </label>
        </div>
      </div>

      {dateError ? (
        <ErrorBanner title="Invalid comparison dates" error={dateError} />
      ) : res.error ? (
        <ErrorBanner
          title="Failed to load period comparison"
          error={res.error}
          onRetry={() => setReloadTick((t) => t + 1)}
        />
      ) : !canFetch ? (
        <Skeleton className="h-56" />
      ) : loading || !repA || !repB ? (
        <Skeleton className="h-64" />
      ) : (
        <div className="space-y-4">
          {/* KPI Comparison Grid */}
          <div className="overflow-x-auto rounded-xl border border-line bg-ink-950/60">
            <table className="w-full min-w-[540px] text-left text-xs">
              <thead className="border-b border-line bg-ink-900/70 text-mist">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Metric</th>
                  <th className="px-4 py-2.5 text-right font-medium">
                    Period A ({fmtDay(fromA)} – {fmtDay(toA)})
                  </th>
                  <th className="px-4 py-2.5 text-right font-medium">
                    Period B ({fmtDay(fromB)} – {fmtDay(toB)})
                  </th>
                  <th className="px-4 py-2.5 text-right font-medium">Delta (B vs. A)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line/60">
                <tr>
                  <td className="px-4 py-2.5 font-medium text-slate-200">Observed transactions</td>
                  <td className="px-4 py-2.5 text-right font-mono text-slate-100">
                    {fmtNum(txA)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono text-slate-100">
                    {fmtNum(txB)}
                  </td>
                  <td className="px-4 py-2.5 text-right">
                    <Badge
                      tone={txDeltaPct == null ? "slate" : txDeltaPct >= 0 ? "green" : "amber"}
                    >
                      {fmtDeltaPct(txDeltaPct)}
                    </Badge>
                  </td>
                </tr>
                <tr>
                  <td className="px-4 py-2.5 font-medium text-slate-200">Expected baseline</td>
                  <td className="px-4 py-2.5 text-right font-mono text-slate-300">
                    {baseA == null ? "—" : fmtNum(baseA)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono text-slate-300">
                    {baseB == null ? "—" : fmtNum(baseB)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono text-mist">
                    {fmtDeltaPct(baseDeltaPct)}
                  </td>
                </tr>
                <tr>
                  <td className="px-4 py-2.5 font-medium text-slate-200">Baseline deviation (%)</td>
                  <td className="px-4 py-2.5 text-right font-mono text-slate-200">
                    {fmtDeltaPct(devA)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono text-slate-200">
                    {fmtDeltaPct(devB)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono text-mist">
                    {fmtDeltaPp(devDeltaPp)}
                  </td>
                </tr>
                <tr>
                  <td className="px-4 py-2.5 font-medium text-slate-200">Decline rate</td>
                  <td className="px-4 py-2.5 text-right font-mono text-slate-100">
                    {fmtRate(declA)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono text-slate-100">
                    {fmtRate(declB)}
                  </td>
                  <td className="px-4 py-2.5 text-right">
                    <Badge
                      tone={
                        declDeltaPp == null
                          ? "slate"
                          : declDeltaPp > 0.2
                            ? "red"
                            : declDeltaPp < -0.2
                              ? "green"
                              : "slate"
                      }
                    >
                      {fmtDeltaPp(declDeltaPp)}
                    </Badge>
                  </td>
                </tr>
                <tr>
                  <td className="px-4 py-2.5 font-medium text-slate-200">Total incidents</td>
                  <td className="px-4 py-2.5 text-right font-mono text-slate-100">
                    {fmtNum(incA.length)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono text-slate-100">
                    {fmtNum(incB.length)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono text-mist">
                    {formatSignedCount(incB.length - incA.length)}
                  </td>
                </tr>
                <tr>
                  <td className="px-4 py-2.5 font-medium text-slate-200">High / Critical items</td>
                  <td className="px-4 py-2.5 text-right font-mono text-slate-100">
                    {fmtNum(sevA)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono text-slate-100">
                    {fmtNum(sevB)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono text-mist">
                    {formatSignedCount(sevB - sevA)}
                  </td>
                </tr>
                <tr>
                  <td className="px-4 py-2.5 font-medium text-slate-200">Flagged merchant-days</td>
                  <td className="px-4 py-2.5 text-right font-mono text-slate-100">
                    {fmtNum(anomA.length)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono text-slate-100">
                    {fmtNum(anomB.length)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono text-mist">
                    {formatSignedCount(anomB.length - anomA.length)}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          {/* Incidents, Attributions & Calendar Context Side-by-Side */}
          <div className="grid gap-4 md:grid-cols-2">
            {[
              { label: "Period A", from: fromA, to: toA, attr: attrA, cal: res.calA },
              { label: "Period B", from: fromB, to: toB, attr: attrB, cal: res.calB },
            ].map((side) => (
              <div
                key={side.label}
                className="space-y-3 rounded-xl border border-line bg-ink-950/60 p-4 text-xs"
              >
                <div className="flex items-center justify-between gap-2 border-b border-line/70 pb-2">
                  <span className="font-semibold text-slate-100">{side.label} context</span>
                  <span className="text-mist">
                    {fmtDay(side.from)} – {fmtDay(side.to)}
                  </span>
                </div>

                <div>
                  <p className="mb-1.5 font-medium text-mist">Event attributions</p>
                  {side.attr.length === 0 ? (
                    <p className="text-slate-400">No event-attributed incidents or anomalies.</p>
                  ) : (
                    <div className="flex flex-wrap gap-1.5">
                      {side.attr.map((item, idx) => (
                        <ExplainedByBadges key={idx} item={item} />
                      ))}
                    </div>
                  )}
                </div>

                <div>
                  <p className="mb-1.5 flex items-center gap-1.5 font-medium text-mist">
                    <Calendar className="h-3.5 w-3.5 text-brass" aria-hidden />
                    Overlapping holidays & calendar events ({side.cal.length})
                  </p>
                  {side.cal.length === 0 ? (
                    <p className="text-slate-400">No overlapping calendar events.</p>
                  ) : (
                    <ul className="space-y-1.5">
                      {side.cal.map((ev) => (
                        <li
                          key={ev.event_id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line/60 bg-ink-900/70 px-2.5 py-1.5"
                        >
                          <span className="font-medium text-slate-100">{ev.name}</span>
                          <span className="text-[11px] text-mist">
                            {ev.start_day === ev.end_day
                              ? fmtDay(ev.start_day)
                              : `${fmtDay(ev.start_day)} – ${fmtDay(ev.end_day)}`}{" "}
                            · {ev.expected_effect}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

export default function SideBySideComparison({
  compare,
  onCompareChange,
  onClearCompare,
  filterState,
  windowBounds,
  asOf = "",
  asOfPending = false,
  refreshTick = 0,
  onOpenMerchant,
}) {
  const meta = filterState?.data;
  const allMerchants = meta?.merchants || [];
  const channelLabels = useMemo(
    () => Object.fromEntries((meta?.channels || []).map((c) => [c.value, c.label])),
    [meta]
  );

  const mode = compare?.mode || "";
  const selectedMerchants = compare?.merchants || [];
  const hasActiveState = Boolean(mode) || selectedMerchants.length > 0;

  const setMode = (nextMode) => {
    onCompareChange((prev) => ({
      ...prev,
      mode: nextMode,
    }));
  };

  return (
    <Panel
      title="Side-by-side comparison"
      subtitle="Compare 2–3 merchants side by side or compare KPIs, incidents, and calendar events across two date periods."
      action={
        <div className="flex flex-wrap items-center gap-2">
          <div
            className="inline-flex rounded-lg border border-line bg-ink-950 p-0.5 text-xs"
            role="group"
            aria-label="Comparison mode"
          >
            <button
              type="button"
              onClick={() => setMode("merchants")}
              aria-pressed={mode === "merchants"}
              className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 transition ${
                mode === "merchants"
                  ? "bg-ink-700 font-semibold text-slate-50"
                  : "text-mist hover:text-slate-100"
              }`}
            >
              <GitCompare className="h-3.5 w-3.5" aria-hidden />
              Compare Merchants
            </button>
            <button
              type="button"
              onClick={() => setMode("periods")}
              aria-pressed={mode === "periods"}
              className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 transition ${
                mode === "periods"
                  ? "bg-ink-700 font-semibold text-slate-50"
                  : "text-mist hover:text-slate-100"
              }`}
            >
              <ArrowLeftRight className="h-3.5 w-3.5" aria-hidden />
              Compare Date Periods
            </button>
          </div>
          {hasActiveState && (
            <button
              type="button"
              onClick={onClearCompare}
              className="inline-flex items-center gap-1 rounded-lg border border-line bg-ink-800 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:bg-ink-700"
            >
              <X className="h-3.5 w-3.5" aria-hidden />
              Clear comparison
            </button>
          )}
        </div>
      }
    >
      {!mode ? (
        <p className="py-2 text-xs text-mist">
          Choose <strong className="text-slate-200">Compare Merchants</strong> (or use the{" "}
          <strong className="text-slate-200">Compare</strong> column in the directory below) or
          switch to <strong className="text-slate-200">Compare Date Periods</strong> to inspect two
          windows side by side.
        </p>
      ) : mode === "merchants" ? (
        <MerchantCompareView
          selectedIds={selectedMerchants}
          onChangeMerchants={(nextList) =>
            onCompareChange((prev) => ({ ...prev, mode: "merchants", merchants: nextList }))
          }
          allMerchants={allMerchants}
          channelLabels={channelLabels}
          windowBounds={windowBounds}
          asOf={asOf}
          asOfPending={asOfPending}
          refreshTick={refreshTick}
          onOpenMerchant={onOpenMerchant}
        />
      ) : (
        <PeriodCompareView
          compare={compare}
          onCompareChange={onCompareChange}
          filterState={filterState}
          asOf={asOf}
        />
      )}
    </Panel>
  );
}
