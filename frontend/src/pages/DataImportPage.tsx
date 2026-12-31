import { useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  CheckCircle2,
  FileSpreadsheet,
  FileText,
  Lock,
  RefreshCw,
  ShieldAlert,
  Table2,
  UploadCloud,
} from "lucide-react";
import { apiFetch, getAuthMeta, getToken } from "../api";

type ImportField =
  | "text"
  | "latitude"
  | "longitude"
  | "channel"
  | "external_id"
  | "reported_at"
  | "language_hint";

type ImportMapping = Record<ImportField, string | null>;

interface ImportPreview {
  columns: string[];
  mapping: ImportMapping;
  row_count: number;
  preview: Array<Record<string, string | number | null>>;
  max_rows: number;
}

interface ImportResult {
  status: string;
  imported: number;
  duplicates_ignored: number;
  channels: string[];
}

const FIELD_LABELS: Array<{ key: ImportField; label: string; required: boolean; hint: string }> = [
  { key: "text", label: "Complaint text", required: true, hint: "Main complaint description" },
  { key: "latitude", label: "Latitude", required: true, hint: "Decimal degrees (-90 to 90)" },
  { key: "longitude", label: "Longitude", required: true, hint: "Decimal degrees (-180 to 180)" },
  { key: "channel", label: "Channel / source", required: false, hint: "Defaults to 'other'" },
  { key: "external_id", label: "External / ref ID", required: false, hint: "Same-channel dedupe" },
  { key: "reported_at", label: "Received date/time", required: false, hint: "ISO or date string" },
  { key: "language_hint", label: "Language", required: false, hint: "en, te, hi, or mixed" },
];

