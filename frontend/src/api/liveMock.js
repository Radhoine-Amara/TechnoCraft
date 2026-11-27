const REQUIRED_COLUMNS = [
  "merchant_id",
  "masked_pan",
  "transaction_date",
  "amount",
  "payment_channel",
  "transaction_status",
  "merchant_category",
];

const MAX_BYTES = 5 * 1024 * 1024;
const DEFAULT_EXPECTED_TODAY = 12;

const state = {
  current_day: null,
  last_received_at: null,
  closed_days: 0,
  transactions: [],
  merchants: new Map(),
  alerts: [],
  next_alert_id: 1,
};

function makeCardRef(rawPan) {
  const s = String(rawPan || "card");
  let hash = 0;
  for (let i = 0; i < s.length; i += 1) {
    hash = (hash * 31 + s.charCodeAt(i)) >>> 0;
  }
  const suffix = hash.toString(16).padStart(6, "0").slice(-6);
  return `card_${suffix}`;
}

function splitCsvRow(line) {
  const out = [];
  let cur = "";
  let inQuotes = false;
  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i];
    if (ch === '"') {
      if (inQuotes && line[i + 1] === '"') {
        cur += '"';
        i += 1;
      } else {
        inQuotes = !inQuotes;
      }
    } else if (ch === "," && !inQuotes) {
      out.push(cur.trim());
      cur = "";
    } else {
      cur += ch;
    }
  }
  out.push(cur.trim());
  return out;
}

function requireSupervisor(token, ApiError) {
  if (!token) {
    throw new ApiError("Sign in as supervisor to perform this action.", {
      status: 401,
      title: "Unauthorized",
      detail: "Sign in as supervisor to perform this action.",
    });
  }
  if (token.startsWith("mock.manager.")) {
    throw new ApiError("Supervisor role required for live controls and CSV upload.", {
      status: 403,
      title: "Forbidden",
      detail: "Supervisor role required for live controls and CSV upload.",
    });
  }
}

function recomputeMerchantStates() {
  const nowIso = new Date().toISOString();
  let newAlerts = 0;

  for (const m of state.merchants.values()) {
    const declinedRate = m.payments_today > 0 ? m.declined_today / m.payments_today : 0;
    m.declined_rate = declinedRate;
    const prevState = m.state;

    if (m.payments_today >= Math.max(24, m.expected_today * 2)) {
      m.state = "confirmed";
    } else if (declinedRate >= 0.3 && m.payments_today >= 4) {
      m.state = "warning";
    } else {
      m.state = "normal";
    }

    if (m.state === "confirmed" && prevState !== "confirmed") {
      state.alerts.unshift({
        alert_id: state.next_alert_id++,
        created_at: nowIso,
        merchant_id: m.merchant_id,
        category: m.category,
        day: state.current_day,
        signal_type: "S2_burst_surge",
        signal_label: "Volume surge",
        level: "confirmed",
        criticality: "Critical",
        message: `${m.merchant_id} exceeded expected volume (${m.payments_today} vs ${m.expected_today} expected).`,
        explanation: `Live payment volume reached ${m.payments_today} transactions today against an expected baseline of ${m.expected_today}.`,
        recommended_action: "Verify terminal traffic and confirm whether a promotional or batch event is active.",
        owner_team: "Operations Desk",
        acked: false,
      });
      newAlerts += 1;
    } else if (m.state === "warning" && prevState === "normal") {
      state.alerts.unshift({
        alert_id: state.next_alert_id++,
        created_at: nowIso,
        merchant_id: m.merchant_id,
        category: m.category,
        day: state.current_day,
        signal_type: "S3_decline_spike",
        signal_label: "Elevated decline share",
        level: "early_warning",
        criticality: "High",
        message: `${m.merchant_id} decline share rose to ${(declinedRate * 100).toFixed(1)}%.`,
        explanation: `Declined transactions accounted for ${(declinedRate * 100).toFixed(1)}% of ${m.payments_today} live payments so far today.`,
        recommended_action: "Monitor channel connectivity and check gateway responses.",
        owner_team: "Channel Support",
        acked: false,
      });
      newAlerts += 1;
    }
  }
  return newAlerts;
}

