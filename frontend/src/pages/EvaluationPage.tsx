import { useEffect, useState } from "react";
import { AlertCircle, ExternalLink, FlaskConical } from "lucide-react";
import { apiFetch } from "../api";

export function EvaluationPage() {
  const [results, setResults] = useState<Record<string, unknown>>({});
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    apiFetch<Record<string, unknown>>("/evaluation")
      .then((data) => {
        setResults(data);
        setLoaded(true);
      })
      .catch(() => setLoaded(true));
  }, []);

  const entries = Object.entries(results);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-headline text-2xl font-semibold text-light-on-surface">
            Evaluation &amp; traces
          </h1>
          <p className="text-xs text-light-on-surface-variant mt-0.5">
            Only held-out, independently labeled evaluation artifacts are displayed here.
          </p>
        </div>
        <a
          href="http://localhost:3001"
          target="_blank"
          rel="noreferrer"
          className="btn-primary"
        >
          Open Langfuse traces <ExternalLink className="w-3.5 h-3.5" />
        </a>
      </div>

      {loaded && entries.length === 0 ? (
        <div className="civic-card p-6 space-y-2 border border-p2-border bg-p2-bg/40">
          <div className="flex items-center gap-2 text-sm font-semibold text-light-on-surface">
            <AlertCircle className="w-4 h-4 text-p2-text" />
            <span>No valid held-out evaluation yet</span>
          </div>
          <p className="text-xs text-light-on-surface-variant leading-relaxed">
            Legacy synthetic/circular metrics have been archived under{" "}
            <code className="font-mono">evaluation/baseline/legacy/</code> and are intentionally
            excluded. See <code className="font-mono">evaluation/results/HONEST_EVALUATION_NOTES.md</code>{" "}
            and <code className="font-mono">docs/PRIORITY_RUBRIC.md</code> for the current fairness
            probe and requirements for a full held-out evaluation.
          </p>
        </div>
      ) : (
        <div className="grid gap-3">
          {entries.map(([name, payload]) => (
            <div key={name} className="civic-card p-5 space-y-2.5">
              <div className="flex items-center gap-2 text-sm font-semibold text-light-on-surface">
                <FlaskConical className="w-4 h-4 text-light-primary" />
                <span className="font-mono">{name}</span>
              </div>
              <pre className="text-[11px] civic-well p-4 overflow-x-auto text-light-on-surface leading-relaxed font-mono">
                {JSON.stringify(payload, null, 2)}
              </pre>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
