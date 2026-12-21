import { useEffect, useState } from "react";
import { CircleMarker, MapContainer, TileLayer, Tooltip } from "react-leaflet";
import { apiFetch } from "../api";
import type { Incident } from "../types";

const PRIORITY_COLORS: Record<string, string> = {
  P1: "#B91C1C",
  P2: "#C2410C",
  P3: "#1D4ED8",
  P4: "#475569",
};

function slaLabel(inc: Incident): { text: string; breached: boolean } {
  const created = new Date(inc.created_at).getTime();
  const limitHrs =
    inc.priority === "P1" ? 2 : inc.priority === "P2" ? 4 : inc.priority === "P3" ? 24 : 48;
  const remainingMin = Math.round((created + limitHrs * 3600_000 - Date.now()) / 60_000);
  if (remainingMin < 0) {
    return { text: `BREACHED (${Math.abs(remainingMin)}m)`, breached: true };
  }
  const h = Math.floor(remainingMin / 60);
  const m = remainingMin % 60;
  return { text: `Due ${h}h ${m}m`, breached: false };
}

export function DepartmentViewPage() {
  const [depts, setDepts] = useState<Array<{ department: string; open_count: number }>>([]);
  const [selectedDept, setSelectedDept] = useState("water_sanitation");
  const [queue, setQueue] = useState<Incident[]>([]);

  useEffect(() => {
    apiFetch<Array<{ department: string; open_count: number }>>("/departments")
      .then(setDepts)
      .catch(() => {});
  }, []);

  useEffect(() => {
    apiFetch<Incident[]>(`/incidents?department=${selectedDept}`)
      .then(setQueue)
      .catch(() => {});
  }, [selectedDept]);

  return (
    <div className="space-y-5">
      <div>
        <h1 className="font-headline text-2xl font-semibold text-light-on-surface">
          Departments
        </h1>
        <p className="text-xs text-light-on-surface-variant mt-0.5">
          Open incidents routed per department with SLA countdowns and map positions.
        </p>
      </div>

      <div className="flex flex-wrap gap-2">
        {depts.map((d) => (
          <button
            key={d.department}
            onClick={() => setSelectedDept(d.department)}
            className={`px-4 py-2 rounded-full text-xs font-semibold border transition duration-150 ${
              selectedDept === d.department
                ? "bg-light-secondary text-light-on-secondary border-light-secondary"
                : "bg-light-surface text-light-on-surface-variant border-light-outline-variant hover:bg-light-surface-container"
            }`}
          >
            {d.department}{" "}
            <span
              className={`ml-1.5 px-1.5 py-0.5 rounded-full text-[10px] font-mono ${
                selectedDept === d.department
                  ? "bg-white/20 text-white"
                  : "bg-light-surface-container text-light-on-surface"
              }`}
            >
              {d.open_count}
            </span>
          </button>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="h-[480px] rounded-2xl overflow-hidden border border-light-outline-variant bg-light-surface">
          <MapContainer center={[17.704, 83.300]} zoom={12} className="h-full w-full">
            <TileLayer url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" />
            {queue.map((inc) => (
              <CircleMarker
                key={inc.incident_id}
                center={[inc.latitude, inc.longitude]}
                radius={Math.min(14, 5 + inc.report_count * 2)}
                pathOptions={{
                  color: PRIORITY_COLORS[inc.priority] || "#475569",
                  fillColor: PRIORITY_COLORS[inc.priority] || "#475569",
                  fillOpacity: 0.78,
                }}
              >
                <Tooltip>
                  {inc.priority} • {inc.title.slice(0, 50)}
                </Tooltip>
              </CircleMarker>
            ))}
          </MapContainer>
        </div>

        <div className="civic-card p-3 space-y-2 max-h-[480px] overflow-y-auto">
          {queue.length === 0 ? (
            <div className="p-10 text-center text-xs text-light-on-surface-variant">
              No open tickets for {selectedDept}.
            </div>
          ) : (
            queue.map((inc) => {
              const sla = slaLabel(inc);
              return (
                <div
                  key={inc.incident_id}
                  className="civic-well p-3.5 flex justify-between items-start gap-3 text-xs bg-light-surface hover:bg-light-surface-container-low transition"
                >
                  <div className="space-y-1">
                    <div className="font-semibold text-light-on-surface">
                      <span className="text-light-primary font-mono mr-1.5">{inc.priority}</span>
                      {inc.title}
                    </div>
                    <div className="text-[11px] text-light-on-surface-variant font-mono">
                      Ward {inc.ward_id || "-"} • {inc.status} • {inc.report_count} report
                      {inc.report_count > 1 ? "s" : ""}
                    </div>
                  </div>
                  <span
                    className={`px-2.5 py-1 rounded-full font-mono text-[10px] font-semibold whitespace-nowrap border ${
                      sla.breached
                        ? "bg-p1-bg text-p1-text border-p1-border"
                        : "bg-warning-bg text-warning border-amber-200"
                    }`}
                  >
                    {sla.text}
                  </span>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
