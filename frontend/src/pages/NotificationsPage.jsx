import {
  AlertTriangle,
  Bell,
  ChevronLeft,
  ChevronRight,
  Lock,
  Mail,
  MessageSquare,
  Plus,
  RefreshCw,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import {
  createContact,
  deleteContact,
  getContacts,
  getNotifications,
  isAbortError,
} from "../api/client";
import { Badge, ErrorBanner, Panel, Select, Skeleton } from "../components/ui";
import { useAuth } from "../context/useAuth";
import { fmtIsoDateTime } from "../lib/format";

const DEFAULT_CATEGORIES = [
  "telecom",
  "electronics",
  "food",
  "groceries",
  "health",
  "retail",
  "travel",
];

const DELIVERY_STATUS_TONE = {
  sent: "green",
  simulated: "amber",
  failed: "red",
};

export default function NotificationsPage({ filterState }) {
  const { user, isSupervisor, isManager, category: managerCategory, openSignIn } = useAuth();
  const canAccess = isSupervisor || isManager;

  const categories = useMemo(
    () => filterState?.data?.categories || DEFAULT_CATEGORIES,
    [filterState]
  );

  const [reloadTick, setReloadTick] = useState(0);
  const [contactsRes, setContactsRes] = useState({ key: "", items: [], error: null });
  const [notifPage, setNotifPage] = useState(1);
  const [notifRes, setNotifRes] = useState({ key: "", data: null, error: null });

  // Add contact form state (raw email/phone are cleared immediately after saving)
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [contactCategory, setContactCategory] = useState(() =>
    isManager && managerCategory ? managerCategory : ""
  );
  const [useEmail, setUseEmail] = useState(true);
  const [useSms, setUseSms] = useState(false);
  const [minCriticality, setMinCriticality] = useState("High");
  const [formBusy, setFormBusy] = useState(false);
  const [formError, setFormError] = useState(null);
  const [formInfo, setFormInfo] = useState("");
  const [deletingId, setDeletingId] = useState("");

  const actor = useMemo(
    () => ({
      username: user?.username || "",
      role: isSupervisor ? "supervisor" : isManager ? "manager" : "operator",
      category: managerCategory || null,
    }),
    [user?.username, isSupervisor, isManager, managerCategory]
  );

  const contactsKey = `${user?.username || "anon"}|${reloadTick}`;
  const notifKey = `${user?.username || "anon"}|${notifPage}|${reloadTick}`;

  useEffect(() => {
    if (!canAccess) return;
    let active = true;
    getContacts(actor)
      .then((data) => {
        if (active) setContactsRes({ key: contactsKey, items: data?.items || [], error: null });
      })
      .catch((err) => {
        if (active && !isAbortError(err)) {
          setContactsRes({ key: contactsKey, items: [], error: err });
        }
      });
    return () => {
      active = false;
    };
  }, [canAccess, actor, contactsKey]);

  useEffect(() => {
    if (!canAccess) return;
    let active = true;
    getNotifications({ page: notifPage }, actor)
      .then((data) => {
        if (active) setNotifRes({ key: notifKey, data, error: null });
      })
      .catch((err) => {
        if (active && !isAbortError(err)) {
          setNotifRes({ key: notifKey, data: null, error: err });
        }
      });
    return () => {
      active = false;
    };
  }, [canAccess, actor, notifPage, notifKey]);

  if (!canAccess) {
    return (
      <Panel title="Notifications & Alert Contacts">
        <div className="flex flex-col items-center justify-center py-10 text-center">
          <Lock className="h-8 w-8 text-slate-500" aria-hidden />
          <p className="mt-3 text-sm font-medium text-slate-200">
            Sign in as a Supervisor or Category Manager to manage alert contacts and delivery logs.
          </p>
          <button
            type="button"
            onClick={() => openSignIn()}
            className="mt-4 rounded-lg bg-brass px-4 py-2 text-xs font-semibold text-ink-950 hover:brightness-110"
          >
            Sign in
          </button>
        </div>
      </Panel>
    );
  }

  const handleAddContact = async (e) => {
    e.preventDefault();
    setFormError(null);
    setFormInfo("");
    const channels = [useEmail ? "email" : null, useSms ? "sms" : null].filter(Boolean);
    if (!name.trim()) {
      setFormError("Enter a contact name.");
      return;
    }
    if (channels.length === 0) {
      setFormError("Select Email and/or SMS delivery channel.");
      return;
    }

    setFormBusy(true);
    try {
      await createContact(
        {
          name: name.trim(),
          email: email.trim(),
          phone: phone.trim(),
          category: isManager ? managerCategory : contactCategory || null,
          channels,
          min_criticality: minCriticality,
        },
        actor
      );
      // Strict privacy: wipe raw email and phone from client state immediately on save.
      setName("");
      setEmail("");
      setPhone("");
      setFormInfo("Contact added (stored masked).");
      setReloadTick((t) => t + 1);
    } catch (err) {
      setFormError(err);
    } finally {
      setFormBusy(false);
    }
  };

  const handleDelete = async (contactId) => {
    setDeletingId(contactId);
    setFormError(null);
    setFormInfo("");
    try {
      await deleteContact(contactId, actor);
      setReloadTick((t) => t + 1);
    } catch (err) {
      setFormError(err);
    } finally {
      setDeletingId("");
    }
  };

  const contactsLoading = contactsRes.key !== contactsKey && !contactsRes.error;
  const notifLoading = notifRes.key !== notifKey && !notifRes.error;
  const contacts = contactsRes.items;
  const notifData = notifRes.data;
  const notifItems = notifData?.items || [];
  const totalPages = notifData
    ? Math.max(1, Math.ceil((notifData.total || 0) / (notifData.page_size || 15)))
    : 1;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-50">Email & SMS Notifications</h1>
          <p className="mt-0.5 text-xs text-mist">
            {isManager
              ? `Managing contacts and notification logs scoped to your category (${managerCategory}).`
              : "Managing alert contacts and notification delivery logs across all categories."}
          </p>
        </div>
        <button
          type="button"
          onClick={() => setReloadTick((t) => t + 1)}
          className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-ink-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-ink-700"
        >
          <RefreshCw className="h-3.5 w-3.5 text-brass" aria-hidden />
          Refresh
        </button>
      </div>

      {notifData?.mode === "dry_run" && (
        <div
          role="status"
          className="flex flex-wrap items-center gap-2 rounded-xl border border-amber-400/40 bg-amber-500/10 px-4 py-3 text-xs text-amber-100"
        >
          <AlertTriangle className="h-4 w-4 shrink-0 text-amber-300" aria-hidden />
          <span className="font-semibold">Test mode: messages are listed, not sent.</span>
          <span className="text-amber-200/80">SMS delivery is always simulated in this environment.</span>
        </div>
      )}

      {/* Add contact */}
      <Panel
        title="Add notification contact"
        subtitle="Full email addresses and phone numbers are masked upon saving and never displayed afterward."
      >
        {formError && <ErrorBanner title="Contact error" error={formError} className="mb-3" />}
        {formInfo && (
          <p className="mb-3 flex items-center gap-1.5 text-xs text-emerald-300">
            <ShieldCheck className="h-3.5 w-3.5" aria-hidden />
            {formInfo}
          </p>
        )}

        <form onSubmit={handleAddContact} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <label className="flex flex-col gap-1 text-xs text-mist">
            Contact name
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              disabled={formBusy}
              placeholder="e.g. Retail Operations Desk"
              className="rounded-lg border border-line bg-ink-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500"
            />
          </label>

          <label className="flex flex-col gap-1 text-xs text-mist">
            Email address
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              disabled={formBusy}
              placeholder="name@example.dz"
              className="rounded-lg border border-line bg-ink-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500"
            />
          </label>

          <label className="flex flex-col gap-1 text-xs text-mist">
            Phone number (SMS)
            <input
              type="tel"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              disabled={formBusy}
              placeholder="+213 550 00 00 00"
              className="rounded-lg border border-line bg-ink-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500"
            />
          </label>

          <Select
            label="Category scope"
            value={isManager ? managerCategory || "" : contactCategory}
            disabled={formBusy || isManager}
            onChange={setContactCategory}
            options={
              isManager
                ? [{ value: managerCategory || "", label: managerCategory || "—" }]
                : [
                    { value: "", label: "All categories" },
                    ...categories.map((c) => ({ value: c, label: c })),
                  ]
            }
          />

          <Select
            label="Minimum criticality"
            value={minCriticality}
            disabled={formBusy}
            onChange={setMinCriticality}
            options={[
              { value: "High", label: "High & Critical" },
              { value: "Critical", label: "Critical only" },
            ]}
          />

          <div className="flex flex-col justify-between gap-2">
            <span className="text-xs text-mist">Channels (SMS is always simulated)</span>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-4 text-xs text-slate-200">
                <label className="inline-flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={useEmail}
                    onChange={(e) => setUseEmail(e.target.checked)}
                    disabled={formBusy}
                    className="accent-amber-400"
                  />
                  Email
                </label>
                <label className="inline-flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={useSms}
                    onChange={(e) => setUseSms(e.target.checked)}
                    disabled={formBusy}
                    className="accent-amber-400"
                  />
                  SMS
                </label>
              </div>
              <button
                type="submit"
                disabled={formBusy}
                className="inline-flex items-center gap-1.5 rounded-lg bg-brass px-3.5 py-2 text-xs font-semibold text-ink-950 hover:brightness-110 disabled:opacity-50"
              >
                <Plus className="h-3.5 w-3.5" aria-hidden />
                {formBusy ? "Saving…" : "Add contact"}
              </button>
            </div>
          </div>
        </form>
      </Panel>

      {/* Contacts list */}
      <Panel
        title="Configured recipients"
        subtitle="Masked endpoints shown only; managers see and edit contacts for their own category."
      >
        {contactsRes.error ? (
          <ErrorBanner
            title="Failed to load contacts"
            error={contactsRes.error}
            onRetry={() => setReloadTick((t) => t + 1)}
          />
        ) : contactsLoading ? (
          <Skeleton className="h-32" />
        ) : contacts.length === 0 ? (
          <p className="py-4 text-center text-xs text-mist">No contacts configured for your scope.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-xs">
              <thead className="border-b border-line text-mist">
                <tr>
                  <th className="py-2 pr-3 font-medium">Name</th>
                  <th className="px-3 py-2 font-medium">Masked email</th>
                  <th className="px-3 py-2 font-medium">Masked phone</th>
                  <th className="px-3 py-2 font-medium">Category</th>
                  <th className="px-3 py-2 font-medium">Channels</th>
                  <th className="px-3 py-2 font-medium">Min criticality</th>
                  <th className="py-2 pl-3 text-right font-medium">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line/60">
                {contacts.map((c) => (
                  <tr key={c.contact_id} className="hover:bg-ink-800/30">
                    <td className="py-2.5 pr-3 font-medium text-slate-100">{c.name}</td>
                    <td className="px-3 py-2.5 font-mono text-slate-300">{c.email_masked || "—"}</td>
                    <td className="px-3 py-2.5 font-mono text-slate-300">{c.phone_masked || "—"}</td>
                    <td className="px-3 py-2.5">
                      <Badge tone={c.category ? "slate" : "blue"}>
                        {c.category || "All categories"}
                      </Badge>
                    </td>
                    <td className="px-3 py-2.5">
                      <div className="flex flex-wrap gap-1">
                        {(c.channels || []).map((ch) => (
                          <Badge key={ch} tone="slate">
                            {ch === "email" ? (
                              <Mail className="h-3 w-3" aria-hidden />
                            ) : (
                              <MessageSquare className="h-3 w-3" aria-hidden />
                            )}
                            {ch}
                          </Badge>
                        ))}
                      </div>
                    </td>
                    <td className="px-3 py-2.5">
                      <Badge tone={c.min_criticality === "Critical" ? "red" : "amber"}>
                        {c.min_criticality}
                      </Badge>
                    </td>
                    <td className="py-2.5 pl-3 text-right">
                      <button
                        type="button"
                        onClick={() => handleDelete(c.contact_id)}
                        disabled={deletingId === c.contact_id}
                        aria-label={`Delete contact ${c.name}`}
                        className="inline-flex items-center gap-1 rounded-lg border border-rose-400/30 bg-rose-500/10 px-2.5 py-1 text-[11px] font-medium text-rose-200 hover:bg-rose-500/20 disabled:opacity-50"
                      >
                        <Trash2 className="h-3 w-3" aria-hidden />
                        {deletingId === c.contact_id ? "Removing…" : "Delete"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      {/* Notification log */}
      <Panel
        title="Notification delivery log"
        subtitle={
          notifData
            ? `${notifData.total ?? notifItems.length} messages · Mode: ${notifData.mode || "dry_run"}`
            : "Loading delivery log…"
        }
        action={
          totalPages > 1 ? (
            <div className="flex items-center gap-2 text-xs">
              <button
                type="button"
                onClick={() => setNotifPage((p) => Math.max(1, p - 1))}
                disabled={notifPage <= 1}
                className="rounded-lg border border-line bg-ink-800 p-1 text-slate-200 hover:bg-ink-700 disabled:opacity-40"
                aria-label="Previous notifications page"
              >
                <ChevronLeft className="h-4 w-4" aria-hidden />
              </button>
              <span className="font-mono text-mist">
                Page {notifPage} / {totalPages}
              </span>
              <button
                type="button"
                onClick={() => setNotifPage((p) => Math.min(totalPages, p + 1))}
                disabled={notifPage >= totalPages}
                className="rounded-lg border border-line bg-ink-800 p-1 text-slate-200 hover:bg-ink-700 disabled:opacity-40"
                aria-label="Next notifications page"
              >
                <ChevronRight className="h-4 w-4" aria-hidden />
              </button>
            </div>
          ) : null
        }
      >
        {notifRes.error ? (
          <ErrorBanner
            title="Failed to load notification log"
            error={notifRes.error}
            onRetry={() => setReloadTick((t) => t + 1)}
          />
        ) : notifLoading ? (
          <Skeleton className="h-40" />
        ) : notifItems.length === 0 ? (
          <div className="flex flex-col items-center py-6 text-center text-xs text-mist">
            <Bell className="h-6 w-6 text-slate-500" aria-hidden />
            <p className="mt-2">No notifications recorded yet.</p>
          </div>
        ) : (
          <div className="divide-y divide-line/70">
            {notifItems.map((n) => (
              <div key={n.id} className="space-y-1.5 py-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={DELIVERY_STATUS_TONE[n.status] || "slate"}>{n.status}</Badge>
                    <Badge tone="slate">{n.channel}</Badge>
                    <span className="font-mono text-slate-200">{n.to_masked}</span>
                  </div>
                  <span className="text-mist">{fmtIsoDateTime(n.created_at)}</span>
                </div>
                <p className="font-semibold text-slate-100">{n.subject}</p>
                <p className="text-slate-300">{n.body}</p>
              </div>
            ))}
          </div>
        )}
      </Panel>
    </div>
  );
}
