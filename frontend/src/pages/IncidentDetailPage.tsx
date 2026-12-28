import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, CheckCircle2, Play, RotateCcw, UserPlus } from "lucide-react";
import { Circle, CircleMarker, MapContainer, TileLayer } from "react-leaflet";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { apiFetch, getAuthMeta, getToken } from "../api";

interface IncidentDetailData {
  incident_id: string;
  title: string;
  category: string;
  department: string | null;
  priority: string;
  status: string;
  report_count: number;
  ward_id: string | null;
  latitude: number;
  longitude: number;
  priority_reasons: string[];
  assignee?: string | null;
  eta_at?: string | null;
  resolution_note?: string | null;
  reports: Array<{
    ticket_id: string;
    source: string;
    original_text: string;
    english_translation: string;
    detected_language: string;
    reported_at: string;
    audit_log: Array<Record<string, unknown>>;
  }>;
  nearby_sensors: Array<{
    sensor_id: string;
    sensor_type: string;
    value: number;
    unit: string;
    is_anomaly: boolean;
    latitude: number;
    longitude: number;
  }>;
}

interface TimelineEvent {
  id: string;
  event_type: string;
  actor: string;
  from_status: string | null;
  to_status: string;
  note: string | null;
  created_at: string;
}

const PRIO_BADGE: Record<string, string> = {
  P1: "bg-p1-bg text-p1-text border-p1-border",
  P2: "bg-p2-bg text-p2-text border-p2-border",
  P3: "bg-p3-bg text-p3-text border-p3-border",
  P4: "bg-p4-bg text-p4-text border-p4-border",
};

