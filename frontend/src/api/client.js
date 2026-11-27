import axios from "axios";

const http = axios.create({
  baseURL: import.meta.env.VITE_API_URL || "http://localhost:8000",
  timeout: 10000,
  paramsSerializer: { indexes: null },
});

// Defence in depth: drop any card-number fields from responses before UI state sees them.
const FORBIDDEN_KEYS = new Set(["masked_pan", "pan", "card_number"]);
function scrub(value) {
  if (Array.isArray(value)) return value.map(scrub);
  if (value && typeof value === "object") {
    return Object.fromEntries(
      Object.entries(value)
        .filter(([key]) => !FORBIDDEN_KEYS.has(key))
        .map(([key, item]) => [key, scrub(item)])
    );
  }
  return value;
}

http.interceptors.response.use((res) => {
  if (res.data && !(res.data instanceof Blob)) {
    res.data = scrub(res.data);
  }
  return res;
});

function cleanParams(params = {}) {
  const out = {};
  for (const [key, value] of Object.entries(params)) {
    if (Array.isArray(value)) {
      const items = value.filter((item) => item !== "" && item != null);
      if (items.length > 0) out[key] = items;
    } else if (value !== "" && value != null) {
      out[key] = value;
    }
  }
  return out;
}

export class ApiError extends Error {
  constructor(
    message,
    { status = 0, type = null, title = null, detail = null, isNetworkError = false, requestId = null } = {}
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.type = type;
    this.title = title;
    this.detail = detail || message;
    this.isNetworkError = isNetworkError;
    this.requestId = requestId;
  }
}

export function isAbortError(err) {
  return axios.isCancel(err) || err?.name === "CanceledError" || err?.name === "AbortError";
}

function toApiError(err) {
  if (isAbortError(err)) throw err;
  if (!err?.response) {
    const timedOut = err?.code === "ECONNABORTED";
    const msg = timedOut
      ? "Request timed out while waiting for the SATIM API."
      : "Unable to reach the SATIM API. Check that the backend is running.";
    throw new ApiError(msg, {
      status: 0,
      title: timedOut ? "Request timeout" : "Network error",
      detail: msg,
      isNetworkError: true,
    });
  }
  const { status, data, headers } = err.response;
  const requestId = data?.request_id || headers?.["x-request-id"] || null;
  const type = data?.type || null;
  const title = data?.title || null;
  let detail = data?.detail || title || err.message || `Request failed (${status})`;
  if (Array.isArray(detail)) {
    detail = detail.map((item) => item?.msg || JSON.stringify(item)).join("; ");
  }
  throw new ApiError(String(detail), {
    status,
    type,
    title,
    detail: String(detail),
    isNetworkError: false,
    requestId,
  });
}

async function getJson(path, params, signal, extraConfig = {}) {
  try {
    const { data } = await http.get(path, {
      params: params ? cleanParams(params) : undefined,
      signal,
      ...extraConfig,
    });
    return data;
  } catch (err) {
    toApiError(err);
  }
}

async function postJson(path, body, signal) {
  try {
    const { data } = await http.post(path, body, { signal });
    return data;
  } catch (err) {
    toApiError(err);
  }
}

// Meta, Health, Compliance & Traceability
export const getHealth = (signal) => getJson("/api/v1/health", undefined, signal);
export const getFilterOptions = (signal) => getJson("/api/v1/meta/filters", undefined, signal);
export const getCompliance = (signal) =>
  getJson("/api/v1/meta/compliance", undefined, signal, { timeout: 20000 });
export const getTraceability = (signal) => getJson("/api/v1/meta/traceability", undefined, signal);

// Overview
export const getOverviewKpis = (params, signal) => getJson("/api/v1/overview/kpis", params, signal);
export const getOverviewTimeseries = (params, signal) =>
  getJson("/api/v1/overview/timeseries", params, signal);
export const getOverviewBreakdown = (params, signal) =>
  getJson("/api/v1/overview/breakdown", params, signal);