export function mockGetLiveStatus() {
  const openAlerts = state.alerts.filter((a) => !a.acked).length;
  let paymentsToday = 0;
  for (const m of state.merchants.values()) {
    paymentsToday += m.payments_today;
  }
  return {
    current_day: state.current_day,
    last_received_at: state.last_received_at,
    payments_today: paymentsToday,
    closed_days: state.closed_days,
    open_alerts: openAlerts,
  };
}

export function mockGetLiveMerchants() {
  const items = Array.from(state.merchants.values())
    .map((m) => ({
      merchant_id: m.merchant_id,
      category: m.category,
      payments_today: m.payments_today,
      expected_today: m.expected_today,
      declined_rate: Number((m.declined_rate || 0).toFixed(4)),
      state: m.state,
    }))
    .sort((a, b) => b.payments_today - a.payments_today);
  return { items };
}

export function mockGetLiveTransactions({ page = 1, page_size = 25 } = {}) {
  const safePage = Math.max(1, Number(page) || 1);
  const safeSize = Math.max(1, Math.min(200, Number(page_size) || 25));
  const start = (safePage - 1) * safeSize;
  const items = state.transactions.slice(start, start + safeSize);
  return {
    items,
    total: state.transactions.length,
    page: safePage,
    page_size: safeSize,
  };
}

export function mockGetAlerts({ since_id = 0, status = "open", page_size = 50 } = {}) {
  const minId = Math.max(0, Number(since_id) || 0);
  const limit = Math.max(1, Math.min(200, Number(page_size) || 50));
  const items = state.alerts
    .filter((a) => a.alert_id > minId)
    .filter((a) => (status === "open" ? !a.acked : true))
    .slice(0, limit);
  const lastId = state.alerts.reduce((max, a) => Math.max(max, a.alert_id), minId);
  return { items, last_id: lastId };
}

export function mockAckAlert(alertId) {
  const target = state.alerts.find((a) => String(a.alert_id) === String(alertId));
  if (target) {
    target.acked = true;
  }
  return { alert_id: Number(alertId) || alertId, at: new Date().toISOString() };
}

export function mockCloseLiveDay(token, ApiError) {
  requireSupervisor(token, ApiError);
  if (!state.current_day) {
    throw new ApiError("No open live day to close.", {
      status: 409,
      title: "Conflict",
      detail: "No open live day to close.",
    });
  }
  const closingDay = state.current_day;
  const nowIso = new Date().toISOString();
  for (const m of state.merchants.values()) {
    if (m.state === "confirmed" || m.state === "warning") {
      state.alerts.unshift({
        alert_id: state.next_alert_id++,
        created_at: nowIso,
        merchant_id: m.merchant_id,
        category: m.category,
        day: closingDay,
        signal_type: m.state === "confirmed" ? "S2_burst_surge" : "S3_decline_spike",
        signal_label: "End-of-day confirmation",
        level: "day_result",
        criticality: m.state === "confirmed" ? "Critical" : "Medium",
        message: `Day ${closingDay} closed for ${m.merchant_id} with ${m.payments_today} transactions.`,
        explanation: `Final day-close evaluation recorded ${m.payments_today} payments vs ${m.expected_today} expected (${(m.declined_rate * 100).toFixed(1)}% declined).`,
        recommended_action: "Review daily summary before official batch reconciliation.",
        owner_team: "Operations Desk",
        acked: false,
      });
    }
  }
  state.closed_days += 1;
  state.current_day = null;
  state.merchants.clear();
  return mockGetLiveStatus();
}

export function mockResetLive(token, ApiError) {
  requireSupervisor(token, ApiError);
  state.current_day = null;
  state.last_received_at = null;
  state.closed_days = 0;
  state.transactions = [];
  state.merchants.clear();
  state.alerts = [];
  return mockGetLiveStatus();
}

