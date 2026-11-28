import { Suspense, lazy, useCallback, useEffect, useRef, useState } from "react";
import { CalendarClock, RotateCcw } from "lucide-react";
import {
  getAlerts,
  getCompliance,
  getFilterOptions,
  getHealth,
  getLiveStatus,
  getPipelineRuns,
  isAbortError,
  parseTransactionsQuery,
  startPipelineRun,
} from "./api/client";
import AlertDetailModal from "./components/AlertDetailModal";
import AlertToastStack from "./components/AlertToastStack";
import AskSatimDrawer from "./components/AskSatimDrawer";
import Header from "./components/Header";
import Sidebar from "./components/Sidebar";
import SignInModal from "./components/SignInModal";
import { Skeleton } from "./components/ui";
import { useAuth } from "./context/useAuth";
import {
  addSeenAlertKeys,
  alertSeenKey,
  readSeenAlertKeys,
  readStoredLastAlertId,
  resetAlertStorage,
  writeStoredLastAlertId,
} from "./lib/alerts";
import { isAsOfInRange, isValidIsoDate } from "./lib/format";
import { useSidebar } from "./lib/sidebar";

const CommandCenter = lazy(() => import("./pages/CommandCenter"));
const LivePage = lazy(() => import("./pages/LivePage"));
const CalendarPage = lazy(() => import("./pages/CalendarPage"));
const AnomaliesPage = lazy(() => import("./pages/AnomaliesPage"));
const MerchantDetail = lazy(() => import("./pages/MerchantDetail"));
const TransactionsPage = lazy(() => import("./pages/TransactionsPage"));
const NetworkExplorer = lazy(() => import("./pages/NetworkExplorer"));
const GovernancePage = lazy(() => import("./pages/GovernancePage"));
const ReportsPage = lazy(() => import("./pages/ReportsPage"));
const NotificationsPage = lazy(() => import("./pages/NotificationsPage"));

function PageFallback() {
  return (
    <div className="space-y-4" aria-busy="true" aria-label="Loading view">
      <Skeleton className="h-24" />
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Skeleton className="h-24" />
        <Skeleton className="h-24" />
        <Skeleton className="h-24" />
        <Skeleton className="h-24" />
      </div>
      <Skeleton className="h-72" />
    </div>
  );
}

const VALID_VIEWS = new Set([
  "command",
  "live",
  "calendar",
  "anomalies",
  "merchant",
  "transactions",
  "explorer",
  "governance",
  "reports",
  "notifications",
]);

const DEFAULT_FILTERS = {
  period: "7",
  channel: "",
  category: "",
  status: "",
  merchant_id: "",
  customFrom: "",
  customTo: "",
};

const DEFAULT_MERCHANT_FILTERS = {
  period: "14",
  channel: "",
  status: "",
};

const DEFAULT_ANOMALY_FILTERS = {
  period: "",
  customFrom: "",
  customTo: "",
  category: "",
  merchantId: "",
  criticality: "",
  signal: "",
  minScore: "",
  sort: "day",
  order: "desc",
  page: 1,
};

const DEFAULT_TX_FILTERS = {
  period: "all_dates",
  customFrom: "",
  customTo: "",
  channel: "",
  category: "",
  status: "",
  merchantId: "",
  hour: "",
  sort: "ts",
  order: "desc",
  page: 1,
  drilldown: false,
  sourceAnomalyId: "",
};

const ANOMALY_SORTS = new Set(["day", "merchant_id", "anomaly_score"]);
const TX_SORTS = new Set(["ts", "amount", "merchant_id"]);
const ORDERS = new Set(["asc", "desc"]);
const COMPARE_MODES = new Set(["", "merchants", "periods"]);
const COMPARE_SCOPES = new Set(["network", "category", "merchant"]);

const DEFAULT_COMPARE = {
  mode: "",
  merchants: [],
  scope: "network",
  value: "",
  fromA: "",
  toA: "",
  fromB: "",
  toB: "",
};

function safePage(raw) {
  const n = parseInt(raw || "1", 10);
  return Number.isFinite(n) && n >= 1 ? n : 1;
}

