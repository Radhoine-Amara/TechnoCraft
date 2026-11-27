import { RotateCcw } from "lucide-react";
import { Select } from "./ui";

const toOptions = (allLabel, list = []) => [
  { value: "", label: allLabel },
  ...list.map((item) => ({ value: item.value, label: item.label })),
];

export default function FilterBar({
  filters,
  onChange,
  onReset,
  filterOptions,
  asOf = "",
  loading = false,
  hideMerchant = false,
}) {
  const set = (key) => (value) => onChange({ ...filters, [key]: value });

  const maxDate =
    asOf && (!filterOptions?.date_max || asOf < filterOptions.date_max)
      ? asOf
      : filterOptions?.date_max;

  const canShowTestPeriod =
    Boolean(filterOptions?.test_start) && (!asOf || asOf >= filterOptions.test_start);

  const periodOptions = [
    { value: "7", label: "Last 7 days" },
    { value: "14", label: "Last 14 days" },
    { value: "30", label: "Last 30 days" },
    ...(canShowTestPeriod ? [{ value: "test", label: `Test period (${filterOptions.test_start}+)` }] : []),
    { value: "all", label: "All available days" },
    { value: "custom", label: "Custom range" },
  ];

  const merchantOptions = [
    { value: "", label: "All merchants" },
    ...(filterOptions?.merchants ?? []).map((m) => ({
      value: m.merchant_id,
      label: m.category ? `${m.merchant_id} · ${m.category}` : m.merchant_id,
    })),
  ];

  const hasCustomFilters =
    filters.period !== "7" ||
    Boolean(filters.channel || filters.category || filters.status || (!hideMerchant && filters.merchant_id));

  const dateInputClass = "rounded-lg border border-line bg-ink-800 px-3 py-2 text-sm text-slate-100";

  return (
    <div className="space-y-3 rounded-xl border border-line bg-ink-900 p-3">
      <div className="flex flex-wrap items-end gap-3">
        <Select label="Period" value={filters.period} onChange={set("period")} options={periodOptions} />

        {filters.period === "custom" && (
          <>
            <label className="flex min-w-36 flex-1 flex-col gap-1 text-xs text-mist">
              From
              <input
                type="date"
                value={filters.customFrom || filterOptions?.date_min || ""}
                min={filterOptions?.date_min || undefined}
                max={filters.customTo && maxDate && filters.customTo < maxDate ? filters.customTo : maxDate || undefined}
                onChange={(e) => set("customFrom")(e.target.value)}
                className={dateInputClass}
              />
            </label>
            <label className="flex min-w-36 flex-1 flex-col gap-1 text-xs text-mist">
              To
              <input
                type="date"
                value={filters.customTo && maxDate && filters.customTo > maxDate ? maxDate : filters.customTo || maxDate || ""}
                min={filters.customFrom || filterOptions?.date_min || undefined}
                max={maxDate || undefined}
                onChange={(e) => set("customTo")(e.target.value)}
                className={dateInputClass}
              />
            </label>
          </>
        )}

        <Select
          label="Payment channel"
          value={filters.channel}
          onChange={set("channel")}
          disabled={loading}
          options={toOptions("All channels", filterOptions?.channels)}
        />
        <Select
          label="Merchant category"
          value={filters.category}
          onChange={set("category")}
          disabled={loading}
          options={toOptions("All categories", filterOptions?.categories)}
        />
        <Select
          label="Status"
          value={filters.status}
          onChange={set("status")}
          disabled={loading}
          options={toOptions("All statuses", filterOptions?.statuses)}
        />
        {!hideMerchant && (
          <Select
            label="Merchant"
            value={filters.merchant_id}
            onChange={set("merchant_id")}
            disabled={loading}
            options={merchantOptions}
          />
        )}

        {onReset && hasCustomFilters && (
          <button
            type="button"
            onClick={onReset}
            className="inline-flex h-[38px] items-center gap-1.5 rounded-lg border border-line bg-ink-800 px-3 text-xs font-medium text-mist hover:bg-ink-700 hover:text-slate-100"
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden />
            Reset
          </button>
        )}
      </div>
    </div>
  );
}
