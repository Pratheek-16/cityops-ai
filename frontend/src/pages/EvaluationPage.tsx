import { useEffect, useState } from "react";
import { ExternalLink, FlaskConical } from "lucide-react";
import { apiFetch } from "../api";

export function EvaluationPage() {
  const [results, setResults] = useState<Record<string, unknown>>({});

  useEffect(() => {
    apiFetch<Record<string, unknown>>("/evaluation").then(setResults).catch(() => {});
  }, []);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-headline text-2xl font-semibold text-light-on-surface">
            Evaluation &amp; traces
          </h1>
          <p className="text-xs text-light-on-surface-variant mt-0.5">
            Per-language evaluation harness outputs across classification, deduplication, RAG, priority, and fairness.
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

      <div className="grid gap-3">
        {Object.entries(results).map(([name, payload]) => (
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
    </div>
  );
}