export function IncidentDetailPage() {
  const { id } = useParams<{ id: string }>();
  const [data, setData] = useState<IncidentDetailData | null>(null);
  const [timeline, setTimeline] = useState<TimelineEvent[]>([]);
  const [assignee, setAssignee] = useState("");
  const [note, setNote] = useState("");
  const [actionMsg, setActionMsg] = useState("");
  const [actionErr, setActionErr] = useState("");

  const { role } = getAuthMeta();
  const canAct = Boolean(getToken()) && ["Admin", "Operator", "Department Officer"].includes(role);

  const load = useCallback(() => {
    if (!id) return;
    apiFetch<IncidentDetailData>(`/incidents/${id}`).then(setData).catch(() => {});
    apiFetch<TimelineEvent[]>(`/incidents/${id}/timeline`).then(setTimeline).catch(() => {});
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);

  const runAction = async (
    action: "assign" | "start" | "resolve" | "close" | "reopen",
    body?: Record<string, unknown>,
  ) => {
    if (!id) return;
    setActionErr("");
    setActionMsg("");
    try {
      await apiFetch(`/incidents/${id}/${action}`, {
        method: "POST",
        body: JSON.stringify(body || {}),
      });
      setActionMsg(`Incident updated (${action}).`);
      setNote("");
      load();
    } catch (e) {
      setActionErr(String(e));
    }
  };

  if (!data) {
    return (
      <div className="civic-card p-8 text-sm text-light-on-surface-variant">
        Loading incident details...
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <Link
        to="/live-ops"
        className="inline-flex items-center gap-1.5 text-xs font-semibold text-light-on-surface-variant hover:text-light-on-surface"
      >
        <ArrowLeft className="w-3.5 h-3.5" />
        Back to Live Ops
      </Link>

      <div className="civic-card p-5 space-y-3">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span
            className={`px-2.5 py-0.5 rounded-full border font-semibold ${
              PRIO_BADGE[data.priority] || PRIO_BADGE.P4
            }`}
          >
            {data.priority}
          </span>
          <span className="px-2.5 py-0.5 rounded-full bg-light-primary-container text-light-primary font-semibold capitalize">
            {data.status.replace(/_/g, " ")}
          </span>
          <span className="px-2.5 py-0.5 rounded-full bg-light-surface-container text-light-on-surface font-semibold">
            {data.category}
          </span>
          <span className="px-2.5 py-0.5 rounded-full bg-light-surface-container text-light-on-surface-variant font-mono">
            Ward {data.ward_id || "-"}
          </span>
          <span className="text-light-on-surface-variant">
            {data.report_count} merged report{data.report_count > 1 ? "s" : ""}
          </span>
          {data.assignee && (
            <span className="text-light-on-surface-variant">
              • Assignee: <strong className="text-light-on-surface">{data.assignee}</strong>
            </span>
          )}
        </div>
        <h1 className="font-headline text-xl font-semibold text-light-on-surface">{data.title}</h1>

        {canAct && (
          <div className="pt-2 border-t border-light-outline-variant space-y-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <input
                className="input-field text-xs py-1.5 w-44"
                placeholder="Crew / assignee name"
                value={assignee}
                onChange={(e) => setAssignee(e.target.value)}
              />
              <button
                type="button"
                disabled={!assignee.trim()}
                onClick={() => void runAction("assign", { assignee: assignee.trim() })}
                className="btn-ghost text-xs disabled:opacity-50"
              >
                <UserPlus className="w-3.5 h-3.5" />
                Assign
              </button>
              <button
                type="button"
                onClick={() => void runAction("start")}
                className="btn-ghost text-xs"
              >
                <Play className="w-3.5 h-3.5" />
                Start work
              </button>
              <input
                className="input-field text-xs py-1.5 flex-1 min-w-[160px]"
                placeholder="Optional note (resolution / reopen reason)"
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
              <button
                type="button"
                onClick={() => void runAction("resolve", { note: note.trim() || "Resolved by field team" })}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-success text-white text-xs font-semibold hover:bg-emerald-800"
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
                Resolve
              </button>
              <button
                type="button"
                onClick={() => void runAction("close")}
                className="btn-ghost text-xs"
              >
                Close
              </button>
              <button
                type="button"
                onClick={() => void runAction("reopen", { note: note.trim() || "Reopened by operator" })}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-p1-bg border border-p1-border text-p1-text text-xs font-semibold hover:bg-red-100"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                Reopen
              </button>
            </div>
            {actionMsg && <div className="text-xs text-success font-medium">{actionMsg}</div>}
            {actionErr && <div className="text-xs text-p1-text font-medium">{actionErr}</div>}
          </div>
        )}
      </div>

      <div className="grid md:grid-cols-2 gap-4">
        <div className="h-72 rounded-2xl overflow-hidden border border-light-outline-variant bg-light-surface">
          <MapContainer center={[data.latitude, data.longitude]} zoom={14} className="h-full w-full">
            <TileLayer url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" />
            <Circle
              center={[data.latitude, data.longitude]}
              radius={500}
              pathOptions={{ color: "#B91C1C", fillOpacity: 0.08 }}
            />
            <CircleMarker
              center={[data.latitude, data.longitude]}
              radius={7}
              pathOptions={{ color: "#B91C1C", fillColor: "#B91C1C", fillOpacity: 0.85 }}
            />
            {data.nearby_sensors.map((s) => (
              <CircleMarker
                key={s.sensor_id}
                center={[s.latitude, s.longitude]}
                radius={5}
                pathOptions={{ color: s.is_anomaly ? "#B91C1C" : "#0284C7" }}
              />
            ))}
          </MapContainer>
        </div>

        <div className="civic-card h-72 p-4">
          <div className="text-xs font-semibold text-light-on-surface mb-3">
            Nearby sensor readings
          </div>
          <ResponsiveContainer width="100%" height="85%">
            <BarChart data={data.nearby_sensors}>
              <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
              <XAxis dataKey="sensor_id" tick={{ fontSize: 10, fill: "#475569" }} />
              <YAxis tick={{ fontSize: 10, fill: "#475569" }} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#FFFFFF",
                  border: "1px solid #E2E8F0",
                  borderRadius: "10px",
                  color: "#0F172A",
                  fontSize: "12px",
                }}
              />
              <Bar dataKey="value" fill="#6D28D9" radius={[6, 6, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Lifecycle Timeline */}
      <div className="civic-card p-5 space-y-3">
        <h2 className="text-sm font-headline font-semibold text-light-on-surface">
          Lifecycle timeline
        </h2>
        {timeline.length === 0 ? (
          <p className="text-xs text-light-on-surface-variant">
            No lifecycle events recorded yet.
          </p>
        ) : (
          <ol className="space-y-2 border-l-2 border-light-outline-variant pl-3.5 text-xs">
            {timeline.map((ev) => (
              <li key={ev.id} className="space-y-0.5">
                <div className="font-semibold text-light-on-surface">
                  {ev.event_type.replace(/_/g, " ")} →{" "}
                  <span className="text-light-primary">{ev.to_status}</span>
                  <span className="font-normal text-light-on-surface-variant ml-2 font-mono text-[11px]">
                    {ev.actor} • {new Date(ev.created_at).toLocaleString()}
                  </span>
                </div>
                {ev.note && <div className="text-light-on-surface-variant">{ev.note}</div>}
              </li>
            ))}
          </ol>
        )}
      </div>

      <div className="civic-card p-5 space-y-3">
        <h2 className="text-sm font-headline font-semibold text-light-on-surface">
          Merged reports &amp; audit trail
        </h2>
        <div className="space-y-2.5">
          {data.reports.map((r) => (
            <div key={r.ticket_id} className="civic-well p-3.5 text-xs space-y-1.5">
              <div className="flex flex-wrap items-center gap-2 text-[11px] text-light-on-surface-variant font-mono">
                <span>{r.ticket_id}</span>
                <span className="px-2 py-0.5 rounded-full bg-light-primary-container text-light-on-primary-container font-semibold font-body">
                  via {r.source}
                </span>
                <span className="px-2 py-0.5 rounded-full bg-info-bg text-info uppercase font-semibold">
                  {r.detected_language}
                </span>
                <span>{r.reported_at}</span>
              </div>
              <div className="text-light-on-surface">
                <strong className="text-light-on-surface-variant">Original:</strong> {r.original_text}
              </div>
              <div className="text-light-on-surface">
                <strong className="text-light-primary">English:</strong> {r.english_translation}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
