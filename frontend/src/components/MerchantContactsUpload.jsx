import { Download, FileUp, Loader2 } from "lucide-react";
import { useState } from "react";
import { uploadMerchantContacts } from "../api/client";
import { Panel } from "./ui";

const HEADER = "merchant_id,contact_name,email,phone";
const MAX_BYTES = 1_000_000;

/**
 * Supervisor tool: load "who to call" for many merchants at once from a CSV file.
 * The file's contents are never shown on screen; only counts and rejected row numbers.
 */
export default function MerchantContactsUpload({ merchants = [] }) {
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");

  const downloadTemplate = () => {
    const rows = [HEADER, ...merchants.map((m) => `${m.merchant_id},,,`)];
    const blob = new Blob([rows.join("\n") + "\n"], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const a = Object.assign(document.createElement("a"), {
      href: url,
      download: "merchant-contacts-template.csv",
    });
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  const upload = async () => {
    if (!file) return;
    setError("");
    setResult(null);
    if (file.size > MAX_BYTES) {
      setError("The file is larger than 1 MB.");
      return;
    }
    setBusy(true);
    try {
      setResult(await uploadMerchantContacts(await file.text()));
    } catch (err) {
      setError(err?.detail || err?.message || "Upload failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel
      title="Merchant contacts — load from a file (supervisor)"
      subtitle="Who to call at each merchant. One row per merchant; a row replaces that merchant's current contact."
    >
      <ol className="mb-3 list-decimal space-y-1 pl-5 text-xs text-muted">
        <li>
          Download the template: it lists every merchant with columns <code>{HEADER}</code>.
        </li>
        <li>Fill in a name and an email and/or a phone for the merchants you know; leave the others empty.</li>
        <li>Upload it. Rows left empty are skipped; rows with a problem are listed with the reason.</li>
      </ol>
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={downloadTemplate}
          disabled={merchants.length === 0}
          className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface-2 px-3 py-1.5 text-xs font-medium text-fg hover:bg-surface-3 disabled:opacity-50"
        >
          <Download className="h-3.5 w-3.5" aria-hidden /> Download template
        </button>
        <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-dashed border-line px-3 py-1.5 text-xs text-fg">
          <span>{file ? file.name : "Choose a CSV file"}</span>
          <input
            type="file"
            accept=".csv,text/csv"
            className="sr-only"
            aria-label="Merchant contacts CSV file"
            onChange={(e) => {
              setFile(e.target.files?.[0] || null);
              setResult(null);
              setError("");
            }}
          />
        </label>
        <button
          type="button"
          onClick={upload}
          disabled={!file || busy}
          className="inline-flex items-center gap-1.5 rounded-lg bg-brand px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
        >
          {busy ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />
          ) : (
            <FileUp className="h-3.5 w-3.5" aria-hidden />
          )}
          Upload contacts
        </button>
      </div>
      {error && (
        <p role="alert" className="mt-3 text-xs text-red-600">
          {error}
        </p>
      )}
      {result && (
        <div role="status" className="mt-3 text-xs text-fg">
          <p className="font-semibold">
            {result.saved} contact{result.saved === 1 ? "" : "s"} saved · {result.skipped} empty row
            {result.skipped === 1 ? "" : "s"} skipped · {result.rejected.length} row
            {result.rejected.length === 1 ? "" : "s"} rejected
          </p>
          {result.rejected.length > 0 && (
            <ul className="mt-1 max-h-40 overflow-y-auto text-muted">
              {result.rejected.slice(0, 20).map((r) => (
                <li key={r.row}>
                  Row {r.row + 1}: {r.reason}
                </li>
              ))}
              {result.rejected.length > 20 && <li>… and {result.rejected.length - 20} more</li>}
            </ul>
          )}
        </div>
      )}
    </Panel>
  );
}
