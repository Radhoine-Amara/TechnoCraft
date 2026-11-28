import { CalendarClock, Loader2, Send, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import {
  createReportSchedule,
  deleteReportSchedule,
  getContacts,
  getReportSchedules,
  sendReportScheduleNow,
} from "../api/client";
import { useAuth } from "../context/useAuth";
import { fmtIsoDateTime } from "../lib/format";
import { Panel, Select } from "./ui";

const EVERY = [
  { value: "1", label: "Every day" },
  { value: "2", label: "Every 2 days" },
  { value: "7", label: "Every week" },
  { value: "14", label: "Every 2 weeks" },
];

function errorText(err) {
  return err?.detail || err?.message || "Something went wrong.";
}

function what(s) {
  if (s.scope === "network") return "Whole network";
  return `${s.scope === "category" ? "Category" : "Merchant"}: ${s.value}`;
}

/** Email the selected report automatically every N days (supervisor, or a manager for their category). */
export default function ReportSchedules({ scope, value, detail }) {
  const { isSupervisor, isManager } = useAuth();
  const [every, setEvery] = useState("7");
  const [contactId, setContactId] = useState("");
  const [contacts, setContacts] = useState([]);
  const [items, setItems] = useState([]);
  const [tick, setTick] = useState(0);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const signedIn = isSupervisor || isManager;

  useEffect(() => {
    if (!signedIn) return undefined;
    let active = true;
    Promise.all([getContacts(), getReportSchedules()])
      .then(([c, s]) => {
        if (!active) return;
        const withEmail = (c?.items || []).filter((x) => x.email_masked);
        setContacts(withEmail);
        setItems(s?.items || []);
        setContactId((prev) => prev || String(withEmail[0]?.contact_id || ""));
      })
      .catch((err) => active && setError(errorText(err)));
    return () => {
      active = false;
    };
  }, [signedIn, tick]);

  if (!signedIn) return null;

  const run = async (key, fn, done) => {
    setBusy(key);
    setError("");
    setMessage("");
    try {
      await fn();
      setMessage(done);
      setTick((t) => t + 1);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy("");
    }
  };

  const schedule = () =>
    run(
      "create",
      () =>
        createReportSchedule({
          scope,
          value: scope === "network" ? null : value,
          detail,
          every_days: Number(every),
          contact_id: Number(contactId),
        }),
      "Report scheduled."
    );

  return (
    <Panel
      className="no-print"
      title="Scheduled email reports"
      subtitle="Send the report selected above automatically. Each email covers the latest days of data for the chosen interval (a weekly report covers 7 days)."
    >
      {contacts.length === 0 ? (
        <p className="text-xs text-muted">
          Add an alert contact with an email on the Notifications page first: reports are sent to it.
        </p>
      ) : (
        <div className="flex flex-wrap items-end gap-3">
          <p className="min-w-40 text-xs text-muted">
            Report
            <span className="mt-1 block text-sm font-medium text-fg">
              {what({ scope, value })} · {detail}
            </span>
          </p>
          <Select label="How often" value={every} onChange={setEvery} options={EVERY} className="max-w-44" />
          <Select
            label="Send to"
            value={contactId}
            onChange={setContactId}
            options={contacts.map((c) => ({ value: String(c.contact_id), label: `${c.name} (${c.email_masked})` }))}
            className="max-w-72"
          />
          <button
            type="button"
            onClick={schedule}
            disabled={busy === "create" || !contactId || (scope !== "network" && !value)}
            className="inline-flex h-[38px] items-center gap-1.5 rounded-lg bg-brand px-3 text-xs font-semibold text-white disabled:opacity-50"
          >
            {busy === "create" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />
            ) : (
              <CalendarClock className="h-3.5 w-3.5" aria-hidden />
            )}
            Schedule
          </button>
        </div>
      )}

      {message && <p role="status" className="mt-3 text-xs text-emerald-700 dark:text-emerald-300">{message}</p>}
      {error && <p role="alert" className="mt-3 text-xs text-red-600">{error}</p>}

      {items.length > 0 && (
        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[640px] text-left text-xs">
            <thead className="text-muted">
              <tr className="border-b border-line">
                <th className="py-2 pr-3 font-medium">Report</th>
                <th className="py-2 pr-3 font-medium">How often</th>
                <th className="py-2 pr-3 font-medium">Sent to</th>
                <th className="py-2 pr-3 font-medium">Next email</th>
                <th className="py-2 pr-3 font-medium">Last sent</th>
                <th className="py-2 font-medium" />
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {items.map((s) => (
                <tr key={s.schedule_id}>
                  <td className="py-2 pr-3 text-fg">
                    {what(s)} · {s.detail}
                  </td>
                  <td className="py-2 pr-3">
                    {EVERY.find((e) => Number(e.value) === s.every_days)?.label || `Every ${s.every_days} days`}
                  </td>
                  <td className="py-2 pr-3">{s.contact_name}</td>
                  <td className="py-2 pr-3">{fmtIsoDateTime(s.next_run_at)}</td>
                  <td className="py-2 pr-3">{s.last_sent_at ? fmtIsoDateTime(s.last_sent_at) : "—"}</td>
                  <td className="py-2 text-right whitespace-nowrap">
                    <button
                      type="button"
                      onClick={() =>
                        run(`send-${s.schedule_id}`, () => sendReportScheduleNow(s.schedule_id),
                          "Report sent. See the delivery log on the Notifications page.")
                      }
                      disabled={busy === `send-${s.schedule_id}`}
                      className="mr-2 inline-flex items-center gap-1 rounded-lg border border-line px-2 py-1 text-fg hover:bg-surface-3"
                    >
                      <Send className="h-3.5 w-3.5" aria-hidden /> Send now
                    </button>
                    <button
                      type="button"
                      aria-label={`Stop the report ${what(s)}`}
                      onClick={() => run(`del-${s.schedule_id}`, () => deleteReportSchedule(s.schedule_id), "Schedule removed.")}
                      className="inline-flex items-center gap-1 rounded-lg border border-line px-2 py-1 text-red-600"
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden /> Stop
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}
