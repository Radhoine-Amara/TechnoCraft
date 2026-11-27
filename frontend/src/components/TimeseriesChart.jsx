import { useMemo } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceDot,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ErrorBanner, Panel, Skeleton } from "./ui";
import { fmtDzd, fmtNum, fmtRate, fmtTimestamp } from "../lib/format";

const SERIES_METRICS = {
  tx_count: { label: "Transactions", format: fmtNum },
  amount_sum: { label: "Volume (DZD)", format: fmtDzd },
  reject_rate: { label: "Decline rate", format: fmtRate },
  cancel_rate: { label: "Cancel / refund rate", format: fmtRate },
};

function formatAxisTick(metric, v) {
  if (metric === "reject_rate" || metric === "cancel_rate") {
    return `${(v * 100).toFixed(0)}%`;
  }
  if (Math.abs(v) >= 1e9) return `${(v / 1e9).toFixed(1)}B`;
  if (Math.abs(v) >= 1e6) return `${(v / 1e6).toFixed(1)}M`;
  if (Math.abs(v) >= 1e3) return `${Math.round(v / 1e3)}k`;
  return v;
}

function ChartTooltip({ active, payload, metric }) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload;
  const fmt = SERIES_METRICS[metric]?.format ?? fmtNum;
  return (
    <div className="rounded-lg border border-line bg-canvas px-3 py-2 text-xs shadow-lg">
      <p className="font-semibold text-fg">{fmtTimestamp(row.t)}</p>
      <p className="mt-0.5 text-info-fg">
        Observed: <span className="font-medium text-fg">{row.value == null ? "—" : fmt(row.value)}</span>
      </p>
      {row.baseline != null && (
        <p className="text-warning-fg">
          Expected baseline: <span className="font-medium">{fmt(row.baseline)}</span>
        </p>
      )}
      {row.ci && (
        <p className="text-muted">
          95% normal band: {fmt(row.ci[0])} – {fmt(row.ci[1])}
        </p>
      )}
      {row.anomaly_count > 0 && (
        <p className="mt-1 font-medium text-critical-fg">
          {row.anomaly_count} flagged {row.anomaly_count === 1 ? "merchant-day" : "merchant-days"}
        </p>
      )}
      {row.is_holiday && (
        <p className="mt-0.5 text-info-fg">{row.holiday_name || "Public holiday"}</p>
      )}
      {row.is_weekend && <p className="text-muted">Weekend (Fri/Sat)</p>}
    </div>
  );
}