// Merchants
export const getMerchants = (params, signal) => getJson("/api/v1/merchants", params, signal);
export const getMerchantProfile = (merchantId, params, signal) =>
  getJson(`/api/v1/merchants/${encodeURIComponent(merchantId)}`, params, signal);
export const getMerchantTimeseries = (merchantId, params, signal) =>
  getJson(`/api/v1/merchants/${encodeURIComponent(merchantId)}/timeseries`, params, signal);
export const getMerchantHourly = (merchantId, params, signal) =>
  getJson(`/api/v1/merchants/${encodeURIComponent(merchantId)}/hourly`, params, signal);

// Forecasts & Reports
export const getForecast = (params, signal) => getJson("/api/v1/forecasts", params, signal);
export const getForecastBacktest = (signal) => getJson("/api/v1/forecasts/backtest", undefined, signal);
export const getMerchantBrief = (merchantId, signal) =>
  getJson(`/api/v1/reports/merchant-brief/${encodeURIComponent(merchantId)}`, undefined, signal);

// Incidents & Operator Actions
export const getIncidents = (params, signal) => getJson("/api/v1/incidents", params, signal);
export const getIncidentDetail = (incidentId, params, signal) =>
  getJson(`/api/v1/incidents/${encodeURIComponent(incidentId)}`, params, signal);
export const postIncidentAction = (incidentId, payload, signal) =>
  postJson(`/api/v1/incidents/${encodeURIComponent(incidentId)}/actions`, payload, signal);

// Anomalies & Transactions
export const getAnomalies = (params, signal) => getJson("/api/v1/anomalies", params, signal);
export const getAnomalyDetail = (anomalyId, params, signal) =>
  getJson(`/api/v1/anomalies/${encodeURIComponent(anomalyId)}`, params, signal);
export const getTransactions = (params, signal) => getJson("/api/v1/transactions", params, signal);

export function parseTransactionsQuery(queryPath = "") {
  const qIndex = queryPath.indexOf("?");
  if (qIndex === -1) return {};
  const sp = new URLSearchParams(queryPath.slice(qIndex + 1));
  const merchantIds = sp.getAll("merchant_id").filter(Boolean);
  return {
    merchant_id: merchantIds[0] || "",
    from: sp.get("from") || "",
    to: sp.get("to") || "",
    category: sp.get("category") || "",
    channel: sp.get("channel") || "",
    status: sp.get("status") || "",
    hour: sp.get("hour") || "",
  };
}

// Evaluation, Data Quality & Export
export const getModelReport = (signal) => getJson("/api/v1/model/report", undefined, signal);
export const getDataQuality = (signal) => getJson("/api/v1/data-quality", undefined, signal);

export async function downloadPredictionsCsv() {
  try {
    const res = await http.get("/api/v1/export/predictions", {
      responseType: "blob",
      timeout: 20000,
    });
    const cd = res.headers?.["content-disposition"] || "";
    const match = cd.match(/filename="?([^"]+)"?/i);
    const filename = match?.[1] || "y_pred_anomalies.csv";
    const url = URL.createObjectURL(res.data);
    const a = Object.assign(document.createElement("a"), { href: url, download: filename });
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    return { filename, sha256: res.headers?.["x-content-sha256"] || null };
  } catch (err) {
    if (err?.response?.data instanceof Blob) {
      try {
        const text = await err.response.data.text();
        const parsed = JSON.parse(text);
        err.response.data = parsed;
      } catch {
        // leave original error
      }
    }
    toApiError(err);
  }
}

// Ask SATIM: a local model answers; allow it time (the default client timeout is 10 s)
export async function askSatim(question, signal) {
  try {
    const { data } = await http.post("/api/v1/assistant/ask", { question }, { signal, timeout: 120000 });
    return data;
  } catch (err) {
    toApiError(err);
  }
}

// Pipeline Runs
export const getPipelineRuns = (signal) => getJson("/api/v1/pipeline/runs", undefined, signal);
export const startPipelineRun = (signal) => postJson("/api/v1/pipeline/runs", {}, signal);