function readUrlState() {
  const sp = new URLSearchParams(window.location.search);
  const rawView = sp.get("view") || "command";
  const view = VALID_VIEWS.has(rawView) ? rawView : "command";
  const rawAsOf = sp.get("as_of") || "";
  const asOf = isValidIsoDate(rawAsOf) ? rawAsOf : "";

  const aSort = sp.get("a_sort") || DEFAULT_ANOMALY_FILTERS.sort;
  const aOrder = sp.get("a_order") || DEFAULT_ANOMALY_FILTERS.order;
  const txSort = sp.get("tx_sort") || DEFAULT_TX_FILTERS.sort;
  const txOrder = sp.get("tx_order") || DEFAULT_TX_FILTERS.order;

  return {
    view,
    merchantId: sp.get("merchant_id") || "",
    anomalyId: sp.get("anomaly_id") || "",
    asOf,
    filters: {
      period: sp.get("period") || DEFAULT_FILTERS.period,
      channel: sp.get("channel") || "",
      category: sp.get("category") || "",
      status: sp.get("status") || "",
      merchant_id: sp.get("filter_merchant") || "",
      customFrom: sp.get("from") || "",
      customTo: sp.get("to") || "",
    },
    merchantFilters: {
      period: sp.get("m_period") || DEFAULT_MERCHANT_FILTERS.period,
      channel: sp.get("m_channel") || "",
      status: sp.get("m_status") || "",
    },
    anomalyFilters: {
      period: sp.get("a_period") || DEFAULT_ANOMALY_FILTERS.period,
      customFrom: sp.get("a_from") || "",
      customTo: sp.get("a_to") || "",
      category: sp.get("a_category") || "",
      merchantId: sp.get("a_merchant") || "",
      criticality: sp.get("a_criticality") || "",
      signal: sp.get("a_signal") || "",
      minScore: sp.get("a_min_score") || "",
      sort: ANOMALY_SORTS.has(aSort) ? aSort : DEFAULT_ANOMALY_FILTERS.sort,
      order: ORDERS.has(aOrder) ? aOrder : DEFAULT_ANOMALY_FILTERS.order,
      page: safePage(sp.get("a_page")),
    },
    txFilters: {
      period: sp.get("tx_period") || DEFAULT_TX_FILTERS.period,
      customFrom: sp.get("tx_from") || "",
      customTo: sp.get("tx_to") || "",
      channel: sp.get("tx_channel") || "",
      category: sp.get("tx_category") || "",
      status: sp.get("tx_status") || "",
      merchantId: sp.get("tx_merchant") || "",
      hour: sp.get("tx_hour") || "",
      sort: TX_SORTS.has(txSort) ? txSort : DEFAULT_TX_FILTERS.sort,
      order: ORDERS.has(txOrder) ? txOrder : DEFAULT_TX_FILTERS.order,
      page: safePage(sp.get("tx_page")),
      drilldown: sp.get("tx_drilldown") === "1",
      sourceAnomalyId: sp.get("tx_source_anomaly") || "",
    },
    compare: (() => {
      const rawMerchants = sp.get("compare") || "";
      const merchants = Array.from(
        new Set(
          rawMerchants
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean)
        )
      ).slice(0, 3);
      const rawFromA = sp.get("from_a") || "";
      const rawToA = sp.get("to_a") || "";
      const rawFromB = sp.get("from_b") || "";
      const rawToB = sp.get("to_b") || "";
      const fromA = isValidIsoDate(rawFromA) ? rawFromA : "";
      const toA = isValidIsoDate(rawToA) ? rawToA : "";
      const fromB = isValidIsoDate(rawFromB) ? rawFromB : "";
      const toB = isValidIsoDate(rawToB) ? rawToB : "";
      const rawMode = sp.get("compare_mode") || "";
      let mode = COMPARE_MODES.has(rawMode) ? rawMode : "";
      if (!mode && merchants.length > 0) mode = "merchants";
      if (!mode && (fromA || toA || fromB || toB)) mode = "periods";
      const rawScope = sp.get("compare_scope") || "network";
      const scope = COMPARE_SCOPES.has(rawScope) ? rawScope : "network";
      return {
        mode,
        merchants,
        scope,
        value: scope === "network" ? "" : sp.get("compare_value") || "",
        fromA,
        toA,
        fromB,
        toB,
      };
    })(),
  };
}

