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
  constructor(message, { status = 0, isNetworkError = false, requestId = null } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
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
    throw new ApiError(
      timedOut
        ? "Request timed out while waiting for the SATIM API."
        : "Unable to reach the SATIM API. Check that the backend is running.",
      { status: 0, isNetworkError: true }
    );
  }
  const { status, data, headers } = err.response;
  const requestId = data?.request_id || headers?.["x-request-id"] || null;
  let detail = data?.detail || data?.title || err.message || `Request failed (${status})`;
  if (Array.isArray(detail)) {
    detail = detail.map((item) => item?.msg || JSON.stringify(item)).join("; ");
  }
  throw new ApiError(String(detail), { status, isNetworkError: false, requestId });
}

async function getJson(path, params, signal) {
  try {
    const { data } = await http.get(path, {
      params: params ? cleanParams(params) : undefined,
      signal,
    });
    return data;
  } catch (err) {
    toApiError(err);
  }
}

export const getHealth = (signal) => getJson("/api/v1/health", undefined, signal);

export const getFilterOptions = (signal) => getJson("/api/v1/meta/filters", undefined, signal);

export const getOverviewKpis = (params, signal) => getJson("/api/v1/overview/kpis", params, signal);

export const getOverviewTimeseries = (params, signal) =>
  getJson("/api/v1/overview/timeseries", params, signal);

export const getOverviewBreakdown = (params, signal) =>
  getJson("/api/v1/overview/breakdown", params, signal);

export const getMerchants = (params, signal) => getJson("/api/v1/merchants", params, signal);

export const getMerchantProfile = (merchantId, params, signal) =>
  getJson(`/api/v1/merchants/${encodeURIComponent(merchantId)}`, params, signal);

export const getMerchantTimeseries = (merchantId, params, signal) =>
  getJson(`/api/v1/merchants/${encodeURIComponent(merchantId)}/timeseries`, params, signal);

export const getMerchantHourly = (merchantId, params, signal) =>
  getJson(`/api/v1/merchants/${encodeURIComponent(merchantId)}/hourly`, params, signal);
