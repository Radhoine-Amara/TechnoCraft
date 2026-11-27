import { useMemo } from "react";
import { Info } from "lucide-react";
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
import { Badge, ErrorBanner, Panel, Skeleton } from "./ui";
import { fmtDay, fmtNum } from "../lib/format";

const FALLBACK_REASONS = {
  short_history: "Insufficient history for Holt-Winters; using seasonal baseline.",
  constant_series: "Constant activity series; using seasonal baseline.",
  fit_failed: "Seasonal smoothing fit did not converge; using seasonal baseline.",
};

function formatTick(v) {
  if (Math.abs(v) >= 1e6) return `${(v / 1e6).toFixed(1)}M`;
  if (Math.abs(v) >= 1e3) return `${Math.round(v / 1e3)}k`;
  return v;
}

function ForecastTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload;
  return (
    <div className="rounded-lg border border-line bg-canvas px-3 py-2 text-xs shadow-lg">
      <p className="font-semibold text-fg">
        {fmtDay(row.day)}
        {row.isForecast ? " · 7-day outlook" : " · Observed"}
      </p>
      {row.observed != null && (
        <p className="mt-0.5 text-info-fg">
          Observed: <span className="font-medium text-fg">{fmtNum(row.observed)} txns</span>
        </p>
      )}
      {row.isForecast && row.yhat != null && (
        <>
          <p className="mt-0.5 text-warning-fg">
            Forecast: <span className="font-medium text-fg">{fmtNum(row.yhat)} txns</span>
          </p>
          {row.range && (
            <p className="text-muted">
              90% range: {fmtNum(row.range[0])} – {fmtNum(row.range[1])} txns
            </p>
          )}
        </>
      )}
      {row.is_anomaly && <p className="mt-1 font-medium text-critical-fg">Flagged day</p>}
      {row.is_holiday && <p className="mt-0.5 text-info-fg">{row.holiday_name || "Public holiday"}</p>}
    </div>
  );
}

export default function ForecastChart({
  title = "7-day transaction outlook",
  data,
  loading,
  error,
  onRetry,
  isReplay = false,
}) {
  const { rows, holidays, anomalyDots } = useMemo(() => {
    const history = data?.history ?? [];
    const forecast = data?.forecast ?? [];
    if (!history.length && !forecast.length) {
      return { rows: [], holidays: [], anomalyDots: [] };
    }

    const mapped = history.map((h, idx) => {
      const isBridge = idx === history.length - 1 && forecast.length > 0;
      return {
        day: h.day,
        observed: h.value,
        yhat: isBridge ? h.value : null,
        range: isBridge ? [h.value, h.value] : null,
        isForecast: false,
        is_anomaly: h.is_anomaly,
        is_holiday: h.is_holiday,
        holiday_name: null,
      };
    });

    for (const f of forecast) {
      mapped.push({
        day: f.day,
        observed: null,
        yhat: f.yhat,
        range: f.lo != null && f.hi != null ? [f.lo, f.hi] : null,
        isForecast: true,
        is_anomaly: false,
        is_holiday: f.is_holiday,
        holiday_name: f.holiday_name,
      });
    }

    const holidayMarkers = mapped
      .filter((r) => r.is_holiday)
      .map((r) => ({ day: r.day, label: r.holiday_name || "Holiday" }));

    const dots = mapped
      .filter((r) => r.is_anomaly && r.observed != null)
      .map((r) => ({ day: r.day, value: r.observed }));

    return { rows: mapped, holidays: holidayMarkers, anomalyDots: dots };
  }, [data]);

  const intervalPct = Math.round((data?.interval_level ?? 0.9) * 100);
  const modelLabel = data?.model === "holt_winters" ? "Holt-Winters" : "Seasonal naive";

  return (
    <Panel
      title={title}
      subtitle={`Solid line: observed history. Dashed line: 7-day outlook with shaded ${intervalPct}% range.`}
      action={
        <div className="flex flex-wrap items-center gap-1.5">
          {isReplay && <Badge tone="amber">Latest run (not replayed)</Badge>}
          {data && (
            <>
              <Badge tone={data.model === "holt_winters" ? "blue" : "slate"}>{modelLabel}</Badge>
              <Badge tone="slate">{intervalPct}% range</Badge>
            </>
          )}
        </div>
      }
    >
      {error ? (
        <ErrorBanner title="Failed to load 7-day outlook" error={error} onRetry={onRetry} />
      ) : loading || !data ? (
        <Skeleton className="h-72" />
      ) : rows.length === 0 ? (
        <p className="py-12 text-center text-sm text-muted">No outlook data available yet.</p>
      ) : (
        <div className="space-y-3">
          {data.model === "seasonal_naive" && data.fallback_reason && (
            <p className="flex items-center gap-1.5 rounded-lg border border-line/70 bg-canvas/60 px-3 py-2 text-xs text-muted">
              <Info className="h-3.5 w-3.5 shrink-0 text-warning-fg" aria-hidden />
              <span>
                Fallback reason ({data.fallback_reason}):{" "}
                {FALLBACK_REASONS[data.fallback_reason] || data.fallback_reason}
              </span>
            </p>
          )}
          <div className="h-64 sm:h-72">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={rows} margin={{ top: 18, right: 12, left: 0, bottom: 0 }}>
                <CartesianGrid stroke="var(--color-line)" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="day" tickFormatter={fmtDay} stroke="var(--color-muted)" fontSize={11} minTickGap={24} />
                <YAxis stroke="var(--color-muted)" fontSize={11} width={52} tickFormatter={formatTick} />
                <Tooltip content={<ForecastTooltip />} />
                <Area
                  name={`${intervalPct}% range`}
                  dataKey="range"
                  stroke="none"
                  fill="var(--color-info)"
                  fillOpacity={0.18}
                  isAnimationActive={false}
                  connectNulls={false}
                />
                <Line
                  name="Observed"
                  dataKey="observed"
                  stroke="var(--color-series)"
                  strokeWidth={2}
                  dot={false}
                  connectNulls={false}
                  isAnimationActive={false}
                />
                <Line
                  name="7-day forecast"
                  dataKey="yhat"
                  stroke="var(--color-info)"
                  strokeWidth={2}
                  strokeDasharray="4 4"
                  dot={false}
                  connectNulls={false}
                  isAnimationActive={false}
                />
                {holidays.map((h) => (
                  <ReferenceLine
                    key={h.day}
                    x={h.day}
                    stroke="var(--color-muted)"
                    strokeDasharray="4 4"
                    label={{ value: h.label, position: "insideTopRight", fill: "var(--color-muted)", fontSize: 11 }}
                  />
                ))}
                {anomalyDots.map((d) => (
                  <ReferenceDot
                    key={d.day}
                    x={d.day}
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
        </div>
      )}
    </Panel>
  );
}
