import { useCallback, useEffect, useState } from "react";
import { getFilterOptions, getHealth, isAbortError } from "./api/client";
import AskSatimDrawer from "./components/AskSatimDrawer";
import Header from "./components/Header";
import CommandCenter from "./pages/CommandCenter";
import MerchantDetail from "./pages/MerchantDetail";
import NetworkExplorer from "./pages/NetworkExplorer";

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
  const [askOpen, setAskOpen] = useState(false);
  const [filters, setFilters] = useState(DEFAULT_FILTERS);
  const [metaTick, setMetaTick] = useState(0);

  const [healthState, setHealthState] = useState({ loading: true, data: null, error: null });
  const [filterState, setFilterState] = useState({ loading: true, data: null, error: null });

  const reloadMeta = useCallback(() => {
    setMetaTick((t) => t + 1);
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

  const openMerchant = useCallback((id) => {
    setMerchantId(id);
    setView("merchant");
    window.scrollTo({ top: 0 });
  }, []);

  const resetFilters = useCallback(() => setFilters(DEFAULT_FILTERS), []);

  return (
    <div className="min-h-screen">
      <Header
        view={view}
        onNavigate={setView}
        askOpen={askOpen}
        onToggleAsk={() => setAskOpen((o) => !o)}
        healthState={healthState}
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
          />
        )}
        {view === "merchant" && (
          <MerchantDetail
            merchantId={merchantId}
            onPick={openMerchant}
            filterState={filterState}
            onRetryMeta={reloadMeta}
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
          />
        )}
      </main>
      <AskSatimDrawer open={askOpen} onClose={() => setAskOpen(false)} health={healthState.data} />
    </div>
  );
}