const CHANNELS = [
  { id: "web", label: "Web portal" },
  { id: "online_review", label: "Online review" },
  { id: "phone", label: "Phone" },
  { id: "whatsapp", label: "WhatsApp" },
  { id: "offline_register", label: "Offline register" },
  { id: "other", label: "Other" },
];

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function DataImportPage() {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);
  const canImport = Boolean(getToken()) && getAuthMeta().role === "Admin";

  const activeStep = result ? 3 : preview ? 2 : 1;

  const uploadForm = () => {
    const form = new FormData();
    if (file) form.append("file", file);
    return form;
  };

  const runPreview = async () => {
    if (!file) return;
    setError("");
    setResult(null);
    setWorking(true);
    try {
      const data = await apiFetch<ImportPreview>("/imports/complaints/preview", {
        method: "POST",
        body: uploadForm(),
      });
      setPreview(data);
    } catch (e) {
      setError(String(e));
      setPreview(null);
    } finally {
      setWorking(false);
    }
  };

  const updateMapping = (field: ImportField, column: string) => {
    setPreview((current) =>
      current
        ? {
            ...current,
            mapping: { ...current.mapping, [field]: column || null },
          }
        : current
    );
  };

  const replaceData = async () => {
    if (!file || !preview) return;
    const missing = FIELD_LABELS.filter(
      ({ key, required }) => required && !preview.mapping[key]
    );
    if (missing.length) {
      setError(`Map required fields first: ${missing.map((field) => field.label).join(", ")}.`);
      return;
    }
    const confirmed = window.confirm(
      `Replace all existing complaints and incidents with up to ${preview.row_count} rows from this file? ` +
        "This cannot be undone. Back up the database first. Wards, policies, sensitive places, and sensors will be kept."
    );
    if (!confirmed) return;

    setError("");
    setWorking(true);
    try {
      const form = uploadForm();
      form.append("mapping_json", JSON.stringify(preview.mapping));
      form.append("confirm", "true");
      const data = await apiFetch<ImportResult>("/imports/complaints/replace", {
        method: "POST",
        body: form,
      });
      setResult(data);
      setPreview(null);
      setFile(null);
    } catch (e) {
      setError(String(e));
    } finally {
      setWorking(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-headline text-2xl font-semibold text-light-on-surface">
            Import complaint data
          </h1>
          <p className="text-xs text-light-on-surface-variant mt-0.5">
            Upload CSV, Excel, or text-based PDF complaint tables with automatic column mapping and cross-channel deduplication.
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {["CSV", "XLSX", "XLSM", "PDF (Text)"].map((fmt) => (
            <span
              key={fmt}
              className="px-2.5 py-1 rounded-full bg-light-surface border border-light-outline-variant text-[10px] font-semibold text-light-primary font-mono"
            >
              {fmt}
            </span>
          ))}
        </div>
      </div>

      {/* Stepper */}
      <div className="grid grid-cols-3 gap-3 text-xs">
        {[
          { step: 1, title: "Upload file", desc: "Select CSV, Excel, or PDF" },
          { step: 2, title: "Map & preview", desc: "Verify columns & rows" },
          { step: 3, title: "Replace & dedupe", desc: "Commit to database" },
        ].map((s) => {
          const active = activeStep === s.step;
          const done = activeStep > s.step;
          return (
            <div
              key={s.step}
              className={`rounded-2xl border px-4 py-3 flex items-center gap-3 transition ${
                active
                  ? "bg-light-primary-container border-light-primary/35 text-light-on-primary-container"
                  : done
                  ? "bg-success-bg border-emerald-200 text-success"
                  : "bg-light-surface border-light-outline-variant text-light-outline"
              }`}
            >
              <div
                className={`w-6 h-6 rounded-full flex items-center justify-center text-[11px] font-bold shrink-0 ${
                  active
                    ? "bg-light-primary text-white"
                    : done
                    ? "bg-success text-white"
                    : "bg-light-surface-container text-light-on-surface-variant"
                }`}
              >
                {done ? "✓" : s.step}
              </div>
              <div className="min-w-0">
                <div className="font-semibold truncate">{s.title}</div>
                <div className="text-[11px] opacity-80 truncate">{s.desc}</div>
              </div>
            </div>
          );
        })}
      </div>

      {!canImport && (
        <div className="civic-card p-3.5 border-amber-200 bg-warning-bg flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-2 text-warning">
            <Lock className="w-4 h-4 shrink-0" />
            <span>
              Sign in with an <strong>Admin</strong> account to preview and replace complaint data.
            </span>
          </div>
          <Link
            to="/admin"
            className="px-3 py-1 rounded-full bg-light-surface border border-amber-300 text-warning font-semibold hover:bg-amber-50"
          >
            Go to Admin login →
          </Link>
        </div>
      )}

      {/* Upload Dropzone */}
      <div className="civic-card p-5">
        <div className="grid lg:grid-cols-3 gap-4 items-center">
          <label
            className={`lg:col-span-2 flex flex-col items-center justify-center rounded-2xl border-2 border-dashed p-7 text-center transition ${
              !canImport || working
                ? "border-light-outline-variant bg-light-surface-container-low opacity-60 cursor-not-allowed"
                : "border-slate-300 bg-light-surface-container-low hover:border-light-primary hover:bg-light-primary-container/30 cursor-pointer"
            }`}
          >
            <input
              type="file"
              accept=".csv,.xlsx,.xlsm,.pdf"
              disabled={!canImport || working}
              onChange={(event) => {
                setFile(event.target.files?.[0] || null);
                setPreview(null);
                setResult(null);
                setError("");
              }}
              className="hidden"
            />
            <div className="p-3 rounded-2xl bg-light-primary-container text-light-primary mb-2.5">
              {file?.name.toLowerCase().endsWith(".pdf") ? (
                <FileText className="w-6 h-6" />
              ) : file ? (
                <FileSpreadsheet className="w-6 h-6" />
              ) : (
                <UploadCloud className="w-6 h-6" />
              )}
            </div>
            {file ? (
              <div className="space-y-0.5">
                <div className="text-sm font-semibold text-light-on-surface">{file.name}</div>
                <div className="text-[11px] text-light-on-surface-variant font-mono">
                  {formatBytes(file.size)} • Click to change file
                </div>
              </div>
            ) : (
              <div className="space-y-0.5">
                <div className="text-sm font-semibold text-light-on-surface">
                  Click to choose a complaint file
                </div>
                <div className="text-[11px] text-light-on-surface-variant">
                  Supports CSV, XLSX, XLSM, or selectable-text PDF (max 15 MB, 5,000 rows)
                </div>
              </div>
            )}
          </label>

          <div className="space-y-3 text-xs">
            <div className="civic-well p-3.5 space-y-2 bg-light-surface">
              <div className="font-semibold text-light-on-surface">Supported channels</div>
              <div className="flex flex-wrap gap-1.5">
                {CHANNELS.map((ch) => (
                  <span
                    key={ch.id}
                    className="px-2 py-0.5 rounded-full bg-light-primary-container text-light-on-primary-container text-[10px] font-semibold"
                  >
                    {ch.label}
                  </span>
                ))}
              </div>
              <div className="text-[11px] text-light-on-surface-variant leading-relaxed">
                Scanned PDFs needing OCR are not supported. Repeats across channels within 500 m &amp; 48 h are logged against the original ticket.
              </div>
            </div>

            <button
              onClick={runPreview}
              disabled={!canImport || !file || working}
              className="btn-primary w-full py-2.5"
            >
              {working ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Table2 className="w-3.5 h-3.5" />}
              {working ? "Parsing file..." : "Preview & detect columns"}
            </button>
          </div>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-p1-border bg-p1-bg px-4 py-3 text-xs text-p1-text flex items-start gap-2 font-medium">
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}

      {result && (
        <div className="civic-card p-5 border-emerald-200 bg-success-bg/60 space-y-3">
          <div className="flex items-center gap-2 text-success font-semibold text-sm">
            <CheckCircle2 className="w-5 h-5" />
            Complaint data replaced successfully
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
            <div className="civic-well p-3.5 bg-light-surface">
              <div className="text-[11px] text-light-on-surface-variant">Imported complaints</div>
              <div className="text-2xl font-headline font-semibold text-success mt-1 font-mono tabular-nums">
                {result.imported}
              </div>
            </div>
            <div className="civic-well p-3.5 bg-light-surface">
              <div className="text-[11px] text-light-on-surface-variant">
                Cross-channel duplicates ignored
              </div>
              <div className="text-2xl font-headline font-semibold text-warning mt-1 font-mono tabular-nums">
                {result.duplicates_ignored}
              </div>
            </div>
            <div className="civic-well p-3.5 bg-light-surface">
              <div className="text-[11px] text-light-on-surface-variant">Channels detected</div>
              <div className="flex flex-wrap gap-1 mt-2">
                {result.channels.length ? (
                  result.channels.map((ch) => (
                    <span
                      key={ch}
                      className="px-2 py-0.5 rounded-full bg-light-primary-container text-light-on-primary-container text-[10px] font-semibold"
                    >
                      {ch}
                    </span>
                  ))
                ) : (
                  <span className="text-light-outline">none</span>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {preview && (
        <div className="civic-card p-5 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-headline font-semibold text-light-on-surface">
                Column mapping &amp; preview ({preview.row_count} rows)
              </h2>
              <p className="text-[11px] text-light-on-surface-variant">
                Verify detected mappings before committing. Maximum {preview.max_rows} rows per upload.
              </p>
            </div>
            <span className="px-3 py-1 rounded-full bg-info-bg border border-sky-200 text-info text-[11px] font-semibold font-mono">
              {preview.columns.length} columns
            </span>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {FIELD_LABELS.map(({ key, label, required, hint }) => {
              const mapped = Boolean(preview.mapping[key]);
              return (
                <label
                  key={key}
                  className={`rounded-xl border p-3 text-xs space-y-1.5 transition ${
                    required && !mapped
                      ? "bg-p1-bg/60 border-p1-border"
                      : mapped
                      ? "bg-light-surface border-emerald-200"
                      : "bg-light-surface-container-low border-light-outline-variant"
                  }`}
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="font-semibold text-light-on-surface">{label}</span>
                    {required ? (
                      <span className="text-[9px] uppercase px-1.5 py-0.5 rounded-full bg-p1-bg text-p1-text border border-p1-border font-bold">
                        Req
                      </span>
                    ) : (
                      <span className="text-[9px] uppercase px-1.5 py-0.5 rounded-full bg-light-surface-container text-light-on-surface-variant">
                        Opt
                      </span>
                    )}
                  </div>
                  <select
                    value={preview.mapping[key] || ""}
                    onChange={(event) => updateMapping(key, event.target.value)}
                    className="input-field w-full py-1.5"
                  >
                    <option value="">Not mapped</option>
                    {preview.columns.map((column, index) => (
                      <option key={`${column}-${index}`} value={column}>
                        {column}
                      </option>
                    ))}
                  </select>
                  <div className="text-[10px] text-light-outline">{hint}</div>
                </label>
              );
            })}
          </div>

          <div className="overflow-x-auto max-h-72 rounded-xl border border-light-outline-variant">
            <table className="min-w-full text-left text-xs">
              <thead className="bg-light-surface-container-low sticky top-0 text-light-on-surface">
                <tr>
                  <th className="px-3 py-2.5 font-semibold text-light-outline w-10 font-mono">#</th>
                  {preview.columns.map((column, index) => (
                    <th key={`${column}-${index}`} className="px-3 py-2.5 font-semibold whitespace-nowrap">
                      {column}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {preview.preview.map((row, rowIndex) => (
                  <tr
                    key={rowIndex}
                    className="border-t border-light-outline-variant text-light-on-surface-variant hover:bg-light-surface-container-low transition"
                  >
                    <td className="px-3 py-2 text-light-outline font-mono text-[10px]">{rowIndex + 1}</td>
                    {preview.columns.map((column, columnIndex) => (
                      <td key={`${column}-${columnIndex}`} className="max-w-xs truncate px-3 py-2">
                        {String(row[column] ?? "")}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="rounded-xl border border-amber-200 bg-warning-bg p-4 flex items-start gap-3 text-xs text-warning">
            <ShieldAlert className="w-5 h-5 shrink-0 mt-0.5" />
            <div className="space-y-1">
              <div className="font-semibold">Irreversible replacement warning</div>
              <p className="leading-relaxed">
                Back up the database first. Confirming replaces all existing complaints and incidents.
                Wards, policies, sensitive places, and sensor data are retained. Duplicate reports
                across channels are ignored and logged against the original ticket when text similarity
                is ≥ 90%, distance ≤ 500 m, and reported within 48 hours.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap gap-2 justify-end">
            <button
              type="button"
              onClick={() => setPreview(null)}
              disabled={working}
              className="btn-ghost"
            >
              Cancel
            </button>
            <button
              onClick={replaceData}
              disabled={working || !canImport}
              className="inline-flex items-center gap-2 rounded-full bg-p1-text hover:bg-red-800 px-5 py-2 text-xs font-semibold text-white transition disabled:opacity-45"
            >
              {working ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <AlertTriangle className="w-3.5 h-3.5" />}
              {working ? "Replacing data..." : "Replace complaint dataset"}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
