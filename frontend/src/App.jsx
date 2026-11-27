import { useCallback, useEffect, useState } from "react";
import {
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

const DEFAULT_FILTERS = {
  period: "7",
  channel: "",
  category: "",
  status: "",
  merchant_id: "",
  customFrom: "",
  customTo: "",
};

export default function App() {
  const [view, setView] = useState("command");
  const [merchantId, setMerchantId] = useState("");
  const [anomalyId, setAnomalyId] = useState("");
  const [drilldownQuery, setDrilldownQuery] = useState("");
  const [askOpen, setAskOpen] = useState(false);
  const [filters, setFilters] = useState(DEFAULT_FILTERS);
  const [metaTick, setMetaTick] = useState(0);
  const [refreshTick, setRefreshTick] = useState(0);

  const [healthState, setHealthState] = useState({ loading: true, data: null, error: null });
  const [filterState, setFilterState] = useState({ loading: true, data: null, error: null });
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

  const refreshPipeline = useCallback(() => {
    setPipelineState((prev) => ({ ...prev, runsTick: prev.runsTick + 1 }));
  }, []);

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
        // Already running: enter polling mode so the UI tracks completion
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

  const openMerchant = useCallback((id) => {
    setMerchantId(id);
    setView("merchant");
    window.scrollTo({ top: 0 });
  }, []);

  const openAnomaly = useCallback((id) => {
    setAnomalyId(id);
    setView("anomalies");
    window.scrollTo({ top: 0 });
  }, []);

  const drilldownPayments = useCallback((transactionsQuery) => {
    setDrilldownQuery(transactionsQuery);
    setView("transactions");
    window.scrollTo({ top: 0 });
  }, []);

  const resetFilters = useCallback(() => setFilters(DEFAULT_FILTERS), []);

  const pipelineRunning =
    pipelineState.isRunning || pipelineState.data?.current?.state === "running";

  return (
    <div className="min-h-screen">
      <Header
        view={view}
        onNavigate={setView}
        askOpen={askOpen}
        onToggleAsk={() => setAskOpen((o) => !o)}
        healthState={healthState}
        pipelineRunning={pipelineRunning}
        onStartPipeline={handleStartPipeline}
      />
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
            refreshTick={refreshTick}
          />
        )}
        {view === "anomalies" && (
          <AnomaliesPage
            filterState={filterState}
            onRetryMeta={reloadMeta}
            initialAnomalyId={anomalyId}
            onClearInitialAnomaly={() => setAnomalyId("")}
            onOpenMerchant={openMerchant}
            onDrilldownPayments={drilldownPayments}
            refreshTick={refreshTick}
          />
        )}
        {view === "merchant" && (
          <MerchantDetail
            merchantId={merchantId}
            onPick={openMerchant}
            filterState={filterState}
            onRetryMeta={reloadMeta}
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