export default function TimeseriesChart({
  title = "Activity trend",
  data,
  loading,
  error,
  onRetry,
  metric,
  onMetricChange,
  granularity,
  onGranularityChange,
  windowDays = 7,
}) {
  const hourlyAllowed = windowDays <= 14;

  const { rows, holidays, anomalyDots, hasBand } = useMemo(() => {
    const pts = data?.points ?? [];
    const seenHolidays = new Set();
    const holidayMarkers = [];
    const dots = [];
    const mapped = pts.map((p) => ({
      ...p,
      ci: p.lo != null && p.hi != null ? [p.lo, p.hi] : null,
    }));

    for (const p of mapped) {
      const dayKey = p.t.slice(0, 10);
      if (p.is_holiday && !seenHolidays.has(dayKey)) {
        seenHolidays.add(dayKey);
        holidayMarkers.push({ t: p.t, name: p.holiday_name || "Holiday" });
      }
      if (p.anomaly_count > 0 && p.value != null) {
        dots.push({ t: p.t, value: p.value, count: p.anomaly_count });
      }
    }

    const bandPresent = mapped.some((p) => p.ci !== null);
    return { rows: mapped, holidays: holidayMarkers, anomalyDots: dots, hasBand: bandPresent };
  }, [data]);

  const subtitle = hasBand
    ? "Solid line: observed. Dotted line and band: expected baseline with its 95% normal range. Dots: flagged days."
    : "Solid line: observed activity across the selected window.";

  return (
    <Panel
      title={title}
      subtitle={subtitle}
      action={
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex gap-1 rounded-lg bg-surface-2 p-1" role="group" aria-label="Metric">
            {Object.entries(SERIES_METRICS).map(([key, meta]) => (
              <button
                key={key}
                type="button"
                onClick={() => onMetricChange(key)}
                aria-pressed={metric === key}
                className={`rounded-md px-2.5 py-1 text-xs transition-colors ${
                  metric === key ? "bg-surface-3 text-fg" : "text-muted hover:text-fg"
                }`}
              >
                {meta.label}
              </button>
            ))}
          </div>
          <div className="flex gap-1 rounded-lg bg-surface-2 p-1" role="group" aria-label="Granularity">
            <button
              type="button"
              onClick={() => onGranularityChange("day")}
              aria-pressed={granularity === "day"}
              className={`rounded-md px-2.5 py-1 text-xs transition-colors ${
                granularity === "day" ? "bg-surface-3 text-fg" : "text-muted hover:text-fg"
              }`}
            >
              Daily
            </button>
            <button
              type="button"
              disabled={!hourlyAllowed}
              title={hourlyAllowed ? "Hourly series" : "Hourly series are limited to 14 days"}
              onClick={() => onGranularityChange("hour")}
              aria-pressed={granularity === "hour"}
              className={`rounded-md px-2.5 py-1 text-xs transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${
                granularity === "hour" ? "bg-surface-3 text-fg" : "text-muted hover:text-fg"
              }`}
            >
              Hourly
            </button>
          </div>
        </div>
      }
    >
      {error ? (
        <ErrorBanner title="Failed to load timeseries" error={error} onRetry={onRetry} />
      ) : loading || !data ? (
        <Skeleton className="h-72 sm:h-80" />
      ) : rows.length === 0 ? (
        <p className="py-12 text-center text-sm text-muted">No data points for this selection.</p>
      ) : (
        <div className="h-72 sm:h-80">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={rows} margin={{ top: 18, right: 12, left: 0, bottom: 0 }}>
              <CartesianGrid stroke="var(--color-line)" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="t"
                tickFormatter={fmtTimestamp}
                stroke="var(--color-muted)"
                fontSize={11}
                minTickGap={28}
              />
              <YAxis
                stroke="var(--color-muted)"
                fontSize={11}
                width={56}
                tickFormatter={(v) => formatAxisTick(metric, v)}
              />
              <Tooltip content={<ChartTooltip metric={metric} />} />
              {hasBand && (
                <Area
                  dataKey="ci"
                  stroke="none"
                  fill="var(--color-info)"
                  fillOpacity={0.18}
                  isAnimationActive={false}
                  connectNulls={false}
                />
              )}
              {hasBand && (
                <Line
                  dataKey="baseline"
                  stroke="var(--color-info)"
                  strokeWidth={1.75}
                  strokeDasharray="3 4"
                  dot={false}
                  connectNulls={false}
                  isAnimationActive={false}
                />
              )}
              <Line
                dataKey="value"
                stroke="var(--color-series)"
                strokeWidth={2}
                dot={false}
                connectNulls={false}
                isAnimationActive={false}
              />
              {holidays.map((h) => (
                <ReferenceLine
                  key={h.t}
                  x={h.t}
                  stroke="var(--color-muted)"
                  strokeDasharray="4 4"
                  label={{ value: h.name, position: "insideTopRight", fill: "var(--color-muted)", fontSize: 11 }}
                />
              ))}
              {anomalyDots.map((d) => (
                <ReferenceDot
                  key={d.t}
                  x={d.t}
                  y={d.value}
                  r={5}
                  fill="var(--color-critical)"
                  stroke="var(--color-surface)"
                  strokeWidth={2}
                />
              ))}
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      )}
    </Panel>
  );
}
