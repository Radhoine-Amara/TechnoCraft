import {
  Calendar as CalendarIcon,
  ChevronLeft,
  ChevronRight,
  Edit3,
  Lock,
  Plus,
  Trash2,
  User,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  createCalendarEvent,
  deleteCalendarEvent,
  getCalendarEvents,
  isAbortError,
  updateCalendarEvent,
} from "../api/client";
import { Badge, ErrorBanner, Panel, Select, Skeleton } from "../components/ui";
import { useAuth } from "../context/useAuth";
import { categoryNames, daysBetween, fmtDay, fmtIsoDateTime } from "../lib/format";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

const KIND_META = {
  fixed_holiday: { label: "Fixed holiday", tone: "slate" },
  holiday: { label: "Holiday", tone: "amber" },
  event: { label: "Event", tone: "blue" },
};

const EFFECT_META = {
  higher: { label: "Higher volume expected", short: "Higher", tone: "green" },
  lower: { label: "Lower volume expected", short: "Lower", tone: "amber" },
  none: { label: "Neutral effect", short: "None", tone: "slate" },
};

function toIsoDate(date) {
  const y = date.getUTCFullYear();
  const m = String(date.getUTCMonth() + 1).padStart(2, "0");
  const d = String(date.getUTCDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function getMonthCells(year, monthIndex) {
  const firstOfMonth = new Date(Date.UTC(year, monthIndex, 1));
  const lastOfMonth = new Date(Date.UTC(year, monthIndex + 1, 0));
  // Convert JS Sun=0..Sat=6 to Mon=0..Sun=6
  const startDow = (firstOfMonth.getUTCDay() + 6) % 7;
  const gridStart = new Date(Date.UTC(year, monthIndex, 1 - startDow));
  const endDow = (lastOfMonth.getUTCDay() + 6) % 7;
  const gridEnd = new Date(Date.UTC(year, monthIndex + 1, 6 - endDow));

  const cells = [];
  const cursor = new Date(gridStart);
  while (cursor <= gridEnd) {
    const iso = toIsoDate(cursor);
    cells.push({
      iso,
      dayNum: cursor.getUTCDate(),
      inMonth: cursor.getUTCMonth() === monthIndex,
    });
    cursor.setUTCDate(cursor.getUTCDate() + 1);
  }
  return {
    cells,
    from: toIsoDate(gridStart),
    to: toIsoDate(gridEnd),
    monthLabel: firstOfMonth.toLocaleDateString("en-GB", {
      month: "long",
      year: "numeric",
      timeZone: "UTC",
    }),
  };
}

function formatScope(item) {
  if (item.scope === "network") return "Whole network";
  if (item.scope === "category") return `Category: ${item.scope_value || "—"}`;
  if (item.scope === "merchant") return `Merchant: ${item.scope_value || "—"}`;
  return item.scope || "—";
}

function CalendarEntryModal({
  open,
  mode, // "view" | "create" | "edit"
  entry,
  initialStart,
  initialEnd,
  canEditEntry,
  isSupervisor,
  isManager,
  managerCategory,
  categories,
  merchants,
  onClose,
  onSaved,
  onDeleted,
  onSwitchToEdit,
}) {
  const allowedMerchants = useMemo(() => {
    if (!isManager) return merchants;
    return merchants.filter((m) => m.category === managerCategory);
  }, [isManager, managerCategory, merchants]);

  const [name, setName] = useState(entry?.name || "");
  const [kind, setKind] = useState(
    entry?.kind && entry.kind !== "fixed_holiday" ? entry.kind : "event"
  );
  const [startDay, setStartDay] = useState(entry?.start_day || initialStart || "");
  const [endDay, setEndDay] = useState(entry?.end_day || initialEnd || initialStart || "");
  const [scope, setScope] = useState(
    entry?.scope || (isManager ? "category" : "network")
  );
  const [scopeValue, setScopeValue] = useState(
    entry?.scope_value || (isManager ? managerCategory || "" : "")
  );
  const [expectedEffect, setExpectedEffect] = useState(entry?.expected_effect || "higher");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [confirmDelete, setConfirmDelete] = useState(false);

  useEffect(() => {
    if (!open) return;
    const onKey = (e) => {
      if (e.key === "Escape" && !busy) onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, busy, onClose]);

  if (!open) return null;

  const handleScopeChange = (nextScope) => {
    setScope(nextScope);
    if (nextScope === "network") {
      setScopeValue("");
    } else if (nextScope === "category") {
      setScopeValue(isManager ? managerCategory || "" : categories[0] || "");
    } else if (nextScope === "merchant") {
      setScopeValue(allowedMerchants[0]?.merchant_id || "");
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    const payload = {
      name: name.trim(),
      kind: isManager ? "event" : kind,
      start_day: startDay,
      end_day: endDay || startDay,
      scope,
      scope_value: scope === "network" ? null : scopeValue || null,
      expected_effect: expectedEffect,
    };

    if (!payload.name) {
      setError("Enter an event name.");
      return;
    }
    if (!payload.start_day || !payload.end_day || payload.start_day > payload.end_day) {
      setError("Select a valid start and end day.");
      return;
    }
    if (daysBetween(payload.start_day, payload.end_day) > 31) {
      setError("A calendar entry can span at most 31 days.");
      return;
    }
    if (payload.scope !== "network" && !payload.scope_value) {
      setError("Choose a target category or merchant.");
      return;
    }

    setBusy(true);
    try {
      if (mode === "edit" && entry) {
        const updated = await updateCalendarEvent(entry.event_id, payload);
        onSaved(updated);
      } else {
        const created = await createCalendarEvent(payload);
        onSaved(created);
      }
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async () => {
    if (!entry) return;
    setBusy(true);
    setError(null);
    try {
      await deleteCalendarEvent(entry.event_id);
      onDeleted(entry.event_id);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const kindMeta = KIND_META[entry?.kind] || KIND_META.event;
  const effectMeta = EFFECT_META[entry?.expected_effect] || EFFECT_META.none;
  const isFixed = entry?.kind === "fixed_holiday" || entry?.editable === false;

  return (
    <div
      className="no-print fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="calendar-modal-title"
      onClick={() => {
        if (!busy) onClose();
      }}
    >
      <div
        className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-xl border border-line bg-surface p-5 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2">
            <CalendarIcon className="h-4 w-4 text-brand-fg" aria-hidden />
            <h2 id="calendar-modal-title" className="text-base font-semibold text-fg">
              {mode === "view"
                ? entry?.name
                : mode === "edit"
                  ? "Edit calendar entry"
                  : "Add calendar event"}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="rounded-lg p-1.5 text-muted hover:bg-surface-2 hover:text-fg"
            aria-label="Close calendar dialog"
          >
            <X className="h-4 w-4" aria-hidden />
          </button>
        </div>

        {error && <ErrorBanner title="Calendar action failed" error={error} className="mt-3" />}

        {mode === "view" && entry ? (
          <div className="mt-4 space-y-3 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={kindMeta.tone}>
                {isFixed && <Lock className="h-3 w-3" aria-hidden />}
                {kindMeta.label}
              </Badge>
              <Badge tone={effectMeta.tone}>{effectMeta.label}</Badge>
              {isFixed && <Badge tone="slate">Read-only system holiday</Badge>}
            </div>

            <dl className="grid gap-2.5 rounded-lg border border-line bg-canvas/60 p-3 sm:grid-cols-2">
              <div>
                <dt className="text-muted">Dates</dt>
                <dd className="mt-0.5 font-medium text-fg">
                  {entry.start_day === entry.end_day
                    ? fmtDay(entry.start_day)
                    : `${fmtDay(entry.start_day)} – ${fmtDay(entry.end_day)}`}
                </dd>
              </div>
              <div>
                <dt className="text-muted">Scope</dt>
                <dd className="mt-0.5 font-medium text-fg">{formatScope(entry)}</dd>
              </div>
              <div>
                <dt className="text-muted">Created by</dt>
                <dd className="mt-0.5 inline-flex items-center gap-1 font-medium text-fg">
                  <User className="h-3 w-3 text-brand-fg" aria-hidden />
                  {entry.created_by || "system"}
                </dd>
              </div>
              <div>
                <dt className="text-muted">Recorded at</dt>
                <dd className="mt-0.5 text-fg-2">
                  {entry.created_at ? fmtIsoDateTime(entry.created_at) : "—"}
                </dd>
              </div>
            </dl>

            {confirmDelete ? (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-critical/40 bg-critical/10 p-3">
                <span className="text-critical-fg">Delete &ldquo;{entry.name}&rdquo;?</span>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => setConfirmDelete(false)}
                    disabled={busy}
                    className="rounded-lg border border-line bg-surface-2 px-2.5 py-1 text-fg hover:bg-surface-3"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    onClick={handleDelete}
                    disabled={busy}
                    className="rounded-lg bg-critical px-2.5 py-1 font-semibold text-white hover:bg-critical disabled:opacity-50"
                  >
                    {busy ? "Deleting…" : "Confirm delete"}
                  </button>
                </div>
              </div>
            ) : (
              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={onClose}
                  className="rounded-lg border border-line bg-surface-2 px-3 py-1.5 font-medium text-fg hover:bg-surface-3"
                >
                  Close
                </button>
                {canEditEntry && (
                  <>
                    <button
                      type="button"
                      onClick={() => setConfirmDelete(true)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-critical/40 bg-critical/10 px-3 py-1.5 font-medium text-critical-fg hover:bg-critical/20"
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden />
                      Delete
                    </button>
                    <button
                      type="button"
                      onClick={onSwitchToEdit}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-brand px-3 py-1.5 font-semibold text-on-brand hover:brightness-110"
                    >
                      <Edit3 className="h-3.5 w-3.5" aria-hidden />
                      Edit
                    </button>
                  </>
                )}
              </div>
            )}
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="mt-4 space-y-3 text-xs">
            <div>
              <label htmlFor="cal-name" className="block text-muted">
                Name
              </label>
              <input
                id="cal-name"
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                disabled={busy}
                placeholder="e.g. Eid al-Fitr or Telecom Promo"
                className="mt-1 w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-fg placeholder:text-subtle"
              />
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="cal-start" className="block text-muted">
                  Start day
                </label>
                <input
                  id="cal-start"
                  type="date"
                  required
                  value={startDay}
                  onChange={(e) => {
                    setStartDay(e.target.value);
                    if (!endDay || e.target.value > endDay) setEndDay(e.target.value);
                  }}
                  disabled={busy}
                  className="mt-1 w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-fg"
                />
              </div>
              <div>
                <label htmlFor="cal-end" className="block text-muted">
                  End day
                </label>
                <input
                  id="cal-end"
                  type="date"
                  required
                  min={startDay || undefined}
                  value={endDay}
                  onChange={(e) => setEndDay(e.target.value)}
                  disabled={busy}
                  className="mt-1 w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-fg"
                />
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <Select
                label="Entry type"
                value={isManager ? "event" : kind}
                disabled={busy || isManager}
                onChange={setKind}
                options={
                  isSupervisor
                    ? [
                        { value: "event", label: "Business event" },
                        { value: "holiday", label: "Moving holiday (Eid, etc.)" },
                      ]
                    : [{ value: "event", label: "Business event" }]
                }
              />

              <Select
                label="Expected traffic effect"
                value={expectedEffect}
                disabled={busy}
                onChange={setExpectedEffect}
                options={[
                  { value: "higher", label: "Higher volume" },
                  { value: "lower", label: "Lower volume" },
                  { value: "none", label: "Neutral / informational" },
                ]}
              />
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <Select
                label="Scope"
                value={scope}
                disabled={busy}
                onChange={handleScopeChange}
                options={
                  isSupervisor
                    ? [
                        { value: "network", label: "Whole network" },
                        { value: "category", label: "Merchant category" },
                        { value: "merchant", label: "Single merchant" },
                      ]
                    : [
                        { value: "category", label: `My category (${managerCategory})` },
                        { value: "merchant", label: "Merchant in my category" },
                      ]
                }
              />

              {scope === "category" && (
                <Select
                  label="Category"
                  value={isManager ? managerCategory || "" : scopeValue}
                  disabled={busy || isManager}
                  onChange={setScopeValue}
                  options={
                    isManager
                      ? [{ value: managerCategory || "", label: managerCategory || "—" }]
                      : categories.map((c) => ({ value: c, label: c }))
                  }
                />
              )}

              {scope === "merchant" && (
                <Select
                  label="Merchant"
                  value={scopeValue}
                  disabled={busy}
                  onChange={setScopeValue}
                  options={
                    allowedMerchants.length > 0
                      ? allowedMerchants.map((m) => ({
                          value: m.merchant_id,
                          label: m.category ? `${m.merchant_id} · ${m.category}` : m.merchant_id,
                        }))
                      : [{ value: "", label: "No merchants available" }]
                  }
                />
              )}
            </div>

            {isManager && (
              <p className="text-[11px] text-muted">
                Manager permissions: events only, scoped to {managerCategory} or a merchant in{" "}
                {managerCategory}.
              </p>
            )}

            <div className="flex items-center justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={onClose}
                disabled={busy}
                className="rounded-lg border border-line bg-surface-2 px-3 py-1.5 font-medium text-fg hover:bg-surface-3"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={busy}
                className="rounded-lg bg-brand px-3.5 py-1.5 font-semibold text-on-brand hover:brightness-110 disabled:opacity-60"
              >
                {busy ? "Saving…" : mode === "edit" ? "Save changes" : "Create entry"}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}

export default function CalendarPage({ filterState, onRetryMeta }) {
  const { user, category: managerCategory, isSupervisor, isManager } = useAuth();
  const canCreate = isSupervisor || isManager;

  // The data ends before today, so the calendar opens on, and highlights, the last day of data.
  const [fallbackIso] = useState(() => toIsoDate(new Date()));
  const latestIso = filterState?.data?.date_max || fallbackIso;
  const todayIso = latestIso;
  const [cursorMonth, setCursorMonth] = useState(null); // null: follow the latest data day
  const monthOf = (iso) => ({ year: Number(iso.slice(0, 4)), month: Number(iso.slice(5, 7)) - 1 });
  const shownMonth = cursorMonth || monthOf(latestIso);
  const [reloadTick, setReloadTick] = useState(0);
  const [res, setRes] = useState({ key: "", items: [], error: null });

  const [rangeMode, setRangeMode] = useState(false);
  const [rangeStart, setRangeStart] = useState("");
  const [modalState, setModalState] = useState({
    open: false,
    mode: "view",
    entry: null,
    initialStart: "",
    initialEnd: "",
    instanceKey: 0,
  });

  const meta = filterState?.data;
  const categories = useMemo(() => categoryNames(meta?.categories), [meta]);
  const merchants = useMemo(() => meta?.merchants || [], [meta]);
  const merchantCategoryMap = useMemo(
    () => new Map(merchants.map((m) => [m.merchant_id, m.category])),
    [merchants]
  );

  const grid = useMemo(
    () => getMonthCells(shownMonth.year, shownMonth.month),
    [shownMonth.year, shownMonth.month]
  );
  const reqKey = `${grid.from}|${grid.to}|${reloadTick}`;

  useEffect(() => {
    const controller = new AbortController();
    getCalendarEvents({ from: grid.from, to: grid.to }, controller.signal)
      .then((data) => {
        setRes({ key: reqKey, items: data?.items || [], error: null });
      })
      .catch((err) => {
        if (!isAbortError(err)) {
          setRes({ key: reqKey, items: [], error: err });
        }
      });
    return () => controller.abort();
  }, [grid.from, grid.to, reqKey]);

  const loading = res.key !== reqKey && !res.error;
  const items = res.items;

  const canEditEntry = useCallback(
    (item) => {
      if (!item || item.kind === "fixed_holiday" || item.editable === false) return false;
      if (isSupervisor) return true;
      if (isManager && item.kind === "event") {
        if (item.scope === "category") return item.scope_value === managerCategory;
        if (item.scope === "merchant") {
          const cat = merchantCategoryMap.get(item.scope_value);
          return !cat || cat === managerCategory;
        }
      }
      return false;
    },
    [isSupervisor, isManager, managerCategory, merchantCategoryMap]
  );

  const stepMonth = (delta) => {
    setCursorMonth((prev) => {
      const base = prev || monthOf(latestIso);
      const d = new Date(Date.UTC(base.year, base.month + delta, 1));
      return { year: d.getUTCFullYear(), month: d.getUTCMonth() };
    });
  };

  const jumpToday = () => setCursorMonth(null);

  const openCreateModal = (start, end) => {
    if (!canCreate) return;
    setModalState((prev) => ({
      open: true,
      mode: "create",
      entry: null,
      initialStart: start,
      initialEnd: end || start,
      instanceKey: prev.instanceKey + 1,
    }));
  };

  const openEntryModal = (entry) => {
    setModalState((prev) => ({
      open: true,
      mode: "view",
      entry,
      initialStart: entry.start_day,
      initialEnd: entry.end_day,
      instanceKey: prev.instanceKey + 1,
    }));
  };

  const handleDayClick = (iso) => {
    if (!canCreate) return;
    if (!rangeMode) {
      openCreateModal(iso, iso);
      return;
    }
    if (!rangeStart) {
      setRangeStart(iso);
      return;
    }
    const [a, b] = rangeStart <= iso ? [rangeStart, iso] : [iso, rangeStart];
    setRangeStart("");
    setRangeMode(false);
    openCreateModal(a, b);
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-fg">Holidays & Business Calendar</h1>
          <p className="mt-0.5 text-xs text-muted">
            Known holidays and scheduled events used to annotate anomaly and incident attribution.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!user ? (
            <span className="rounded-lg border border-line/70 bg-surface px-3 py-1.5 text-xs text-muted">
              Read-only view (sign in as Manager or Supervisor to edit)
            </span>
          ) : (
            <>
              <button
                type="button"
                onClick={() => {
                  setRangeMode((v) => !v);
                  setRangeStart("");
                }}
                className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                  rangeMode
                    ? "border-brand bg-brand/15 text-brand-fg"
                    : "border-line bg-surface-2 text-fg hover:bg-surface-3"
                }`}
              >
                {rangeMode
                  ? rangeStart
                    ? `Pick end day (from ${rangeStart})`
                    : "Pick start day…"
                  : "Select day range"}
              </button>
              <button
                type="button"
                onClick={() => openCreateModal(todayIso, todayIso)}
                className="inline-flex items-center gap-1.5 rounded-lg bg-brand px-3 py-1.5 text-xs font-semibold text-on-brand hover:brightness-110"
              >
                <Plus className="h-3.5 w-3.5" aria-hidden />
                Add event
              </button>
            </>
          )}
        </div>
      </div>

      {res.error && (
        <ErrorBanner
          title="Failed to load calendar"
          error={res.error}
          onRetry={() => {
            onRetryMeta?.();
            setReloadTick((t) => t + 1);
          }}
        />
      )}

      <Panel
        title={grid.monthLabel}
        subtitle={
          canCreate
            ? "Click any day cell to add an event, or click an existing badge to inspect/edit."
            : "Click any holiday or event badge to view scope, expected effect, and author."
        }
        action={
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => stepMonth(-1)}
              className="rounded-lg border border-line bg-surface-2 p-1.5 text-fg hover:bg-surface-3"
              aria-label="Previous month"
            >
              <ChevronLeft className="h-4 w-4" aria-hidden />
            </button>
            <button
              type="button"
              onClick={jumpToday}
              className="rounded-lg border border-line bg-surface-2 px-2.5 py-1 text-xs font-medium text-fg hover:bg-surface-3"
            >
              Latest data
            </button>
            <button
              type="button"
              onClick={() => stepMonth(1)}
              className="rounded-lg border border-line bg-surface-2 p-1.5 text-fg hover:bg-surface-3"
              aria-label="Next month"
            >
              <ChevronRight className="h-4 w-4" aria-hidden />
            </button>
          </div>
        }
      >
        <div className="mb-3 flex flex-wrap items-center gap-2 text-[11px]">
          <Badge tone="slate">
            <Lock className="h-3 w-3" aria-hidden /> Fixed holiday
          </Badge>
          <Badge tone="amber">Moving holiday (Supervisor)</Badge>
          <Badge tone="blue">Business event</Badge>
        </div>

        {loading ? (
          <Skeleton className="h-96" />
        ) : (
          <div className="overflow-x-auto">
            <div className="min-w-[680px]">
              <div className="grid grid-cols-7 border-b border-line pb-2 text-center text-xs font-medium text-muted">
                {WEEKDAYS.map((d) => (
                  <div key={d}>{d}</div>
                ))}
              </div>
              <div className="grid grid-cols-7 gap-px bg-line/60 border border-line/60 rounded-b-lg overflow-hidden">
                {grid.cells.map((cell) => {
                  const dayEvents = items.filter(
                    (it) => it.start_day <= cell.iso && cell.iso <= it.end_day
                  );
                  const isToday = cell.iso === todayIso;
                  const isRangeStart = rangeStart === cell.iso;
                  return (
                    <div
                      key={cell.iso}
                      onClick={() => {
                        if (canCreate) handleDayClick(cell.iso);
                      }}
                      className={`min-h-24 p-2 transition ${
                        cell.inMonth ? "bg-surface" : "bg-canvas/75 text-subtle"
                      } ${canCreate ? "cursor-pointer hover:bg-surface-2/70" : ""} ${
                        isRangeStart ? "ring-2 ring-inset ring-brand" : ""
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span
                          className={`inline-flex h-6 w-6 items-center justify-center rounded-full text-xs font-medium ${
                            isToday
                              ? "bg-brand font-bold text-on-brand"
                              : cell.inMonth
                                ? "text-fg"
                                : "text-subtle"
                          }`}
                        >
                          {cell.dayNum}
                        </span>
                      </div>

                      <div className="mt-1.5 space-y-1">
                        {dayEvents.map((ev) => {
                          const km = KIND_META[ev.kind] || KIND_META.event;
                          const pillClass =
                            km.tone === "amber"
                              ? "border-warning/40 bg-warning/15 text-warning-fg"
                              : km.tone === "blue"
                                ? "border-info/40 bg-info/15 text-info-fg"
                                : "border-neutral/40 bg-neutral/15 text-fg";
                          return (
                            <button
                              key={ev.event_id}
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                openEntryModal(ev);
                              }}
                              title={`${ev.name} (${formatScope(ev)} · by ${ev.created_by || "system"})`}
                              className={`flex w-full items-center gap-1 truncate rounded border px-1.5 py-0.5 text-left text-[11px] font-medium hover:brightness-110 ${pillClass}`}
                            >
                              {ev.kind === "fixed_holiday" && (
                                <Lock className="h-2.5 w-2.5 shrink-0" aria-hidden />
                              )}
                              <span className="truncate">{ev.name}</span>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        )}
      </Panel>

      {/* Month entries summary list */}
      <Panel
        title="Scheduled entries in view"
        subtitle={
          items.length > 0
            ? `${items.length} calendar ${items.length === 1 ? "entry" : "entries"} overlapping this grid`
            : "No holidays or events scheduled in this month."
        }
      >
        {loading ? (
          <Skeleton className="h-28" />
        ) : items.length === 0 ? (
          <p className="py-4 text-center text-xs text-muted">No holidays or events in this view.</p>
        ) : (
          <div className="divide-y divide-line/70">
            {items.map((ev) => {
              const km = KIND_META[ev.kind] || KIND_META.event;
              const eff = EFFECT_META[ev.expected_effect] || EFFECT_META.none;
              return (
                <button
                  key={ev.event_id}
                  type="button"
                  onClick={() => openEntryModal(ev)}
                  className="flex w-full flex-wrap items-center justify-between gap-3 py-2.5 text-left text-xs hover:bg-surface-2/40"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-fg">{ev.name}</span>
                      <Badge tone={km.tone}>{km.label}</Badge>
                      <Badge tone={eff.tone}>{eff.short}</Badge>
                    </div>
                    <p className="text-muted">
                      {ev.start_day === ev.end_day
                        ? fmtDay(ev.start_day)
                        : `${fmtDay(ev.start_day)} – ${fmtDay(ev.end_day)}`}{" "}
                      · {formatScope(ev)} · Created by{" "}
                      <span className="text-fg">{ev.created_by || "system"}</span>
                    </p>
                  </div>
                  <span className="text-brand-fg">Details →</span>
                </button>
              );
            })}
          </div>
        )}
      </Panel>

      <CalendarEntryModal
        key={modalState.instanceKey}
        open={modalState.open}
        mode={modalState.mode}
        entry={modalState.entry}
        initialStart={modalState.initialStart}
        initialEnd={modalState.initialEnd}
        canEditEntry={canEditEntry(modalState.entry)}
        isSupervisor={isSupervisor}
        isManager={isManager}
        managerCategory={managerCategory}
        categories={categories}
        merchants={merchants}
        onClose={() => setModalState((prev) => ({ ...prev, open: false }))}
        onSwitchToEdit={() => setModalState((prev) => ({ ...prev, mode: "edit" }))}
        onSaved={() => {
          setModalState((prev) => ({ ...prev, open: false }));
          setReloadTick((t) => t + 1);
        }}
        onDeleted={() => {
          setModalState((prev) => ({ ...prev, open: false }));
          setReloadTick((t) => t + 1);
        }}
      />
    </div>
  );
}
