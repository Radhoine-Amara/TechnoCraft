import { useCallback, useEffect, useRef, useState } from "react";
import { CalendarClock, RotateCcw } from "lucide-react";
import {
  getCompliance,
  getFilterOptions,
  getHealth,
  getPipelineRuns,
  isAbortError,
  startPipelineRun,
} from "./api/client";
import AskSatimDrawer from "./components/AskSatimDrawer";
import Header from "./components/Header";
import AnomaliesPage from "./pages/AnomaliesPage";
import CommandCenter from "./pages/CommandCenter";
import GovernancePage from "./pages/GovernancePage";
import MerchantDetail from "./pages/MerchantDetail";
import NetworkExplorer from "./pages/NetworkExplorer";
import TransactionsPage from "./pages/TransactionsPage";

const VALID_VIEWS = new Set([
  "command",
  "anomalies",
  "merchant",
  "transactions",
  "explorer",
  "governance",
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

function readUrlState() {
  const sp = new URLSearchParams(window.location.search);
  const rawView = sp.get("view") || "command";
  const view = VALID_VIEWS.has(rawView) ? rawView : "command";
  return {
    view,
    merchantId: sp.get("merchant_id") || "",
    anomalyId: sp.get("anomaly_id") || "",
    asOf: sp.get("as_of") || "",
    filters: {
      period: sp.get("period") || DEFAULT_FILTERS.period,
      channel: sp.get("channel") || "",
      category: sp.get("category") || "",
      status: sp.get("status") || "",
      merchant_id: sp.get("filter_merchant") || "",
      customFrom: sp.get("from") || "",
      customTo: sp.get("to") || "",
    },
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
  const qs = sp.toString();
  return qs ? `?${qs}` : window.location.pathname;
}

export default function App() {
  const [navState, setNavState] = useState(readUrlState);
  const [drilldownQuery, setDrilldownQuery] = useState("");
  const [askOpen, setAskOpen] = useState(false);
  const [metaTick, setMetaTick] = useState(0);
  const [complianceTick, setComplianceTick] = useState(0);
  const [refreshTick, setRefreshTick] = useState(0);

  const isPopNavRef = useRef(false);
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

  // Sync URL query string and support Back/Forward navigation
  useEffect(() => {
    const onPopState = () => {
      isPopNavRef.current = true;
      lastSearchRef.current = window.location.search;
      setNavState(readUrlState());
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
      window.history.pushState(null, "", nextUrl);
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
          setFilterState({ loading: false, data: filtersRes.value, error: null });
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
  }, []);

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

  const drilldownPayments = useCallback((transactionsQuery) => {
    setDrilldownQuery(transactionsQuery);
    setNavState((prev) => ({ ...prev, view: "transactions" }));
    window.scrollTo({ top: 0 });
  }, []);

  const setFilters = useCallback((nextFilters) => {
    setNavState((prev) => ({ ...prev, filters: nextFilters }));
  }, []);

  const resetFilters = useCallback(() => {
    setNavState((prev) => ({ ...prev, filters: DEFAULT_FILTERS }));
  }, []);

  const setAsOf = useCallback((nextAsOf) => {
    setNavState((prev) => ({ ...prev, asOf: nextAsOf }));
  }, []);

  const pipelineRunning =
    pipelineState.isRunning || pipelineState.data?.current?.state === "running";

  const { view, merchantId, anomalyId, asOf, filters } = navState;
  const meta = filterState.data;

  return (
    <div className="min-h-screen">
      <Header
        view={view}
        onNavigate={setView}
        askOpen={askOpen}
        onToggleAsk={() => setAskOpen((o) => !o)}
        healthState={healthState}
        complianceState={{ ...complianceState, retry: reloadCompliance }}
        pipelineRunning={pipelineRunning}
        onStartPipeline={handleStartPipeline}
      />

      <div className="no-print border-b border-line/70 bg-ink-900/70">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-2 text-xs">
          <div className="flex flex-wrap items-center gap-2.5">
            <label className="inline-flex items-center gap-2 text-mist">
              <CalendarClock className="h-3.5 w-3.5 text-brass" aria-hidden />
              <span>View as of</span>
              <input
                type="date"
                value={asOf}
                min={meta?.date_min || undefined}
                max={meta?.date_max || undefined}
                onChange={(e) => setAsOf(e.target.value)}
                aria-label="View as of date"
                className="rounded-md border border-line bg-ink-800 px-2.5 py-1 text-xs text-slate-100"
              />
            </label>
            {!asOf && meta?.date_max && (
              <span className="text-mist">Latest data ({meta.date_max})</span>
            )}
          </div>

          {asOf && (
            <div className="flex flex-wrap items-center gap-2 rounded-lg border border-amber-300/40 bg-amber-400/10 px-3 py-1 text-amber-100">
              <span className="font-semibold">Replaying as of {asOf}</span>
              <span className="hidden text-amber-200/80 sm:inline">
                (Forecasts, Merchant Report, and Operator Actions reflect latest run)
              </span>
              <button
                type="button"
                onClick={() => setAsOf("")}
                className="inline-flex items-center gap-1 rounded border border-amber-300/40 bg-ink-900/70 px-2 py-0.5 text-[11px] font-medium hover:bg-ink-800"
              >
                <RotateCcw className="h-3 w-3" aria-hidden />
                Back to latest
              </button>
            </div>
          )}
        </div>
      </div>

      <main className="mx-auto max-w-7xl px-4 py-5">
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
            asOf={asOf}
            refreshTick={refreshTick}
          />
        )}
        {view === "anomalies" && (
          <AnomaliesPage
            filterState={filterState}
            onRetryMeta={reloadMeta}
            anomalyId={anomalyId}
            onSelectAnomaly={selectAnomaly}
            onOpenMerchant={openMerchant}
            onDrilldownPayments={drilldownPayments}
            asOf={asOf}
            refreshTick={refreshTick}
          />
        )}
        {view === "merchant" && (
          <MerchantDetail
            merchantId={merchantId}
            onPick={openMerchant}
            filterState={filterState}
            onRetryMeta={reloadMeta}
            asOf={asOf}
            refreshTick={refreshTick}
          />
        )}
        {view === "transactions" && (
          <TransactionsPage
            filterState={filterState}
            onRetryMeta={reloadMeta}
            drilldownQuery={drilldownQuery}
            onClearDrilldown={() => setDrilldownQuery("")}
            onOpenMerchant={openMerchant}
            asOf={asOf}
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
            asOf={asOf}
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
      </main>
      <AskSatimDrawer open={askOpen} onClose={() => setAskOpen(false)} health={healthState.data} />
    </div>
  );
}
