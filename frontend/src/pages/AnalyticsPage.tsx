import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { apiFetch } from "../api";
import type { Incident } from "../types";

interface TicketRow {
  detected_language: string;
  category: string | null;
  ward_id: string | null;
}

interface EvalPayload {
  phase4_rag?: {
    settings_comparison?: {
      hybrid_reranked?: { overall?: { routing_accuracy?: number } };
    };
  };
  phase5_priority?: {
    rules?: { p1_recall?: number };
  };
  phase8_system_and_fairness?: {
    estimated_cost_per_ticket_usd?: number;
  };
}

const CHART_COLORS = ["#6D28D9", "#0284C7", "#15803D", "#C2410C", "#0F172A", "#B91C1C"];

const TOOLTIP_STYLE = {
  backgroundColor: "#FFFFFF",
  border: "1px solid #E2E8F0",
  borderRadius: "10px",
  color: "#0F172A",
  fontSize: "12px",
  boxShadow: "0 10px 25px -5px rgba(15, 23, 42, 0.08)",
};

export function AnalyticsPage() {
  const [tickets, setTickets] = useState<TicketRow[]>([]);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [evals, setEvals] = useState<EvalPayload>({});

  useEffect(() => {
    apiFetch<TicketRow[]>("/tickets?limit=500").then(setTickets).catch(() => {});
    apiFetch<Incident[]>("/incidents?limit=1000").then(setIncidents).catch(() => {});
    apiFetch<EvalPayload>("/evaluation").then(setEvals).catch(() => {});
  }, []);

  const byLang: Record<string, number> = {};
  const byCat: Record<string, number> = {};
  const byWard: Record<string, number> = {};
  tickets.forEach((t) => {
    byLang[t.detected_language] = (byLang[t.detected_language] || 0) + 1;
    const c = t.category || "unknown";
    byCat[c] = (byCat[c] || 0) + 1;
    if (t.ward_id) byWard[t.ward_id] = (byWard[t.ward_id] || 0) + 1;
  });

  const langData = Object.entries(byLang).map(([name, count]) => ({ name, count }));
  const catData = Object.entries(byCat).map(([name, count]) => ({ name, count }));
  const wardData = Object.entries(byWard)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([name, count]) => ({ name, count }));

  const routingAcc =
    evals.phase4_rag?.settings_comparison?.hybrid_reranked?.overall?.routing_accuracy;
  const p1Recall = evals.phase5_priority?.rules?.p1_recall;
  const costPerTicket = evals.phase8_system_and_fairness?.estimated_cost_per_ticket_usd;
  const dupRate =
    tickets.length > 0 ? Math.max(0, (tickets.length - incidents.length) / tickets.length) : 0;

  return (
    <div className="space-y-5">
      <div>
        <h1 className="font-headline text-2xl font-semibold text-light-on-surface">Analytics</h1>
        <p className="text-xs text-light-on-surface-variant mt-0.5">
          Volume distributions across languages, categories, and municipal wards.
        </p>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-xs">
        <div className="civic-card p-4">
          <div className="text-xs font-medium text-light-on-surface-variant">Routing accuracy</div>
          <div className="text-3xl font-headline font-semibold text-success mt-1 font-mono tabular-nums">
            {routingAcc !== undefined ? `${(routingAcc * 100).toFixed(1)}%` : "—"}
          </div>
        </div>
        <div className="civic-card p-4">
          <div className="text-xs font-medium text-light-on-surface-variant">P1 recall</div>
          <div className="text-3xl font-headline font-semibold text-success mt-1 font-mono tabular-nums">
            {p1Recall !== undefined ? `${(p1Recall * 100).toFixed(1)}%` : "—"}
          </div>
        </div>
        <div className="civic-card p-4">
          <div className="text-xs font-medium text-light-on-surface-variant">Duplicate merge rate</div>
          <div className="text-3xl font-headline font-semibold text-info mt-1 font-mono tabular-nums">
            {(dupRate * 100).toFixed(1)}%
          </div>
        </div>
        <div className="civic-card p-4">
          <div className="text-xs font-medium text-light-on-surface-variant">Est. cost / ticket</div>
          <div className="text-3xl font-headline font-semibold text-light-primary mt-1 font-mono tabular-nums">
            {costPerTicket !== undefined ? `$${costPerTicket.toFixed(5)}` : "—"}
          </div>
        </div>
      </div>

      <div className="grid md:grid-cols-2 gap-4">
        <div className="civic-card h-72 p-5">
          <div className="text-xs font-semibold text-light-on-surface mb-3">Volume by language</div>
          <ResponsiveContainer width="100%" height="85%">
            <BarChart data={langData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
              <XAxis dataKey="name" tick={{ fill: "#475569", fontSize: 11 }} />
              <YAxis tick={{ fill: "#475569", fontSize: 11 }} />
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Bar dataKey="count" radius={[6, 6, 0, 0]}>
                {langData.map((_, i) => (
                  <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>

        <div className="civic-card h-72 p-5">
          <div className="text-xs font-semibold text-light-on-surface mb-3">Volume by category</div>
          <ResponsiveContainer width="100%" height="85%">
            <BarChart data={catData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
              <XAxis dataKey="name" tick={{ fill: "#475569", fontSize: 10 }} />
              <YAxis tick={{ fill: "#475569", fontSize: 11 }} />
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Bar dataKey="count" radius={[6, 6, 0, 0]}>
                {catData.map((_, i) => (
                  <Cell key={i} fill={CHART_COLORS[(i + 1) % CHART_COLORS.length]} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="civic-card h-72 p-5">
        <div className="text-xs font-semibold text-light-on-surface mb-3">Volume by ward</div>
        <ResponsiveContainer width="100%" height="85%">
          <BarChart data={wardData}>
            <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
            <XAxis dataKey="name" tick={{ fill: "#475569", fontSize: 11 }} />
            <YAxis tick={{ fill: "#475569", fontSize: 11 }} />
            <Tooltip contentStyle={TOOLTIP_STYLE} />
            <Bar dataKey="count" fill="#6D28D9" radius={[6, 6, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
