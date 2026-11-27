import axios from "axios";
import {
  mockCreateCalendarEvent,
  mockDeleteCalendarEvent,
  mockGetCalendar,
  mockUpdateCalendarEvent,
} from "./calendarMock";
import {
  mockAckAlert,
  mockCloseLiveDay,
  mockGetAlerts,
  mockGetLiveMerchants,
  mockGetLiveStatus,
  mockGetLiveTransactions,
  mockResetLive,
  mockUploadLiveCsv,
} from "./liveMock";
import {
  mockCreateContact,
  mockDeleteContact,
  mockDownloadReportCsv,
  mockGetContacts,
  mockGetNotifications,
  mockGetReportSummary,
} from "./reportsAndNotifyMock";

const TOKEN_STORAGE_KEY = "satim_auth_token";
const MOCK_CATEGORIES = new Set([
  "telecom",
  "electronics",
  "food",
  "groceries",
  "health",
  "retail",
  "travel",
]);

let onUnauthorizedCallback = null;

export function setUnauthorizedHandler(fn) {
  onUnauthorizedCallback = typeof fn === "function" ? fn : null;
}

export function getAuthToken() {
  try {
    return window.sessionStorage.getItem(TOKEN_STORAGE_KEY) || "";
  } catch {
    return "";
  }
}