function buildUrlSearch(state) {
  const sp = new URLSearchParams();
  if (state.view && state.view !== "command") sp.set("view", state.view);
  if (state.merchantId) sp.set("merchant_id", state.merchantId);
  if (state.anomalyId) sp.set("anomaly_id", state.anomalyId);
  if (state.asOf) sp.set("as_of", state.asOf);

  const f = state.filters;
  if (f.period && f.period !== DEFAULT_FILTERS.period) sp.set("period", f.period);
  if (f.period === "custom") {
    if (f.customFrom) sp.set("from", f.customFrom);
    if (f.customTo) sp.set("to", f.customTo);
  }
  if (f.channel) sp.set("channel", f.channel);
  if (f.category) sp.set("category", f.category);
  if (f.status) sp.set("status", f.status);
  if (f.merchant_id) sp.set("filter_merchant", f.merchant_id);

  const mf = state.merchantFilters;
  if (mf.period && mf.period !== DEFAULT_MERCHANT_FILTERS.period) sp.set("m_period", mf.period);
  if (mf.channel) sp.set("m_channel", mf.channel);
  if (mf.status) sp.set("m_status", mf.status);

  const af = state.anomalyFilters;
  if (af.period) sp.set("a_period", af.period);
  if (af.period === "custom") {
    if (af.customFrom) sp.set("a_from", af.customFrom);
    if (af.customTo) sp.set("a_to", af.customTo);
  }
  if (af.category) sp.set("a_category", af.category);
  if (af.merchantId) sp.set("a_merchant", af.merchantId);
  if (af.criticality) sp.set("a_criticality", af.criticality);
  if (af.signal) sp.set("a_signal", af.signal);
  if (af.minScore) sp.set("a_min_score", af.minScore);
  if (af.sort && af.sort !== DEFAULT_ANOMALY_FILTERS.sort) sp.set("a_sort", af.sort);
  if (af.order && af.order !== DEFAULT_ANOMALY_FILTERS.order) sp.set("a_order", af.order);
  if (af.page > 1) sp.set("a_page", String(af.page));

  const tf = state.txFilters;
  if (tf.period && tf.period !== DEFAULT_TX_FILTERS.period) sp.set("tx_period", tf.period);
  if (tf.period === "custom") {
    if (tf.customFrom) sp.set("tx_from", tf.customFrom);
    if (tf.customTo) sp.set("tx_to", tf.customTo);
  }
  if (tf.channel) sp.set("tx_channel", tf.channel);
  if (tf.category) sp.set("tx_category", tf.category);
  if (tf.status) sp.set("tx_status", tf.status);
  if (tf.merchantId) sp.set("tx_merchant", tf.merchantId);
  if (tf.hour !== "") sp.set("tx_hour", tf.hour);
  if (tf.sort && tf.sort !== DEFAULT_TX_FILTERS.sort) sp.set("tx_sort", tf.sort);
  if (tf.order && tf.order !== DEFAULT_TX_FILTERS.order) sp.set("tx_order", tf.order);
  if (tf.page > 1) sp.set("tx_page", String(tf.page));
  if (tf.drilldown) sp.set("tx_drilldown", "1");
  if (tf.sourceAnomalyId) sp.set("tx_source_anomaly", tf.sourceAnomalyId);

  const cmp = state.compare || DEFAULT_COMPARE;
  if (cmp.mode === "merchants") {
    sp.set("compare_mode", "merchants");
    if (cmp.merchants?.length > 0) sp.set("compare", cmp.merchants.join(","));
  } else if (cmp.mode === "periods") {
    sp.set("compare_mode", "periods");
    if (cmp.scope && cmp.scope !== "network") sp.set("compare_scope", cmp.scope);
    if (cmp.scope !== "network" && cmp.value) sp.set("compare_value", cmp.value);
    if (cmp.fromA) sp.set("from_a", cmp.fromA);
    if (cmp.toA) sp.set("to_a", cmp.toA);
    if (cmp.fromB) sp.set("from_b", cmp.fromB);
    if (cmp.toB) sp.set("to_b", cmp.toB);
  }

  const qs = sp.toString();
  return qs ? `?${qs}` : window.location.pathname;
}

