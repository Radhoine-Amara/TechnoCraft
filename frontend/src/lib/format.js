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

export function resolvePeriodBounds({ period, customFrom, customTo }, meta) {
  if (period === "all_dates") return {};
  if (!meta?.date_max) return {};
  const min = meta.date_min || meta.date_max;
  const max = meta.date_max;

  if (period === "custom") {
    const from = customFrom && customFrom >= min ? customFrom : min;
    const to = customTo && customTo <= max ? customTo : max;
    return from <= to ? { from, to } : { from: to, to: from };
  }
  if (period === "all") {
    return { from: min, to: max };
  }
  if (period === "test" && meta.test_start) {
    return { from: meta.test_start, to: max };
  }
  const days = Math.max(1, parseInt(period || "7", 10) || 7);
  const candidate = addDays(max, -(days - 1));
  return { from: candidate < min ? min : candidate, to: max };
}

export const fmtNum = (n) => Math.round(n ?? 0).toLocaleString("fr-FR");

export const fmtDzd = (n) => {
  const v = n ?? 0;
  if (Math.abs(v) >= 1e9) return `${(v / 1e9).toFixed(2)} Md DZD`;
  if (Math.abs(v) >= 1e6) return `${(v / 1e6).toFixed(1)} M DZD`;
  return `${fmtNum(v)} DZD`;
};

// Backend rates (approval_rate, reject_rate, cancel_rate, decline_rate, channel_mix) are 0..1 ratios.
export const fmtRate = (ratio, decimals = 1) =>
  ratio == null ? "—" : `${(ratio * 100).toFixed(decimals)} %`;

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
// Use fmtIsoDateTime only for timestamps that carry an offset (runs, operator actions).
export const fmtIsoDateTime = (iso) => {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "UTC",
    hour12: false,
  }) + " UTC";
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
