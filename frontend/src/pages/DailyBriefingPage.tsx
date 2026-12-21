import { useEffect, useState } from "react";
import { CheckCircle2, Download, FileText, Sparkles } from "lucide-react";
import { API_ROOT, apiFetch } from "../api";

interface BriefingItem {
  briefing_id: string;
  briefing_date: string;
  summary_markdown: string;
  fact_check_passed: boolean;
}

export function DailyBriefingPage() {
  const [briefings, setBriefings] = useState<BriefingItem[]>([]);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const load = () => {
    apiFetch<BriefingItem[]>("/briefings").then(setBriefings).catch(() => {});
  };

  useEffect(() => {
    load();
  }, []);

  const generate = async () => {
    setErr("");
    setMsg("");
    try {
      await apiFetch("/briefings/generate", { method: "POST" });
      setMsg("Briefing generated and SQL fact-checked.");
      load();
    } catch (e) {
      setErr(String(e));
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-headline text-2xl font-semibold text-light-on-surface">
            Daily briefings
          </h1>
          <p className="text-xs text-light-on-surface-variant mt-0.5">
            SQL-verified daily operations summaries exported as HTML and PDF.
          </p>
        </div>
        <button onClick={generate} className="btn-primary">
          <Sparkles className="w-3.5 h-3.5" />
          Generate daily briefing
        </button>
      </div>

      {msg && (
        <div className="text-xs text-success bg-success-bg border border-emerald-200 rounded-xl px-4 py-2.5 font-medium">
          {msg}
        </div>
      )}
      {err && (
        <div className="text-xs text-p1-text bg-p1-bg border border-p1-border rounded-xl px-4 py-2.5 font-medium">
          {err}
        </div>
      )}

      {briefings.length === 0 ? (
        <div className="civic-card p-12 text-center space-y-2">
          <FileText className="w-8 h-8 text-light-outline mx-auto" />
          <div className="text-sm font-semibold text-light-on-surface">
            No briefings generated yet
          </div>
          <div className="text-xs text-light-on-surface-variant">
            Sign in as Admin or Operator and click &ldquo;Generate daily briefing&rdquo;.
          </div>
        </div>
      ) : (
        briefings.map((b) => (
          <div key={b.briefing_id} className="civic-card p-5 space-y-3">
            <div className="flex flex-wrap justify-between items-center gap-2 text-xs">
              <div className="flex items-center gap-2.5">
                <span className="font-headline font-semibold text-base text-light-on-surface font-mono">
                  {b.briefing_date}
                </span>
                <span
                  className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold border ${
                    b.fact_check_passed
                      ? "bg-success-bg text-success border-emerald-200"
                      : "bg-p1-bg text-p1-text border-p1-border"
                  }`}
                >
                  <CheckCircle2 className="w-3 h-3" />
                  Fact-check: {b.fact_check_passed ? "PASSED" : "FAILED"}
                </span>
              </div>
              <div className="flex gap-2">
                <a
                  href={`${API_ROOT}/briefings/${b.briefing_date}/download?fmt=html`}
                  className="btn-ghost py-1.5"
                >
                  <Download className="w-3.5 h-3.5 text-info" /> HTML
                </a>
                <a
                  href={`${API_ROOT}/briefings/${b.briefing_date}/download?fmt=pdf`}
                  className="btn-ghost py-1.5"
                >
                  <Download className="w-3.5 h-3.5 text-light-primary" /> PDF
                </a>
              </div>
            </div>
            <pre className="text-xs whitespace-pre-wrap civic-well p-4 leading-relaxed text-light-on-surface font-mono">
              {b.summary_markdown}
            </pre>
          </div>
        ))
      )}
    </div>
  );
}