export default function App() {
  const { user, isSupervisor, openSignIn } = useAuth();
  const [navState, setNavState] = useState(readUrlState);
  const [askOpen, setAskOpen] = useState(false);
  const sidebar = useSidebar();
  const [metaTick, setMetaTick] = useState(0);
  const [complianceTick, setComplianceTick] = useState(0);
  const [refreshTick, setRefreshTick] = useState(0);
  const [liveTick, setLiveTick] = useState(0);
  const [openAlertsCount, setOpenAlertsCount] = useState(0);
  const [alertToasts, setAlertToasts] = useState([]);
  const [selectedAlert, setSelectedAlert] = useState(null);
  const [baselineReady, setBaselineReady] = useState(false);
  const [tabVisible, setTabVisible] = useState(
    () => typeof document === "undefined" || document.visibilityState !== "hidden"
  );

  const lastAlertIdRef = useRef(readStoredLastAlertId());
  const isPopNavRef = useRef(false);
  const replaceUrlRef = useRef(false);
  const lastSearchRef = useRef(window.location.search);

  const [healthState, setHealthState] = useState({ loading: true, data: null, error: null });
  const [filterState, setFilterState] = useState({ loading: true, data: null, error: null });
  const [complianceState, setComplianceState] = useState({ loading: true, data: null, error: null });
  const [pipelineState, setPipelineState] = useState({
    loading: true,
    data: null,
    error: null,
    startError: null,
    isRunning: false,
    runsTick: 0,
  });

  const reloadMeta = useCallback(() => {
    setMetaTick((t) => t + 1);
  }, []);

  const reloadCompliance = useCallback(() => {
    setComplianceTick((t) => t + 1);
  }, []);

  const refreshPipeline = useCallback(() => {
    setPipelineState((prev) => ({ ...prev, runsTick: prev.runsTick + 1 }));
  }, []);

  // Track browser tab visibility for global alert polling
  useEffect(() => {
    const onVisibility = () => {
      setTabVisible(document.visibilityState !== "hidden");
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, []);

  // Baseline alert initialization on mount (never shows old alerts as pop-ups on load/reload)
  useEffect(() => {
    const controller = new AbortController();
    Promise.allSettled([
      getAlerts({ since_id: 0, status: "all", page_size: 200 }, controller.signal),
      getLiveStatus(controller.signal),
    ]).then(([alertsRes, statusRes]) => {
      if (controller.signal.aborted) return;
      if (alertsRes.status === "fulfilled") {
        const items = alertsRes.value?.items || [];
        addSeenAlertKeys(items.map(alertSeenKey).filter(Boolean));
        const serverLastId = Number(alertsRes.value?.last_id) || 0;
        const baselineLastId = serverLastId === 0 ? 0 : Math.max(lastAlertIdRef.current, serverLastId);
        lastAlertIdRef.current = baselineLastId;
        writeStoredLastAlertId(baselineLastId);
      }
      if (statusRes.status === "fulfilled") {
        setOpenAlertsCount(statusRes.value?.open_alerts ?? 0);
      }
      setBaselineReady(true);
    });
    return () => controller.abort();
  }, []);

  // Global 3-second alert poller across every screen (pauses when tab is hidden)
  useEffect(() => {
    if (!baselineReady || !tabVisible) return undefined;
    const controller = new AbortController();

    const pollAlerts = async () => {
      try {
        const res = await getAlerts(
          { since_id: lastAlertIdRef.current, status: "all", page_size: 50 },
          controller.signal
        );
        if (controller.signal.aborted) return;
        const items = res?.items || [];
        const serverLastId = Number(res?.last_id) || 0;

        if (serverLastId < lastAlertIdRef.current && items.length === 0) {
          resetAlertStorage();
          lastAlertIdRef.current = serverLastId;
          writeStoredLastAlertId(serverLastId);
          setOpenAlertsCount(0);
          return;
        }

        const seen = readSeenAlertKeys();
        const unseen = items.filter((item) => {
          const key = alertSeenKey(item);
          return key && !seen.has(key);
        });

        const nextLastId = Math.max(lastAlertIdRef.current, serverLastId);
        if (nextLastId !== lastAlertIdRef.current) {
          lastAlertIdRef.current = nextLastId;
          writeStoredLastAlertId(nextLastId);
        }

        if (unseen.length > 0) {
          addSeenAlertKeys(unseen.map(alertSeenKey).filter(Boolean));
          // Do not pop up `cleared`; still allow upgrades of an existing alert_id to pop up cleanly.
          const toastable = unseen.filter((item) => item.level !== "cleared");
          if (toastable.length > 0) {
            setAlertToasts((prev) => {
              const incomingById = new Map(toastable.map((a) => [String(a.alert_id), a]));
              const retained = prev.filter((a) => !incomingById.has(String(a.alert_id)));
              return [...toastable, ...retained];
            });
          }
          getLiveStatus(controller.signal)
            .then((st) => {
              if (!controller.signal.aborted && typeof st?.open_alerts === "number") {
                setOpenAlertsCount(st.open_alerts);
              }
            })
            .catch(() => {});
        }
      } catch (err) {
        if (!isAbortError(err)) {
          // keep quiet on transient background alert polls
        }
      }
    };

    const timer = setInterval(pollAlerts, 3000);
    return () => {
      controller.abort();
      clearInterval(timer);
    };
  }, [baselineReady, tabVisible]);

  const handleStatusSync = useCallback((status) => {
    if (status && typeof status.open_alerts === "number") {
      setOpenAlertsCount(status.open_alerts);
    }
  }, []);

  const handleAlertAcked = useCallback((alertId) => {
    setSelectedAlert((prev) =>
      prev && String(prev.alert_id) === String(alertId) ? { ...prev, acked: true } : prev
    );
    setAlertToasts((prev) => prev.filter((a) => String(a.alert_id) !== String(alertId)));
    setOpenAlertsCount((c) => Math.max(0, c - 1));
    setLiveTick((t) => t + 1);
  }, []);

  const handleLiveReset = useCallback(() => {
    resetAlertStorage();
    lastAlertIdRef.current = 0;
    setAlertToasts([]);
    setSelectedAlert(null);
    setOpenAlertsCount(0);
  }, []);

  // Sanitize malformed ?as_of= (e.g., ?as_of=abc) on initial render without pushing history
  useEffect(() => {
    const rawAsOf = new URLSearchParams(window.location.search).get("as_of");
    if (rawAsOf && !isValidIsoDate(rawAsOf)) {
      const cleanUrl = buildUrlSearch(navState);
      const cleanSearch = cleanUrl.startsWith("?") ? cleanUrl : "";
      lastSearchRef.current = cleanSearch;
      window.history.replaceState(null, "", cleanUrl);
    }
    // Only on initial mount
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Sync URL query string and support Back/Forward navigation
  useEffect(() => {
    const onPopState = () => {
      isPopNavRef.current = true;
      lastSearchRef.current = window.location.search;
      const next = readUrlState();
      setNavState(next);
      const rawAsOf = new URLSearchParams(window.location.search).get("as_of");
      if (rawAsOf && !isValidIsoDate(rawAsOf)) {
        const cleanUrl = buildUrlSearch(next);
        lastSearchRef.current = cleanUrl.startsWith("?") ? cleanUrl : "";
        window.history.replaceState(null, "", cleanUrl);
      }
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  useEffect(() => {
    if (isPopNavRef.current) {
      isPopNavRef.current = false;
      return;
    }
    const nextUrl = buildUrlSearch(navState);
    const nextSearch = nextUrl.startsWith("?") ? nextUrl : "";
    if (nextSearch !== lastSearchRef.current) {
      lastSearchRef.current = nextSearch;
      if (replaceUrlRef.current) {
        replaceUrlRef.current = false;
        window.history.replaceState(null, "", nextUrl);
      } else {
        window.history.pushState(null, "", nextUrl);
      }
    } else {
      replaceUrlRef.current = false;
    }
  }, [navState]);

  useEffect(() => {
    const controller = new AbortController();
    Promise.allSettled([getHealth(controller.signal), getFilterOptions(controller.signal)]).then(
      ([healthRes, filtersRes]) => {
        if (controller.signal.aborted) return;

        if (healthRes.status === "fulfilled") {
          setHealthState({ loading: false, data: healthRes.value, error: null });
        } else if (!isAbortError(healthRes.reason)) {
          setHealthState({ loading: false, data: null, error: healthRes.reason });
        }

        if (filtersRes.status === "fulfilled") {
          const meta = filtersRes.value;
          setFilterState({ loading: false, data: meta, error: null });
          // F3: strip out-of-range ?as_of= as soon as date_min..date_max is known
          setNavState((prev) => {
            if (!prev.asOf || isAsOfInRange(prev.asOf, meta)) return prev;
            replaceUrlRef.current = true;
            return { ...prev, asOf: "" };
          });
        } else if (!isAbortError(filtersRes.reason)) {
          setFilterState({ loading: false, data: null, error: filtersRes.reason });
        }
      }
    );
    return () => controller.abort();
  }, [metaTick]);

  useEffect(() => {
    const controller = new AbortController();
    getCompliance(controller.signal)
      .then((data) => setComplianceState({ loading: false, data, error: null }))
      .catch((err) => {
        if (!isAbortError(err)) setComplianceState({ loading: false, data: null, error: err });
      });
    return () => controller.abort();
  }, [complianceTick, metaTick]);

  // Initial pipeline runs fetch
  useEffect(() => {
    const controller = new AbortController();
    getPipelineRuns(controller.signal)
      .then((data) => {
        const running = data?.current?.state === "running";
        setPipelineState((prev) => ({
          ...prev,
          loading: false,
          data,
          error: null,
          isRunning: running,
        }));
      })
      .catch((err) => {
        if (!isAbortError(err)) {
          setPipelineState((prev) => ({ ...prev, loading: false, error: err }));
        }
      });
    return () => controller.abort();
  }, [pipelineState.runsTick]);

  // Poll GET /pipeline/runs while state === "running" until succeeded or failed
  useEffect(() => {
    if (!pipelineState.isRunning) return;
    let active = true;
    const controller = new AbortController();

    const timer = setInterval(async () => {
      try {
        const data = await getPipelineRuns(controller.signal);
        if (!active) return;
        const state = data?.current?.state;
        if (state === "succeeded" || state === "failed") {
          setPipelineState((prev) => ({
            ...prev,
            data,
            error: null,
            isRunning: false,
          }));
          if (state === "succeeded") {
            setMetaTick((t) => t + 1);
            setRefreshTick((t) => t + 1);
          }
        } else {
          setPipelineState((prev) => ({ ...prev, data, error: null }));
        }
      } catch (err) {
        if (!isAbortError(err) && active) {
          setPipelineState((prev) => ({ ...prev, error: err, isRunning: false }));
        }
      }
    }, 2000);

    return () => {
      active = false;
      controller.abort();
      clearInterval(timer);
    };
  }, [pipelineState.isRunning]);

  const handleStartPipeline = useCallback(async () => {
    if (!isSupervisor) {
      openSignIn("Supervisor sign-in required to trigger a pipeline run.");
      return;
    }
    setPipelineState((prev) => ({ ...prev, startError: null }));
    try {
      const runState = await startPipelineRun();
      setPipelineState((prev) => ({
        ...prev,
        isRunning: runState?.state === "running" || true,
        data: prev.data ? { ...prev.data, current: runState } : prev.data,
        startError: null,
      }));
    } catch (err) {
      if (err?.status === 409) {
        setPipelineState((prev) => ({
          ...prev,
          isRunning: true,
          startError: err,
        }));
      } else {
        setPipelineState((prev) => ({ ...prev, startError: err }));
      }
    }
  }, [isSupervisor, openSignIn]);

  const setView = useCallback((view) => {
    setNavState((prev) => ({ ...prev, view }));
  }, []);

  const openMerchant = useCallback((id) => {
    setNavState((prev) => ({ ...prev, merchantId: id, view: "merchant" }));
    window.scrollTo({ top: 0 });
  }, []);

  const openAnomaly = useCallback((id) => {
    setNavState((prev) => ({ ...prev, anomalyId: id, view: "anomalies" }));
    window.scrollTo({ top: 0 });
  }, []);

  const selectAnomaly = useCallback((id) => {
    setNavState((prev) => ({ ...prev, anomalyId: id }));
  }, []);

  // F1: persist all drill-down payment filters in the URL query string
  const drilldownPayments = useCallback((transactionsQuery, sourceAnomalyId = "") => {
    const parsed = parseTransactionsQuery(transactionsQuery);
    const hasDates = Boolean(parsed.from || parsed.to);
    setNavState((prev) => ({
      ...prev,
      view: "transactions",
      txFilters: {
        ...DEFAULT_TX_FILTERS,
        period: hasDates ? "custom" : "all_dates",
        customFrom: parsed.from || "",
        customTo: parsed.to || "",
        channel: parsed.channel || "",
        category: parsed.category || "",
        status: parsed.status || "",
        merchantId: parsed.merchant_id || "",
        hour: parsed.hour || "",
        drilldown: true,
        sourceAnomalyId: sourceAnomalyId || "",
      },
    }));
    window.scrollTo({ top: 0 });
  }, []);

  const setFilters = useCallback((nextFilters) => {
    setNavState((prev) => ({ ...prev, filters: nextFilters }));
  }, []);

  const resetFilters = useCallback(() => {
    setNavState((prev) => ({ ...prev, filters: DEFAULT_FILTERS }));
  }, []);

  const setMerchantFilters = useCallback((updater) => {
    setNavState((prev) => ({
      ...prev,
      merchantFilters: typeof updater === "function" ? updater(prev.merchantFilters) : updater,
    }));
  }, []);

  const setAnomalyFilters = useCallback((updater, { replace = false } = {}) => {
    if (replace) replaceUrlRef.current = true;
    setNavState((prev) => ({
      ...prev,
      anomalyFilters: typeof updater === "function" ? updater(prev.anomalyFilters) : updater,
    }));
  }, []);

  const setTxFilters = useCallback((updater, { replace = false } = {}) => {
    if (replace) replaceUrlRef.current = true;
    setNavState((prev) => ({
      ...prev,
      txFilters: typeof updater === "function" ? updater(prev.txFilters) : updater,
    }));
  }, []);

  const clearTxDrilldown = useCallback(() => {
    setNavState((prev) => ({ ...prev, txFilters: DEFAULT_TX_FILTERS }));
  }, []);

  const setCompare = useCallback((updater, { replace = false } = {}) => {
    if (replace) replaceUrlRef.current = true;
    setNavState((prev) => ({
      ...prev,
      compare: typeof updater === "function" ? updater(prev.compare) : updater,
    }));
  }, []);

  const clearCompare = useCallback(() => {
    setNavState((prev) => ({ ...prev, compare: DEFAULT_COMPARE }));
  }, []);

  const meta = filterState.data;

  const setAsOf = useCallback(
    (nextAsOf) => {
      if (!nextAsOf) {
        setNavState((prev) => ({ ...prev, asOf: "" }));
        return;
      }
      if (!isValidIsoDate(nextAsOf) || (meta && !isAsOfInRange(nextAsOf, meta))) {
        replaceUrlRef.current = true;
        setNavState((prev) => ({ ...prev, asOf: "" }));
        return;
      }
      setNavState((prev) => ({ ...prev, asOf: nextAsOf }));
    },
    [meta]
  );

  const pipelineRunning =
    pipelineState.isRunning || pipelineState.data?.current?.state === "running";

  const {
    view,
    merchantId,
    anomalyId,
    asOf,
    filters,
    merchantFilters,
    anomalyFilters,
    txFilters,
    compare,
  } = navState;
  const asOfPending = Boolean(asOf) && filterState.loading && !filterState.error;
  const effectiveAsOf = meta && asOf && isAsOfInRange(asOf, meta) ? asOf : "";

  return (
    <div className="min-h-screen">
      <Header
        askOpen={askOpen}
        onToggleAsk={() => setAskOpen((o) => !o)}
        sidebarOpen={sidebar.open}
        onToggleSidebar={sidebar.toggle}
      />

      <div className="flex">
        <Sidebar
          open={sidebar.open}
          onClose={sidebar.close}
          view={view}
          onNavigate={setView}
          healthState={healthState}
          complianceState={{ ...complianceState, retry: reloadCompliance }}
          pipelineRunning={pipelineRunning}
          onStartPipeline={handleStartPipeline}
          openAlertsCount={openAlertsCount}
        />

        <div className="min-w-0 flex-1">
          {view !== "live" && view !== "calendar" && view !== "reports" && view !== "notifications" && (
            <div className="no-print border-b border-line/70 bg-surface/70">
            <div className="mx-auto flex max-w-screen-2xl flex-wrap items-center justify-between gap-3 px-4 py-2 text-xs sm:px-6">
              <div className="flex flex-wrap items-center gap-2.5">
                <label className="inline-flex items-center gap-2 text-muted">
                  <CalendarClock className="h-3.5 w-3.5 text-brand-fg" aria-hidden />
                  <span>View as of</span>
                  <input
                    type="date"
                    value={effectiveAsOf}
                    min={meta?.date_min || undefined}
                    max={meta?.date_max || undefined}
                    onChange={(e) => setAsOf(e.target.value)}
                    aria-label="View as of date"
                    className="rounded-md border border-line bg-surface-2 px-2.5 py-1 text-xs text-fg"
                  />
                </label>
                {!effectiveAsOf && meta?.date_max && (
                  <span className="text-muted">Latest data ({meta.date_max})</span>
                )}
              </div>

              {effectiveAsOf && (
                <div className="flex flex-wrap items-center gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-1 text-warning-fg">
                  <span className="font-semibold">Replaying as of {effectiveAsOf}</span>
                  <span className="hidden text-warning-fg/80 sm:inline">
                    (Forecasts, Merchant Report, and Operator Actions reflect latest run)
                  </span>
                  <button
                    type="button"
                    onClick={() => setAsOf("")}
                    className="inline-flex items-center gap-1 rounded border border-warning/40 bg-surface/70 px-2 py-0.5 text-[11px] font-medium hover:bg-surface-2"
                  >
                    <RotateCcw className="h-3 w-3" aria-hidden />
                    Back to latest
                  </button>
                </div>
              )}
            </div>
          </div>
          )}

          <main className="mx-auto max-w-screen-2xl px-4 py-5 sm:px-6">
            <Suspense fallback={<PageFallback />}>
              {view === "live" && (
                <LivePage
                  liveTick={liveTick}
                  onSelectAlert={setSelectedAlert}
                  onStatusSync={handleStatusSync}
                  onLiveReset={handleLiveReset}
                  onOpenMerchant={openMerchant}
                />
              )}
              {view === "calendar" && <CalendarPage filterState={filterState} onRetryMeta={reloadMeta} />}
              {view === "command" && (
                <CommandCenter
                  filters={filters}
                  onFiltersChange={setFilters}
                  onResetFilters={resetFilters}
                  filterState={filterState}
                  onRetryMeta={reloadMeta}
                  onOpenMerchant={openMerchant}
                  onOpenExplorer={() => setView("explorer")}
                  onOpenAnomaly={openAnomaly}
                  asOf={effectiveAsOf}
                  asOfPending={asOfPending}
                  refreshTick={refreshTick}
                />
              )}
              {view === "anomalies" && (
                <AnomaliesPage
                  filterState={filterState}
                  onRetryMeta={reloadMeta}
                  anomalyId={anomalyId}
                  onSelectAnomaly={selectAnomaly}
                  anomalyFilters={anomalyFilters}
                  onAnomalyFiltersChange={setAnomalyFilters}
                  onOpenMerchant={openMerchant}
                  onDrilldownPayments={drilldownPayments}
                  asOf={effectiveAsOf}
                  asOfPending={asOfPending}
                  refreshTick={refreshTick}
                />
              )}
              {view === "merchant" && (
                <MerchantDetail
                  merchantId={merchantId}
                  onPick={openMerchant}
                  merchantFilters={merchantFilters}
                  onMerchantFiltersChange={setMerchantFilters}
                  filterState={filterState}
                  onRetryMeta={reloadMeta}
                  asOf={effectiveAsOf}
                  asOfPending={asOfPending}
                  refreshTick={refreshTick}
                />
              )}
              {view === "transactions" && (
                <TransactionsPage
                  filterState={filterState}
                  onRetryMeta={reloadMeta}
                  txFilters={txFilters}
                  onTxFiltersChange={setTxFilters}
                  onClearDrilldown={clearTxDrilldown}
                  onOpenMerchant={openMerchant}
                  asOf={effectiveAsOf}
                  asOfPending={asOfPending}
                  refreshTick={refreshTick}
                />
              )}
              {view === "explorer" && (
                <NetworkExplorer
                  filters={filters}
                  onFiltersChange={setFilters}
                  onResetFilters={resetFilters}
                  filterState={filterState}
                  onRetryMeta={reloadMeta}
                  onOpenMerchant={openMerchant}
                  compare={compare}
                  onCompareChange={setCompare}
                  onClearCompare={clearCompare}
                  asOf={effectiveAsOf}
                  asOfPending={asOfPending}
                  refreshTick={refreshTick}
                />
              )}
              {view === "governance" && (
                <GovernancePage
                  pipelineState={pipelineState}
                  onStartPipeline={handleStartPipeline}
                  onRefreshPipeline={refreshPipeline}
                  refreshTick={refreshTick}
                />
              )}
              {view === "reports" && (
                <ReportsPage
                  key={user?.username || "operator"}
                  filterState={filterState}
                  onRetryMeta={reloadMeta}
                />
              )}
              {view === "notifications" && (
                <NotificationsPage key={user?.username || "operator"} filterState={filterState} />
              )}
            </Suspense>
          </main>
        </div>
      </div>
      <AskSatimDrawer open={askOpen} onClose={() => setAskOpen(false)} health={healthState.data} />
      <AlertToastStack
        toasts={alertToasts.slice(0, 3)}
        overflowCount={Math.max(0, alertToasts.length - 3)}
        onSelectAlert={(alert) => {
          setSelectedAlert(alert);
          setAlertToasts((prev) => prev.filter((a) => String(a.alert_id) !== String(alert.alert_id)));
        }}
        onDismissToast={(alertId) =>
          setAlertToasts((prev) => prev.filter((a) => String(a.alert_id) !== String(alertId)))
        }
        onOpenLive={() => setView("live")}
      />
      <AlertDetailModal
        alert={selectedAlert}
        onClose={() => setSelectedAlert(null)}
        onAcked={handleAlertAcked}
        onOpenMerchant={openMerchant}
      />
      <SignInModal />
    </div>
  );
}
