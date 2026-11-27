import { CRITICALITY_TONES } from "./format";

export function alertLevelMeta(alert) {
  const level = alert?.level;
  if (level === "confirmed") {
    return { tone: "red", label: "Confirmed" };
  }
  if (level === "early_warning") {
    return { tone: "amber", label: "Early warning" };
  }
  if (level === "day_result") {
    return {
      tone: CRITICALITY_TONES[alert?.criticality] || "slate",
      label: "Day result",
    };
  }
  return {
    tone: CRITICALITY_TONES[alert?.criticality] || "slate",
    label: level || "Alert",
  };
}

export function merchantLiveStateMeta(state) {
  if (state === "confirmed") return { tone: "red", label: "Confirmed" };
  if (state === "warning") return { tone: "amber", label: "Warning" };
  return { tone: "green", label: "Normal" };
}

const SEEN_IDS_KEY = "satim_seen_alert_ids";
const LAST_ID_KEY = "satim_alerts_last_id";

export function readStoredLastAlertId() {
  try {
    const n = Number(window.sessionStorage.getItem(LAST_ID_KEY) || "0");
    return Number.isFinite(n) && n >= 0 ? n : 0;
  } catch {
    return 0;
  }
}

export function writeStoredLastAlertId(id) {
  try {
    window.sessionStorage.setItem(LAST_ID_KEY, String(Math.max(0, Number(id) || 0)));
  } catch {
    // ignore storage failures
  }
}

export function readSeenAlertIds() {
  try {
    const raw = window.sessionStorage.getItem(SEEN_IDS_KEY);
    if (!raw) return new Set();
    const arr = JSON.parse(raw);
    return Array.isArray(arr) ? new Set(arr.map((x) => String(x))) : new Set();
  } catch {
    return new Set();
  }
}

export function addSeenAlertIds(ids) {
  const current = readSeenAlertIds();
  for (const id of ids) {
    if (id != null) current.add(String(id));
  }
  const bounded = Array.from(current).slice(-500);
  try {
    window.sessionStorage.setItem(SEEN_IDS_KEY, JSON.stringify(bounded));
  } catch {
    // ignore storage failures
  }
}

export function resetAlertStorage() {
  try {
    window.sessionStorage.removeItem(SEEN_IDS_KEY);
    window.sessionStorage.removeItem(LAST_ID_KEY);
  } catch {
    // ignore storage failures
  }
}