export function setAuthToken(token) {
  try {
    if (token) {
      window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // ignore storage access errors
  }
}

export function clearAuthToken() {
  try {
    window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // ignore storage access errors
  }
}

const http = axios.create({
  baseURL: import.meta.env.VITE_API_URL || "http://localhost:8000",
  timeout: 10000,
  paramsSerializer: { indexes: null },
});

http.interceptors.request.use((config) => {
  const token = getAuthToken();
  if (token) {
    config.headers = config.headers || {};
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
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

function toApiError(err, { isLogin = false, skipUnauthorizedHandler = false } = {}) {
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
  if (status === 401 && isLogin && !data?.detail) {
    detail = "Wrong username or password";
  } else if (status === 429 && !data?.detail) {
    detail = "Too many attempts, wait one minute";
  }

  if (status === 401 && !isLogin && !err.config?._skipUnauthorizedHandler && !skipUnauthorizedHandler) {
    clearAuthToken();
    onUnauthorizedCallback?.();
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

// Authentication & Roles (calls live /api/v1/auth/* first, falls back to local mock on 404/network error)
function resolveMockUser(username) {
  const clean = String(username || "").trim().toLowerCase();
  if (clean === "supervisor") {
    return { username: "supervisor", role: "supervisor", category: null };
  }
  if (clean.startsWith("manager.")) {
    const category = clean.slice("manager.".length);
    if (MOCK_CATEGORIES.has(category)) {
      return { username: `manager.${category}`, role: "manager", category };
    }
  }
  return null;
}

function shouldFallbackAuth(err) {
  return !err?.response || err.response.status === 404 || err.response.status === 501;
}

function mockLogin(username, password) {
  const user = resolveMockUser(username);
  if (!user || !String(password || "").trim()) {
    throw new ApiError("Wrong username or password", {
      status: 401,
      title: "Unauthorized",
      detail: "Wrong username or password",
    });
  }
  const expMs = Date.now() + 8 * 60 * 60 * 1000;
  const token = `mock.${user.username}.${expMs}`;
  const expires_at = new Date(expMs).toISOString();
  setAuthToken(token);
  return { token, expires_at, user, mock: true };
}

function mockMe() {
  const token = getAuthToken();
  if (!token || !token.startsWith("mock.")) {
    throw new ApiError("Session expired. Please sign in again.", {
      status: 401,
      title: "Unauthorized",
      detail: "Session expired. Please sign in again.",
    });
  }
  const parts = token.split(".");
  const expMs = Number(parts[parts.length - 1]);
  const username = parts.slice(1, -1).join(".");
  const user = resolveMockUser(username);
  if (!user || !Number.isFinite(expMs) || Date.now() > expMs) {
    clearAuthToken();
    throw new ApiError("Session expired. Please sign in again.", {
      status: 401,
      title: "Unauthorized",
      detail: "Session expired. Please sign in again.",
    });
  }
  return user;
}

export async function authLogin(username, password, signal) {
  try {
    const { data } = await http.post(
      "/api/v1/auth/login",
      { username: String(username || "").trim(), password: String(password || "") },
      { signal, _skipUnauthorizedHandler: true }
    );
    if (data?.token) {
      setAuthToken(data.token);
    }
    return data;
  } catch (err) {
    if (isAbortError(err)) throw err;
    if (shouldFallbackAuth(err)) {
      return mockLogin(username, password);
    }
    toApiError(err, { isLogin: true, skipUnauthorizedHandler: true });
  }
}

export async function authMe(signal, { skipUnauthorizedHandler = false } = {}) {
  const token = getAuthToken();
  if (!token) return null;
  if (token.startsWith("mock.")) {
    return mockMe();
  }
  try {
    const { data } = await http.get("/api/v1/auth/me", {
      signal,
      _skipUnauthorizedHandler: skipUnauthorizedHandler,
    });
    return data?.user || data;
  } catch (err) {
    if (isAbortError(err)) throw err;
    if (shouldFallbackAuth(err)) {
      return mockMe();
    }
    if (err?.response?.status === 401) {
      clearAuthToken();
    }
    toApiError(err, { skipUnauthorizedHandler });
  }
}

export async function authLogout() {
  const token = getAuthToken();
  try {
    if (token && !token.startsWith("mock.")) {
      await http.post("/api/v1/auth/logout", {}, { _skipUnauthorizedHandler: true });
    }
  } catch (err) {
    if (!shouldFallbackAuth(err)) {
      clearAuthToken();
      toApiError(err, { skipUnauthorizedHandler: true });
    }
  } finally {
    clearAuthToken();
  }
}

// Live Data, Alerts & CSV Upload (calls live endpoints first, falls back cleanly on 404/network error)
export async function getLiveStatus(signal) {
  try {
    const { data } = await http.get("/api/v1/live/status", { signal });
    return data;
  } catch (err) {
    if (isAbortError(err)) throw err;
    if (shouldFallbackAuth(err)) return mockGetLiveStatus();
    toApiError(err);
  }
}

export async function getLiveMerchants(signal) {
  try {
    const { data } = await http.get("/api/v1/live/merchants", { signal });
    return data;
  } catch (err) {
    if (isAbortError(err)) throw err;
    if (shouldFallbackAuth(err)) return mockGetLiveMerchants();
    toApiError(err);
  }
}

export async function getLiveTransactions(params = {}, signal) {
  try {
    const { data } = await http.get("/api/v1/live/transactions", {
      params: cleanParams(params),
      signal,
    });
    return data;
  } catch (err) {
    if (isAbortError(err)) throw err;
    if (shouldFallbackAuth(err)) return mockGetLiveTransactions(params);
    toApiError(err);
  }
}

export async function getAlerts(params = {}, signal) {
  try {
    const { data } = await http.get("/api/v1/alerts", {
      params: cleanParams(params),
      signal,
    });
    return data;
  } catch (err) {
    if (isAbortError(err)) throw err;
    if (shouldFallbackAuth(err)) return mockGetAlerts(params);
    toApiError(err);
  }
}

export async function ackAlert(alertId, signal) {
  try {
    const { data } = await http.post(`/api/v1/alerts/${encodeURIComponent(alertId)}/ack`, {}, { signal });
    return data;
  } catch (err) {
    if (isAbortError(err)) throw err;
    if (shouldFallbackAuth(err)) return mockAckAlert(alertId);
    toApiError(err);
  }
}

export async function closeLiveDay(signal) {
  try {
    const { data } = await http.post("/api/v1/live/days/close", {}, { signal });
    return data;
  } catch (err) {
    if (isAbortError(err)) throw err;
    if (shouldFallbackAuth(err)) return mockCloseLiveDay(getAuthToken(), ApiError);
    toApiError(err);
  }
}

export async function resetLiveData(signal) {
  try {
    const { data } = await http.post("/api/v1/live/reset", {}, { signal });
    return data;
  } catch (err) {
    if (isAbortError(err)) throw err;
    if (shouldFallbackAuth(err)) return mockResetLive(getAuthToken(), ApiError);
    toApiError(err);
  }
}

export async function uploadLiveCsv(csvText, { onProgress, signal } = {}) {
  try {
    const { data } = await http.post("/api/v1/live/upload", csvText, {
      headers: { "Content-Type": "text/csv" },
      timeout: 60000,
      signal,
      onUploadProgress: (evt) => {
        if (onProgress && evt.total) {
          onProgress(Math.min(100, Math.round((evt.loaded * 100) / evt.total)));
        }
      },
    });
    return data;
  } catch (err) {
    if (isAbortError(err)) throw err;
    if (shouldFallbackAuth(err)) {
      onProgress?.(100);
      return mockUploadLiveCsv(csvText, getAuthToken(), ApiError);
    }
    if (err?.response?.status === 413 && !err.response.data?.detail) {
      throw new ApiError("Uploaded file exceeds the 5 MB limit.", {
        status: 413,
        title: "Payload Too Large",
        detail: "Uploaded file exceeds the 5 MB limit.",
      });
    }
    if (err?.response?.status === 422 && !err.response.data?.detail) {
      throw new ApiError("Invalid CSV columns or row format.", {
        status: 422,
        title: "Invalid CSV",
        detail: "Invalid CSV columns or row format.",
      });
    }
    toApiError(err);
  }
}

// Calendar & Events (calls live /api/v1/calendar* first, falls back cleanly on 404/network error)
export async function getCalendarEvents(params = {}, signal) {
  try {
    const { data } = await http.get("/api/v1/calendar", {
      params: cleanParams(params),
      signal,
    });
    return data;
  } catch (err) {
    if (isAbortError(err)) throw err;
    if (shouldFallbackAuth(err)) return mockGetCalendar(params);
    toApiError(err);
  }
}

export async function createCalendarEvent(payload, signal) {
  try {
    const { data } = await http.post("/api/v1/calendar", payload, { signal });
    return data;
  } catch (err) {
    if (isAbortError(err)) throw err;
    if (shouldFallbackAuth(err)) return mockCreateCalendarEvent(payload, getAuthToken(), ApiError);
    toApiError(err);
  }
}

export async function updateCalendarEvent(eventId, payload, signal) {
  try {
    const { data } = await http.put(`/api/v1/calendar/${encodeURIComponent(eventId)}`, payload, {
      signal,
    });
    return data;
  } catch (err) {
    if (isAbortError(err)) throw err;
    if (shouldFallbackAuth(err)) {
      return mockUpdateCalendarEvent(eventId, payload, getAuthToken(), ApiError);
    }
    toApiError(err);
  }
}

export async function deleteCalendarEvent(eventId, signal) {
  try {
    await http.delete(`/api/v1/calendar/${encodeURIComponent(eventId)}`, { signal });
  } catch (err) {
    if (isAbortError(err)) throw err;
    if (shouldFallbackAuth(err)) {
      mockDeleteCalendarEvent(eventId, getAuthToken(), ApiError);
      return;
    }
    toApiError(err);
  }
}

// Summary Reports (calls live /api/v1/reports/summary* first, falls back cleanly on 404/network error)
export async function getReportSummary(params = {}, signal) {
  try {
    const { data } = await http.get("/api/v1/reports/summary", {
      params: cleanParams(params),
      signal,
    });
    return data;
  } catch (err) {
    if (isAbortError(err)) throw err;
    if (shouldFallbackAuth(err)) return mockGetReportSummary(params);
    toApiError(err);
  }
}

export async function downloadReportSummaryCsv(params = {}, signal) {
  try {
    const res = await http.get("/api/v1/reports/summary.csv", {
      params: cleanParams(params),
      responseType: "blob",
      timeout: 20000,
      signal,
    });
    const cd = res.headers?.["content-disposition"] || "";
    const match = cd.match(/filename="?([^"]+)"?/i);
    const filename = match?.[1] || `satim-summary-${params.scope || "network"}.csv`;
    const url = URL.createObjectURL(res.data);
    const a = Object.assign(document.createElement("a"), { href: url, download: filename });
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    return { filename };
  } catch (err) {
    if (isAbortError(err)) throw err;
    if (shouldFallbackAuth(err)) {
      return mockDownloadReportCsv(params);
    }
    if (err?.response?.data instanceof Blob) {
      try {
        const text = await err.response.data.text();
        err.response.data = JSON.parse(text);
      } catch {
        // ignore JSON parse failure
      }
    }
    toApiError(err);
  }
}

// Email & SMS Contacts + Notification Log
export async function getContacts(signal) {
  try {
    const { data } = await http.get("/api/v1/contacts", { signal });
    return data;
  } catch (err) {
    if (isAbortError(err)) throw err;
    if (shouldFallbackAuth(err)) return mockGetContacts(getAuthToken(), ApiError);
    toApiError(err);
  }
}

export async function createContact(payload, signal) {
  try {
    const { data } = await http.post("/api/v1/contacts", payload, { signal });
    return data;
  } catch (err) {
    if (isAbortError(err)) throw err;
    if (shouldFallbackAuth(err)) return mockCreateContact(payload, getAuthToken(), ApiError);
    toApiError(err);
  }
}

export async function deleteContact(contactId, signal) {
  try {
    await http.delete(`/api/v1/contacts/${encodeURIComponent(contactId)}`, { signal });
  } catch (err) {
    if (isAbortError(err)) throw err;
    if (shouldFallbackAuth(err)) {
      mockDeleteContact(contactId, getAuthToken(), ApiError);
      return;
    }
    toApiError(err);
  }
}

export async function getNotifications(params = {}, signal) {
  try {
    const { data } = await http.get("/api/v1/notifications", {
      params: cleanParams(params),
      signal,
    });
    return data;
  } catch (err) {
    if (isAbortError(err)) throw err;
    if (shouldFallbackAuth(err)) return mockGetNotifications(params, getAuthToken(), ApiError);
    toApiError(err);
  }
}