export function mockUploadLiveCsv(csvText, token, ApiError) {
  requireSupervisor(token, ApiError);
  const text = String(csvText || "");
  const bytes = new Blob([text]).size;
  if (bytes > MAX_BYTES) {
    throw new ApiError("Uploaded file exceeds the 5 MB size limit.", {
      status: 413,
      title: "Payload Too Large",
      detail: "Uploaded file exceeds the 5 MB size limit.",
    });
  }
  const rawLines = text
    .replace(/\r\n/g, "\n")
    .replace(/\r/g, "\n")
    .split("\n")
    .filter((line) => line.trim() !== "");

  if (rawLines.length === 0) {
    throw new ApiError("CSV file is empty.", {
      status: 422,
      title: "Unprocessable Entity",
      detail: "CSV file is empty.",
    });
  }

  const headers = splitCsvRow(rawLines[0]).map((h) => h.toLowerCase());
  const missing = REQUIRED_COLUMNS.filter((col) => !headers.includes(col));
  if (missing.length > 0) {
    throw new ApiError(`Missing required CSV columns: ${missing.join(", ")}`, {
      status: 422,
      title: "Invalid CSV columns",
      detail: `Missing required CSV columns: ${missing.join(", ")}`,
    });
  }

  const idx = Object.fromEntries(headers.map((h, i) => [h, i]));
  const rejected = [];
  let accepted = 0;
  const acceptedRows = [];

  for (let i = 1; i < rawLines.length; i += 1) {
    const rowNum = i + 1;
    const cols = splitCsvRow(rawLines[i]);
    if (cols.length < REQUIRED_COLUMNS.length) {
      rejected.push({ row: rowNum, reason: "Too few columns" });
      continue;
    }
    const merchantId = cols[idx.merchant_id] || "";
    const rawPan = cols[idx.masked_pan] || "";
    const txDate = cols[idx.transaction_date] || "";
    const amount = Number(cols[idx.amount]);
    const channel = cols[idx.payment_channel] || "";
    const status = cols[idx.transaction_status] || "";
    const category = cols[idx.merchant_category] || "";

    if (!merchantId) {
      rejected.push({ row: rowNum, reason: "Missing merchant_id" });
      continue;
    }
    if (!/^\d{4}-\d{2}-\d{2}/.test(txDate)) {
      rejected.push({ row: rowNum, reason: "Invalid transaction_date" });
      continue;
    }
    if (!Number.isFinite(amount) || amount <= 0) {
      rejected.push({ row: rowNum, reason: "Invalid positive amount" });
      continue;
    }
    if (!channel || !status || !category) {
      rejected.push({ row: rowNum, reason: "Missing channel, status, or category" });
      continue;
    }

    accepted += 1;
    acceptedRows.push({
      ts: txDate.length === 10 ? `${txDate}T12:00:00` : txDate,
      day: txDate.slice(0, 10),
      merchant_id: merchantId,
      card_ref: makeCardRef(rawPan),
      amount,
      channel,
      status,
      category,
    });
  }

  if (acceptedRows.length > 0) {
    const latestDay = acceptedRows.reduce((d, r) => (r.day > d ? r.day : d), state.current_day || "");
    if (latestDay && latestDay !== state.current_day) {
      state.current_day = latestDay;
    }
    state.last_received_at = new Date().toISOString();
    for (let i = acceptedRows.length - 1; i >= 0; i -= 1) {
      const r = acceptedRows[i];
      state.transactions.unshift({
        ts: r.ts,
        merchant_id: r.merchant_id,
        card_ref: r.card_ref,
        amount: r.amount,
        channel: r.channel,
        status: r.status,
        category: r.category,
      });
      const existing = state.merchants.get(r.merchant_id) || {
        merchant_id: r.merchant_id,
        category: r.category,
        payments_today: 0,
        declined_today: 0,
        expected_today: DEFAULT_EXPECTED_TODAY,
        declined_rate: 0,
        state: "normal",
      };
      existing.payments_today += 1;
      if (String(r.status).toLowerCase() === "declined" || String(r.status).toLowerCase() === "failed") {
        existing.declined_today += 1;
      }
      state.merchants.set(r.merchant_id, existing);
    }
  }

  const newAlerts = recomputeMerchantStates();
  return {
    accepted,
    rejected,
    current_day: state.current_day,
    new_alerts: newAlerts,
  };
}
