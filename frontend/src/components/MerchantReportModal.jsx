import { useCallback, useEffect, useState } from "react";
import { Printer, X } from "lucide-react";
import { getMerchantBrief, isAbortError } from "../api/client";
import ExplainedByBadges from "./ExplainedByBadges";
import { Badge, ErrorBanner, Skeleton } from "./ui";
import { fmtDay, fmtDzd, fmtIsoDateTime, fmtNum, fmtRate } from "../lib/format";

const SECTION_ORDER = ["overview", "anomalies", "incidents", "outlook", "notes"];

export default function MerchantReportModal({ merchantId, open, onClose, isReplay = false }) {
  const [reloadTick, setReloadTick] = useState(0);
  const [briefRes, setBriefRes] = useState({ key: "", data: null, error: null });

  const reqKey = open && merchantId ? `${merchantId}|${reloadTick}` : "";

  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && open && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  useEffect(() => {
    if (!open || !merchantId) return;
    const controller = new AbortController();
    getMerchantBrief(merchantId, controller.signal)
      .then((data) => setBriefRes({ key: reqKey, data, error: null }))
      .catch((err) => {
        if (!isAbortError(err)) setBriefRes({ key: reqKey, data: null, error: err });
      });
    return () => controller.abort();
  }, [open, merchantId, reqKey]);

  const handlePrint = useCallback(() => {
    window.print();
  }, []);

  if (!open) return null;

  const loading = briefRes.key !== reqKey;
  const brief = briefRes.data;
  const orderedSections = brief?.sections
    ? [...brief.sections].sort(
        (a, b) => SECTION_ORDER.indexOf(a.id) - SECTION_ORDER.indexOf(b.id)
      )
    : [];

  return (
    <div className="fixed inset-0 z-50 overflow-y-auto bg-black/75 p-4 sm:p-6 print:static print:overflow-visible print:bg-white print:p-0">
      <div
        id="printable-merchant-report"
        role="dialog"
        aria-label={`Merchant report for ${merchantId}`}
        className="mx-auto max-w-4xl rounded-xl border border-line bg-white text-slate-900 shadow-2xl print:max-w-none print:rounded-none print:border-0 print:shadow-none"
      >
        <div className="no-print flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-slate-50 px-6 py-4 rounded-t-xl">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-base font-semibold text-slate-900">
              Merchant Operational Report · {merchantId}
            </h2>
            {isReplay && <Badge tone="amber">Latest run (not replayed)</Badge>}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={loading || Boolean(briefRes.error) || !brief}
              onClick={handlePrint}
              className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-40"
            >
              <Printer className="h-4 w-4" aria-hidden />
              Save as PDF / Print
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close report"
              className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200 hover:text-slate-900"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        <div className="space-y-6 p-6 sm:p-8 print:p-0">
          {briefRes.error ? (
            <div className="no-print">
              <ErrorBanner
                title="Failed to load merchant brief"
                error={briefRes.error}
                onRetry={() => setReloadTick((t) => t + 1)}
              />
            </div>
          ) : loading || !brief ? (
            <div className="space-y-4">
              <Skeleton className="h-20 bg-slate-200" />
              <Skeleton className="h-40 bg-slate-200" />
              <Skeleton className="h-40 bg-slate-200" />
            </div>
          ) : (
            <>
              <header className="border-b border-slate-300 pb-4">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                      SATIM Payment Anomaly Intelligence — Bank Brief
                    </p>
                    <h1 className="mt-1 text-2xl font-bold text-slate-950">
                      {brief.merchant_id}
                      {brief.category ? ` · ${brief.category}` : ""}
                    </h1>
                  </div>
                  <div className="text-right text-xs text-slate-600">
                    <p>
                      Window: {fmtDay(brief.window.start)} – {fmtDay(brief.window.end)}
                    </p>
                    <p>Generated: {fmtIsoDateTime(brief.generated_at)}</p>
                  </div>
                </div>

                <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                    <dt className="text-xs text-slate-500">Transactions</dt>
                    <dd className="mt-0.5 text-lg font-bold text-slate-900">
                      {fmtNum(brief.kpis.tx_count)}
                    </dd>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                    <dt className="text-xs text-slate-500">Accepted volume</dt>
                    <dd className="mt-0.5 text-lg font-bold text-slate-900">
                      {fmtDzd(brief.kpis.amount_sum)}
                    </dd>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                    <dt className="text-xs text-slate-500">Approval rate</dt>
                    <dd className="mt-0.5 text-lg font-bold text-slate-900">
                      {fmtRate(brief.kpis.approval_rate)}
                    </dd>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                    <dt className="text-xs text-slate-500">Decline rate</dt>
                    <dd className="mt-0.5 text-lg font-bold text-slate-900">
                      {fmtRate(brief.kpis.reject_rate)}
                    </dd>
                  </div>
                </dl>
              </header>

              {orderedSections.length === 0 ? (
                <p className="text-sm text-slate-600">No brief sections available.</p>
              ) : (
                <div className="space-y-5">
                  {orderedSections.map((section) => (
                    <section key={section.id} className="print-avoid-break space-y-2">
                      <h2 className="border-b border-slate-200 pb-1 text-base font-semibold text-slate-900">
                        {section.title}
                      </h2>
                      {section.items?.length > 0 ? (
                        <ul className="list-disc space-y-1 pl-5 text-sm leading-relaxed text-slate-700">
                          {section.items.map((item, idx) => (
                            <li key={idx}>{item}</li>
                          ))}
                        </ul>
                      ) : (
                        <p className="text-sm text-slate-500">No items recorded in this section.</p>
                      )}
                    </section>
                  ))}
                </div>
              )}

              {brief.evidence?.length > 0 && (
                <section className="print-avoid-break space-y-2">
                  <h2 className="border-b border-slate-200 pb-1 text-base font-semibold text-slate-900">
                    Supporting evidence ({brief.evidence.length})
                  </h2>
                  <div className="space-y-2">
                    {brief.evidence.map((ev) => (
                      <div
                        key={ev.anomaly_id}
                        className="print-avoid-break rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-800"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 font-semibold">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span>
                              {fmtDay(ev.day)} · {ev.signal_label} ({ev.criticality})
                            </span>
                            <ExplainedByBadges item={ev} light />
                          </div>
                          <span className="text-slate-500">Owner: {ev.owner_team}</span>
                        </div>
                        <p className="mt-1 text-slate-700">{ev.explanation}</p>
                        <p className="mt-1 text-slate-600">
                          <strong>Recommended action:</strong> {ev.recommended_action}
                        </p>
                      </div>
                    ))}
                  </div>
                </section>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
