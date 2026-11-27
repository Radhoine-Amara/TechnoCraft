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
  if (level === "cleared") {
    return { tone: "slate", label: "Back to normal" };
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

export function alertSeenKey(alert) {
  if (!alert || alert.alert_id == null) return "";
  return `${alert.alert_id}:${alert.seq ?? alert.level ?? ""}`;
}

const SEEN_KEYS_STORAGE = "satim_seen_alert_keys";
const LAST_ID_STORAGE = "satim_alerts_last_id";

export function readStoredLastAlertId() {
  try {
    const n = Number(window.sessionStorage.getItem(LAST_ID_STORAGE) || "0");
    return Number.isFinite(n) && n >= 0 ? n : 0;
  } catch {
    return 0;
  }
}

export function writeStoredLastAlertId(id) {
  try {
    window.sessionStorage.setItem(LAST_ID_STORAGE, String(Math.max(0, Number(id) || 0)));
  } catch {
    // ignore storage failures
  }
}

export function readSeenAlertKeys() {
  try {
    const raw = window.sessionStorage.getItem(SEEN_KEYS_STORAGE);
    if (!raw) return new Set();
    const arr = JSON.parse(raw);
    return Array.isArray(arr) ? new Set(arr.map((x) => String(x))) : new Set();
  } catch {
    return new Set();
  }
}

export function addSeenAlertKeys(keys) {
  const current = readSeenAlertKeys();
  for (const key of keys) {
    if (key) current.add(String(key));
  }
  const bounded = Array.from(current).slice(-500);
  try {
    window.sessionStorage.setItem(SEEN_KEYS_STORAGE, JSON.stringify(bounded));
  } catch {
    // ignore storage failures
  }
}

export function resetAlertStorage() {
  try {
    window.sessionStorage.removeItem(SEEN_KEYS_STORAGE);
    window.sessionStorage.removeItem(LAST_ID_STORAGE);
  } catch {
    // ignore storage failures
  }
}
