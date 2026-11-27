export const CRITICALITY_LEVELS = ["Critical", "High", "Medium", "Low"];

export const CRITICALITY_TONES = {
  Critical: "red",
  High: "red",
  Medium: "amber",
  Low: "slate",
};

export const BAND_META = {
  critical: { tone: "red", label: "Critical", bar: "bg-rose-500", text: "text-rose-300" },
  watch: { tone: "amber", label: "Watch", bar: "bg-amber-400", text: "text-amber-200" },
  healthy: { tone: "green", label: "Healthy", bar: "bg-emerald-500", text: "text-emerald-300" },
};

export function healthTone(bandOrScore) {
  if (typeof bandOrScore === "string" && BAND_META[bandOrScore]) {
    return BAND_META[bandOrScore];
  }
  const s = Number(bandOrScore ?? 0);
  if (s < 50) return BAND_META.critical;
  if (s < 80) return BAND_META.watch;
  return BAND_META.healthy;
}

export function isValidIsoDate(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const [y, m, d] = value.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  return dt.getUTCFullYear() === y && dt.getUTCMonth() === m - 1 && dt.getUTCDate() === d;
}

export function isAsOfInRange(value, meta) {
  if (!isValidIsoDate(value)) return false;
  if (!meta?.date_min || !meta?.date_max) return false;
  return value >= meta.date_min && value <= meta.date_max;
}

