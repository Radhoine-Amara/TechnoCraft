import { Loader2, Mail, Pencil, Phone, Trash2, UserRound } from "lucide-react";
import { useEffect, useState } from "react";
import { deleteMerchantContact, getMerchantContact, saveMerchantContact } from "../api/client";
import { useAuth } from "../context/useAuth";
import { fmtIsoDateTime } from "../lib/format";

const EMPTY = { contact_name: "", email: "", phone: "" };

function errorText(err) {
  return err?.detail || err?.message || "Something went wrong.";
}

/**
 * Who to call at a merchant. Signed-in users see it in full; the supervisor, or the manager of the
 * merchant's category, can edit it unless `compact` is set (detail panels show it read-only).
 */
export default function MerchantContactCard({ merchantId, compact = false }) {
  const { user, openSignIn } = useAuth();
  const [state, setState] = useState({ key: "", data: null, error: null });
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState("");
  const [reloadTick, setReloadTick] = useState(0);

  const key = user && merchantId ? `${merchantId}|${user.username}|${reloadTick}` : "";

  useEffect(() => {
    if (!key) return undefined;
    let active = true;
    getMerchantContact(merchantId)
      .then((data) => active && setState({ key, data, error: null }))
      .catch((error) => active && setState({ key, data: null, error }));
    return () => {
      active = false;
    };
  }, [key, merchantId]);

  if (!merchantId) return null;

  if (!user) {
    return (
      <p className="flex items-center gap-1.5 text-xs text-muted">
        <UserRound className="h-3.5 w-3.5" aria-hidden />
        <button type="button" onClick={() => openSignIn()} className="underline hover:text-fg">
          Sign in
        </button>
        to see who to call at {merchantId}.
      </p>
    );
  }

  const loading = state.key !== key;
  const contact = state.data?.contact;

  const startEdit = () => {
    setForm({
      contact_name: contact?.contact_name || "",
      email: contact?.email || "",
      phone: contact?.phone || "",
    });
    setFormError("");
    setEditing(true);
  };

  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    setFormError("");
    try {
      await saveMerchantContact(merchantId, form);
      setEditing(false);
      setReloadTick((t) => t + 1);
    } catch (err) {
      setFormError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    setBusy(true);
    try {
      await deleteMerchantContact(merchantId);
      setEditing(false);
      setReloadTick((t) => t + 1);
    } catch (err) {
      setFormError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const field = (name, label, type, placeholder) => (
    <label className="flex min-w-0 flex-1 flex-col gap-1 text-xs text-muted">
      {label}
      <input
        type={type}
        value={form[name]}
        onChange={(e) => setForm((f) => ({ ...f, [name]: e.target.value }))}
        placeholder={placeholder}
        className="rounded-lg border border-line bg-surface-2 px-3 py-2 text-sm text-fg"
      />
    </label>
  );

  return (
    <div className="rounded-lg border border-line bg-surface-2/60 p-3 text-sm">
      <div className="mb-1.5 flex items-center justify-between gap-2">
        <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-muted">
          <UserRound className="h-3.5 w-3.5" aria-hidden /> Merchant contact
        </p>
        {!compact && !editing && state.data?.editable && (
          <button
            type="button"
            onClick={startEdit}
            className="inline-flex items-center gap-1 text-xs text-muted hover:text-fg"
          >
            <Pencil className="h-3.5 w-3.5" aria-hidden /> {contact ? "Edit" : "Add"}
          </button>
        )}
      </div>

      {loading ? (
        <p className="flex items-center gap-1.5 text-xs text-muted">
          <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden /> Loading…
        </p>
      ) : state.error ? (
        <p className="text-xs text-red-600">{errorText(state.error)}</p>
      ) : editing ? (
        <form onSubmit={save} className="space-y-2">
          <div className="flex flex-col gap-2 sm:flex-row">
            {field("contact_name", "Person or desk", "text", "e.g. Store manager")}
            {field("email", "Email", "email", "name@example.dz")}
            {field("phone", "Phone", "tel", "+213 550 00 00 00")}
          </div>
          {formError && <p className="text-xs text-red-600">{formError}</p>}
          <div className="flex flex-wrap gap-2">
            <button
              type="submit"
              disabled={busy}
              className="rounded-lg bg-brand px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
            >
              Save
            </button>
            <button
              type="button"
              onClick={() => setEditing(false)}
              className="rounded-lg border border-line px-3 py-1.5 text-xs text-fg"
            >
              Cancel
            </button>
            {contact && (
              <button
                type="button"
                onClick={remove}
                disabled={busy}
                className="ml-auto inline-flex items-center gap-1 rounded-lg border border-line px-3 py-1.5 text-xs text-red-600"
              >
                <Trash2 className="h-3.5 w-3.5" aria-hidden /> Remove
              </button>
            )}
          </div>
        </form>
      ) : contact ? (
        <div className="space-y-1">
          <p className="font-medium text-fg">{contact.contact_name}</p>
          <div className="flex flex-wrap gap-x-4 gap-y-1">
            {contact.phone && (
              <a href={`tel:${contact.phone.replace(/\s+/g, "")}`} className="inline-flex items-center gap-1.5 text-fg hover:underline">
                <Phone className="h-3.5 w-3.5 text-muted" aria-hidden /> {contact.phone}
              </a>
            )}
            {contact.email && (
              <a href={`mailto:${contact.email}`} className="inline-flex min-w-0 items-center gap-1.5 break-all text-fg hover:underline">
                <Mail className="h-3.5 w-3.5 shrink-0 text-muted" aria-hidden /> {contact.email}
              </a>
            )}
          </div>
          {!compact && (
            <p className="text-[11px] text-muted">
              Updated by {contact.updated_by} · {fmtIsoDateTime(contact.updated_at)}
            </p>
          )}
        </div>
      ) : (
        <p className="text-xs text-muted">No contact recorded for {merchantId}.</p>
      )}
    </div>
  );
}
