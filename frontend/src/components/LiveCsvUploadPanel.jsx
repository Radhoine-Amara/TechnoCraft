import { AlertTriangle, CheckCircle2, FileSpreadsheet, Loader2, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { uploadLiveCsv } from "../api/client";
import { fmtNum } from "../lib/format";
import { Badge, ErrorBanner, Panel } from "./ui";

const MAX_BYTES = 5 * 1024 * 1024;
const EXPECTED_COLUMNS =
  "merchant_id, masked_pan, transaction_date, amount, payment_channel, transaction_status, merchant_category";

function formatFileSize(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) return "0 B";
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${bytes} B`;
}

export default function LiveCsvUploadPanel({ onUploaded }) {
  const inputRef = useRef(null);
  const [selectedFile, setSelectedFile] = useState(null);
  const [sizeError, setSizeError] = useState("");
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [uploadError, setUploadError] = useState(null);
  const [result, setResult] = useState(null);

  const handleFileChange = (e) => {
    const file = e.target.files?.[0] || null;
    setResult(null);
    setUploadError(null);
    setProgress(0);
    if (!file) {
      setSelectedFile(null);
      setSizeError("");
      return;
    }
    setSelectedFile(file);
    if (file.size > MAX_BYTES) {
      setSizeError(
        `Selected file (${formatFileSize(file.size)}) exceeds the 5 MB maximum upload limit.`
      );
    } else {
      setSizeError("");
    }
  };

  const handleUpload = async () => {
    if (!selectedFile || selectedFile.size > MAX_BYTES) return;
    setUploading(true);
    setUploadError(null);
    setResult(null);
    setProgress(0);

    try {
      // Never preview, log, or store raw CSV contents in state (contains masked_pan values).
      const fileText = await selectedFile.text();
      const res = await uploadLiveCsv(fileText, {
        onProgress: (pct) => setProgress(pct),
      });
      setResult(res);
      setProgress(100);
      if (inputRef.current) inputRef.current.value = "";
      onUploaded?.(res);
    } catch (err) {
      setUploadError(err);
    } finally {
      setUploading(false);
    }
  };

  const rejectedRows = result?.rejected || [];
  const visibleRejected = rejectedRows.slice(0, 20);

  return (
    <Panel
      title="Upload live payments CSV (Supervisor)"
      subtitle={`Columns: ${EXPECTED_COLUMNS}. Maximum size 5 MB.`}
    >
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-3 rounded-lg border border-dashed border-line bg-ink-950/60 p-3">
          <input
            ref={inputRef}
            type="file"
            accept=".csv,text/csv"
            onChange={handleFileChange}
            disabled={uploading}
            aria-label="Choose CSV file to upload"
            className="block max-w-full text-xs text-slate-300 file:mr-3 file:rounded-lg file:border file:border-line file:bg-ink-800 file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-slate-100 hover:file:bg-ink-700"
          />

          {selectedFile && (
            <div className="flex items-center gap-2 text-xs text-slate-300">
              <FileSpreadsheet className="h-4 w-4 text-brass" aria-hidden />
              <span className="font-medium text-slate-100">{selectedFile.name}</span>
              <span className="text-mist">({formatFileSize(selectedFile.size)})</span>
            </div>
          )}

          <button
            type="button"
            onClick={handleUpload}
            disabled={!selectedFile || Boolean(sizeError) || uploading}
            className="ml-auto inline-flex items-center gap-1.5 rounded-lg bg-brass px-3 py-1.5 text-xs font-semibold text-ink-950 hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {uploading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />
            ) : (
              <Upload className="h-3.5 w-3.5" aria-hidden />
            )}
            {uploading ? `Uploading (${progress}%)…` : "Upload CSV"}
          </button>
        </div>

        <p className="text-[11px] text-mist">
          File contents are never previewed on screen so card values remain protected.
        </p>

        {uploading && (
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-ink-800">
            <div
              className="h-full bg-brass transition-all duration-200"
              style={{ width: `${Math.max(10, progress)}%` }}
            />
          </div>
        )}

        {sizeError && <ErrorBanner title="File too large" error={sizeError} />}
        {uploadError && <ErrorBanner title="CSV upload failed" error={uploadError} />}

        {result && (
          <div className="space-y-3 rounded-lg border border-line bg-ink-950/60 p-3">
            <div className="flex flex-wrap items-center gap-3 text-xs">
              <Badge tone="green">
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden />
                Accepted: {fmtNum(result.accepted)}
              </Badge>
              <Badge tone={rejectedRows.length > 0 ? "amber" : "slate"}>
                <AlertTriangle className="h-3.5 w-3.5" aria-hidden />
                Rejected: {fmtNum(rejectedRows.length)}
              </Badge>
              {result.current_day && (
                <span className="text-mist">
                  Current live day:{" "}
                  <span className="font-mono text-slate-100">{result.current_day}</span>
                </span>
              )}
              <span className="text-mist">
                New alerts: <span className="font-mono text-slate-100">{result.new_alerts ?? 0}</span>
              </span>
            </div>

            {visibleRejected.length > 0 && (
              <div className="space-y-1.5">
                <p className="text-xs font-medium text-slate-200">
                  Rejected rows
                  {rejectedRows.length > 20
                    ? ` (showing first 20 of ${fmtNum(rejectedRows.length)})`
                    : ""}
                </p>
                <div className="max-h-48 overflow-y-auto rounded-lg border border-line/70">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-line bg-ink-900 text-mist">
                      <tr>
                        <th className="px-3 py-1.5 font-medium">Data row (0-based)</th>
                        <th className="px-3 py-1.5 font-medium">Reason</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line/60">
                      {visibleRejected.map((item, idx) => (
                        <tr key={`${item.row}-${idx}`}>
                          <td className="px-3 py-1.5 font-mono text-slate-200">{item.row}</td>
                          <td className="px-3 py-1.5 text-rose-200">{item.reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </Panel>
  );
}