export function addDays(iso, n) {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

export function daysBetween(fromIso, toIso) {
  if (!fromIso || !toIso) return 0;
  const a = new Date(`${fromIso}T00:00:00Z`).getTime();
  const b = new Date(`${toIso}T00:00:00Z`).getTime();
  return Math.floor((b - a) / 86400000) + 1;
}

export function resolvePeriodBounds({ period, customFrom, customTo }, meta, asOf = "") {
  if (period === "all_dates") return {};
  if (!meta?.date_max) {
    if (period === "custom" && customFrom && customTo) {
      const to = asOf && customTo > asOf ? asOf : customTo;
      const from = customFrom > to ? to : customFrom;
      return { from, to };
    }
    return {};
  }
  const min = meta.date_min || meta.date_max;
  const max = asOf && asOf < meta.date_max ? asOf : meta.date_max;
  const effectiveMin = min > max ? max : min;

  if (period === "custom") {
    let from = customFrom && customFrom >= effectiveMin ? customFrom : effectiveMin;
    let to = customTo && customTo <= max ? customTo : max;
    if (from > max) from = max;
    if (to > max) to = max;
    return from <= to ? { from, to } : { from: to, to: from };
  }
  if (period === "all") {
    return { from: effectiveMin, to: max };
  }
  if (period === "test" && meta.test_start) {
    const testStart = meta.test_start <= max ? meta.test_start : effectiveMin;
    return { from: testStart, to: max };
  }
  const days = Math.max(1, parseInt(period || "7", 10) || 7);
  const candidate = addDays(max, -(days - 1));
  return { from: candidate < effectiveMin ? effectiveMin : candidate, to: max };
}

export const fmtNum = (n) => Math.round(n ?? 0).toLocaleString("fr-FR");

export const fmtDzd = (n) => {
  const v = n ?? 0;
  if (Math.abs(v) >= 1e9) return `${(v / 1e9).toFixed(2)} Md DZD`;
  if (Math.abs(v) >= 1e6) return `${(v / 1e6).toFixed(1)} M DZD`;
  return `${fmtNum(v)} DZD`;
};

// Backend rates (approval_rate, reject_rate, cancel_rate, decline_rate, channel_mix, coverage) are 0..1 ratios.
export const fmtRate = (ratio, decimals = 1) =>
  ratio == null ? "—" : `${(ratio * 100).toFixed(decimals)} %`;

// Backend forecast errors (mape, wape, baseline_mape, baseline_wape) are already percentages.
export const fmtPctValue = (pct, decimals = 1) =>
  pct == null ? "—" : `${Number(pct).toFixed(decimals)} %`;

export const fmtMetric = (val, decimals = 3) => (val == null ? "—" : Number(val).toFixed(decimals));

export const fmtDeltaPct = (v) => {
  if (v == null || Number.isNaN(v)) return "—";
  const sign = v > 0 ? "+" : "";
  return `${sign}${v.toFixed(1)} %`;
};

export const fmtDeltaPp = (v) => {
  if (v == null || Number.isNaN(v)) return "—";
  const sign = v > 0 ? "+" : "";
  return `${sign}${v.toFixed(2)} pp`;
};

export const fmtDay = (iso) => {
  if (!iso) return "";
  return new Date(`${iso.slice(0, 10)}T00:00:00Z`).toLocaleDateString("en-GB", {
    day: "2-digit",
    month: "short",
    timeZone: "UTC",
  });
};

export const fmtTimestamp = (t) => {
  if (!t) return "";
  if (t.length <= 10) return fmtDay(t);
  const [day, time] = t.split("T");
  return `${fmtDay(day)} ${time?.slice(0, 5) || ""}`.trim();
};

// Payment times are local wall-clock values without a timezone: shown as stored, never converted.
// Use fmtIsoDateTime only for timestamps that carry an offset (runs, operator actions, compliance, briefs).
export const fmtIsoDateTime = (iso) => {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return (
    d.toLocaleString("en-GB", {
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
      timeZone: "UTC",
      hour12: false,
    }) + " UTC"
  );
};

export function sumAnomalies(anomalies = {}) {
  return CRITICALITY_LEVELS.reduce((acc, k) => acc + (anomalies?.[k] ?? 0), 0);
}

// Evidence fields worth showing, in reading order. Others repeat the page header or are internal.
export const EVIDENCE_LABELS = {
  observed_tx: "Transactions that day",
  expected_tx: "Expected that day",
  tx_delta: "Difference that day",
  window_days: "Days in window",
  window_observed: "Transactions in window",
  window_expected: "Expected in window",
  window_delta: "Difference in window",
  observed_amount: "Typical amount that day",
  reference_amount: "Usual typical amount",
  amount_delta: "Amount difference",
  affected: "Payments affected",
  rate: "Share that day",
  usual_rate: "Usual share",
  channel: "Main channel that day",
  channel_share: "Share on that channel",
  rarity: "How rare",
  history_days: "Days of history",
  baseline_source: "Compared against",
  holiday_name: "Public holiday",
};

// The reference a merchant-day was judged against (`baseline_source`, and `benchmark` on merchants).
export const BASELINE_LABELS = {
  own: "Own history",
  own_history: "Own history",
  peer_category_channel: "Category and channel peers",
  peer_category: "Category peers",
  network: "Network benchmark",
  none: "Not enough data yet",
};

const FALLBACK_SOURCES = {
  peer_category_channel: "merchants in the same category with the same main channel",
  peer_category: "merchants in the same category",
  network: "the whole network",
};

/** Short badge for a merchant with limited history, or null for an established one. */
export function benchmarkBadge(merchant) {
  if (!merchant) return null;
  if (FALLBACK_SOURCES[merchant.benchmark]) return BASELINE_LABELS[merchant.benchmark];
  return merchant.is_new ? "New merchant" : null;
}

/** One sentence explaining a fallback reference, or null for own history. */
export function benchmarkNote(benchmark) {
  const source = FALLBACK_SOURCES[benchmark];
  return source ? `Limited merchant history: the expected level comes from ${source}.` : null;
}

export const PHASE_META = {
  ongoing: { tone: "red", label: "Ongoing" },
  recovering: { tone: "blue", label: "Recovering" },
  recovered: { tone: "green", label: "Recovered" },
};

export const GROUP_BY_LABELS = {
  merchant_category: "Category",
  payment_channel: "Channel",
  merchant: "Merchant",
};

/**
 * Category names from GET /meta/filters, which sends `{value, label}` objects.
 * Plain strings are accepted too. Until the filters load, the list is empty.
 */
export function categoryNames(list) {
  return (list || []).map((c) => (typeof c === "string" ? c : c?.value)).filter(Boolean);
}
