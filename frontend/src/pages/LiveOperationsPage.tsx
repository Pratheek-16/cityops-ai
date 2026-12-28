import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  Clock,
  ExternalLink,
  Filter,
  Flame,
  Layers,
  Radio,
  ShieldAlert,
} from "lucide-react";
import { apiFetch, buildWebSocketUrl, fetchWebSocketTicket, getToken } from "../api";
import { OperationsMap } from "../components/OperationsMap";
import type { Incident, SensitivePlace, SensorReading } from "../types";

const PRIO_BADGE: Record<string, string> = {
  P1: "bg-p1-bg text-p1-text border-p1-border",
  P2: "bg-p2-bg text-p2-text border-p2-border",
  P3: "bg-p3-bg text-p3-text border-p3-border",
  P4: "bg-p4-bg text-p4-text border-p4-border",
};

export function LiveOperationsPage() {
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [wardsGeo, setWardsGeo] = useState<GeoJSON.FeatureCollection | null>(null);
  const [sensors, setSensors] = useState<SensorReading[]>([]);
  const [places, setPlaces] = useState<SensitivePlace[]>([]);
  const [selected, setSelected] = useState<Incident | null>(null);
  const [liveEvents, setLiveEvents] = useState<string[]>([]);
  const [wsConnected, setWsConnected] = useState(false);

  const [filters, setFilters] = useState({
    category: "",
    priority: "",
    department: "",
    status: "",
    language: "",
    ward_id: "",
    hours: "24",
    bbox: "",
  });

  const [layers, setLayers] = useState({
    incidents: true,
    heatmap: false,
    wards: true,
    sensors: true,
    sensitive: true,
  });

  const loadIncidents = useCallback(async () => {
    const params = new URLSearchParams();
    Object.entries(filters).forEach(([k, v]) => {
      if (v) params.set(k, v);
    });
    const data = await apiFetch<Incident[]>(`/incidents?${params.toString()}`);
    setIncidents(data);
  }, [filters]);

  useEffect(() => {
    loadIncidents().catch(() => {});
  }, [loadIncidents]);

  useEffect(() => {
    apiFetch<GeoJSON.FeatureCollection>("/geo/wards").then(setWardsGeo).catch(() => {});
    apiFetch<SensorReading[]>("/sensors").then(setSensors).catch(() => {});
    apiFetch<SensitivePlace[]>("/geo/sensitive-places").then(setPlaces).catch(() => {});
  }, []);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let cancelled = false;
    let attempt = 0;

    const connect = async () => {
      if (cancelled) return;
      if (!getToken()) {
        setWsConnected(false);
        return;
      }
      try {
        const ticket = await fetchWebSocketTicket("staff");
        if (cancelled) return;
        ws = new WebSocket(buildWebSocketUrl(ticket));
        ws.onopen = () => {
          attempt = 0;
          setWsConnected(true);
        };
        ws.onclose = () => {
          setWsConnected(false);
          if (!cancelled) {
            const delay = Math.min(30_000, 1000 * 2 ** attempt);
            attempt += 1;
            reconnectTimer = setTimeout(connect, delay);
          }
        };
        ws.onerror = () => setWsConnected(false);
        ws.onmessage = (ev) => {
          setLiveEvents((prev) => [ev.data, ...prev].slice(0, 8));
          loadIncidents().catch(() => {});
        };
      } catch {
        setWsConnected(false);
      }
    };

    connect();
    return () => {
      cancelled = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      ws?.close();
    };
  }, [loadIncidents]);

  const p1Count = incidents.filter((i) => i.priority === "P1").length;
  const openCount = incidents.filter((i) => i.status !== "resolved").length;
  const anomalyCount = sensors.filter((s) => s.is_anomaly).length;

  return (
    <div className="space-y-5">
      {/* Page Header */}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-headline text-2xl font-semibold text-light-on-surface">
            Live Operations
          </h1>
          <p className="text-xs text-light-on-surface-variant mt-0.5">
            Real-time municipal incidents, ward choropleth, sample sensors, and sensitive places.
          </p>
        </div>
        <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-light-surface border border-light-outline-variant text-[11px] font-medium">
          <Radio
            className={`w-3 h-3 ${wsConnected ? "text-success animate-pulse" : "text-slate-400"}`}
          />
          <span className={wsConnected ? "text-success" : "text-light-on-surface-variant"}>
            {wsConnected ? "Live WebSocket connected" : "Polling / syncing"}
          </span>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="civic-card p-4 flex items-center justify-between">
          <div>
            <div className="text-xs font-medium text-light-on-surface-variant">Open incidents</div>
            <div className="text-3xl font-headline font-semibold text-light-on-surface mt-1 font-mono tabular-nums">
              {openCount}
            </div>
          </div>
          <div className="p-2.5 rounded-xl bg-info-bg text-info border border-sky-200">
            <ShieldAlert className="w-5 h-5" />
          </div>
        </div>

        <div className="civic-card p-4 flex items-center justify-between border-p1-border bg-p1-bg/40">
          <div>
            <div className="text-xs font-medium text-p1-text">P1 critical</div>
            <div className="text-3xl font-headline font-semibold text-p1-text mt-1 font-mono tabular-nums">
              {p1Count}
            </div>
          </div>
          <div className="p-2.5 rounded-xl bg-p1-bg text-p1-text border border-p1-border">
            <Flame className="w-5 h-5" />
          </div>
        </div>

        <div className="civic-card p-4 flex items-center justify-between">
          <div>
            <div className="text-xs font-medium text-light-on-surface-variant">Avg routing time</div>
            <div className="text-3xl font-headline font-semibold text-success mt-1 font-mono tabular-nums">
              1.4s
            </div>
          </div>
          <div className="p-2.5 rounded-xl bg-success-bg text-success border border-emerald-200">
            <Clock className="w-5 h-5" />
          </div>
        </div>

        <div className="civic-card p-4 flex items-center justify-between">
          <div>
            <div className="text-xs font-medium text-light-on-surface-variant">Sensor anomalies</div>
            <div className="text-3xl font-headline font-semibold text-warning mt-1 font-mono tabular-nums">
              {anomalyCount}
            </div>
          </div>
          <div className="p-2.5 rounded-xl bg-warning-bg text-warning border border-amber-200">
            <AlertTriangle className="w-5 h-5" />
          </div>
        </div>
      </div>

      {/* Filters & Layer Toggles */}
      <div className="civic-card p-3 flex flex-wrap gap-2 items-center text-xs">
        <div className="flex items-center gap-1.5 text-light-on-surface-variant pr-2 border-r border-light-outline-variant">
          <Filter className="w-3.5 h-3.5" />
          <span className="font-semibold">Filters</span>
        </div>
        <select
          className="input-field py-1.5"
          value={filters.priority}
          onChange={(e) => setFilters({ ...filters, priority: e.target.value })}
        >
          <option value="">All priorities</option>
          {["P1", "P2", "P3", "P4"].map((p) => (
            <option key={p} value={p}>
              {p}
            </option>
          ))}
        </select>
        <select
          className="input-field py-1.5"
          value={filters.category}
          onChange={(e) => setFilters({ ...filters, category: e.target.value })}
        >
          <option value="">All categories</option>
          {[
            "water_sanitation",
            "roads_transport",
            "fire_emergency",
            "electrical_power",
            "solid_waste",
          ].map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
        <select
          className="input-field py-1.5"
          value={filters.department}
          onChange={(e) => setFilters({ ...filters, department: e.target.value })}
        >
          <option value="">All departments</option>
          {[
            "water_sanitation",
            "roads_transport",
            "fire_emergency",
            "electrical_power",
            "solid_waste",
            "escalated",
          ].map((d) => (
            <option key={d} value={d}>
              {d}
            </option>
          ))}
        </select>
        <select
          className="input-field py-1.5"
          value={filters.status}
          onChange={(e) => setFilters({ ...filters, status: e.target.value })}
        >
          <option value="">All statuses</option>
          {["open", "in_review", "dispatched", "resolved", "escalated"].map((st) => (
            <option key={st} value={st}>
              {st}
            </option>
          ))}
        </select>
        <select
          className="input-field py-1.5"
          value={filters.language}
          onChange={(e) => setFilters({ ...filters, language: e.target.value })}
        >
          <option value="">All languages</option>
          {["en", "te", "hi", "mixed"].map((l) => (
            <option key={l} value={l}>
              {l}
            </option>
          ))}
        </select>
        <select
          className="input-field py-1.5"
          value={filters.hours}
          onChange={(e) => setFilters({ ...filters, hours: e.target.value })}
        >
          <option value="1">Last 1h</option>
          <option value="24">Last 24h</option>
          <option value="168">Last 7 days</option>
        </select>
        {filters.ward_id && (
          <button
            className="bg-light-primary-container text-light-on-primary-container border border-light-primary/25 px-3 py-1 rounded-full font-semibold hover:opacity-85 transition"
            onClick={() => setFilters({ ...filters, ward_id: "" })}
          >
            Ward: {filters.ward_id} ×
          </button>
        )}

        <div className="ml-auto flex flex-wrap items-center gap-1.5">
          <span className="flex items-center gap-1 text-light-on-surface-variant pr-1">
            <Layers className="w-3.5 h-3.5" />
          </span>
          {(Object.keys(layers) as Array<keyof typeof layers>).map((k) => (
            <button
              key={k}
              onClick={() => setLayers({ ...layers, [k]: !layers[k] })}
              className={`px-3 py-1 rounded-full border text-[11px] capitalize font-semibold transition duration-150 ${
                layers[k]
                  ? "bg-light-secondary text-light-on-secondary border-light-secondary"
                  : "bg-light-surface text-light-on-surface-variant border-light-outline-variant hover:bg-light-surface-container"
              }`}
            >
              {k}
            </button>
          ))}
        </div>
      </div>

      {/* Map + Incident Feed */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 h-[560px]">
        <div className="lg:col-span-2 h-full">
          <OperationsMap
            incidents={incidents}
            wardsGeoJson={wardsGeo}
            sensors={sensors}
            sensitivePlaces={places}
            layers={layers}
            onSelectIncident={setSelected}
            onSelectWard={(wid) => setFilters({ ...filters, ward_id: wid })}
            onBboxChange={(bbox) => setFilters((f) => ({ ...f, bbox }))}
          />
        </div>

        <div className="civic-card h-full flex flex-col overflow-hidden">
          <div className="px-4 py-3 border-b border-light-outline-variant flex items-center justify-between bg-light-surface-container-low">
            <div className="text-xs font-semibold text-light-on-surface">
              Filtered incidents ({incidents.length})
            </div>
            <span className="text-[11px] font-mono text-light-on-surface-variant">
              {incidents.length > 0 ? "Sorted by latest" : "Empty"}
            </span>
          </div>

          <div className="flex-1 overflow-y-auto p-3 space-y-2.5">
            {selected && (
              <div className="rounded-xl bg-light-primary-container/50 border border-light-primary/25 p-3.5 space-y-2.5">
                <div className="flex justify-between items-center">
                  <span
                    className={`text-[11px] font-semibold px-2 py-0.5 rounded-full border ${
                      PRIO_BADGE[selected.priority] || PRIO_BADGE.P4
                    }`}
                  >
                    {selected.priority} • {selected.report_count} report
                    {selected.report_count > 1 ? "s" : ""}
                  </span>
                  <button
                    className="text-[11px] font-semibold text-light-on-surface-variant hover:text-light-on-surface"
                    onClick={() => setSelected(null)}
                  >
                    Close
                  </button>
                </div>
                <div className="font-semibold text-sm text-light-on-surface leading-snug">
                  {selected.title}
                </div>
                <div className="flex flex-wrap gap-1.5 text-[11px]">
                  <span className="px-2 py-0.5 rounded-full bg-light-surface border border-light-outline-variant text-light-on-surface-variant">
                    {selected.department || "unassigned"}
                  </span>
                  <span className="px-2 py-0.5 rounded-full bg-light-surface border border-light-outline-variant text-light-on-surface-variant font-mono">
                    Ward {selected.ward_id || "-"}
                  </span>
                  <span className="px-2 py-0.5 rounded-full bg-light-surface border border-light-outline-variant text-light-on-surface-variant capitalize">
                    {selected.status}
                  </span>
                </div>
                {selected.cited_policy && (
                  <div className="text-[11px] bg-light-surface border border-light-outline-variant text-light-on-surface p-2.5 rounded-lg">
                    <span className="font-mono font-semibold text-light-primary">
                      {selected.cited_policy.policy_id}
                    </span>{" "}
                    — {selected.cited_policy.section}
                  </div>
                )}
                {selected.priority_reasons.length > 0 && (
                  <ul className="text-[11px] text-light-on-surface-variant list-disc pl-4 space-y-0.5">
                    {selected.priority_reasons.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                )}
                <Link
                  to={`/incidents/${selected.incident_id}`}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-light-primary hover:underline"
                >
                  Open incident detail <ExternalLink className="w-3 h-3" />
                </Link>
              </div>
            )}

            {incidents.length === 0 ? (
              <div className="text-center py-10 text-xs text-light-on-surface-variant">
                No incidents match the active filters.
              </div>
            ) : (
              incidents.map((inc) => (
                <div
                  key={inc.incident_id}
                  onClick={() => setSelected(inc)}
                  className={`p-3 rounded-xl border cursor-pointer transition duration-150 text-xs space-y-1.5 ${
                    selected?.incident_id === inc.incident_id
                      ? "bg-light-primary-container/50 border-light-primary/40"
                      : "bg-light-surface border-light-outline-variant hover:bg-light-surface-container-low"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold ${
                        PRIO_BADGE[inc.priority] || PRIO_BADGE.P4
                      }`}
                    >
                      {inc.priority}
                    </span>
                    <span className="text-light-on-surface font-semibold truncate flex-1">
                      {inc.category}
                    </span>
                    <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-light-surface-container text-light-on-surface-variant">
                      {inc.ward_id || "-"}
                    </span>
                  </div>
                  <div className="text-light-on-surface-variant line-clamp-2 leading-relaxed">
                    {inc.title}
                  </div>
                  <div className="flex justify-between text-[10px] text-light-outline font-mono">
                    <span>
                      {inc.report_count} report{inc.report_count > 1 ? "s" : ""}
                    </span>
                    <span className="capitalize font-body">{inc.status}</span>
                  </div>
                </div>
              ))
            )}
          </div>

          {liveEvents.length > 0 && (
            <div className="px-4 py-2 border-t border-light-outline-variant bg-success-bg text-[11px] text-success font-medium flex items-center justify-between">
              <span>Live WebSocket events</span>
              <span className="font-mono font-semibold">{liveEvents.length}</span>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
