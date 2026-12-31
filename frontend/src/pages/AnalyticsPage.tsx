import { useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";
import {
  Activity,
  AlertTriangle,
  Building2,
  CalendarDays,
  CheckCircle2,
  Clock3,
  FileText,
  Languages,
  MapPin,
  RefreshCw,
  ShieldAlert,
  Ticket,
  TrendingUp,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Label,
  LabelList,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiFetch } from "../api";

interface CountItem {
  name: string;
  count: number;
}

interface DailyActivity {
  name: string;
  tickets: number;
  incidents: number;
}

interface AnalyticsSummary {
  ticket_count: number;
  incident_count: number;
  pending_reviews: number;
  unresolved_incidents: number;
  p1_incidents: number;
  daily_activity: DailyActivity[];
  by_language: CountItem[];
  by_category: CountItem[];
  by_ward: CountItem[];
  by_channel: CountItem[];
  by_priority: CountItem[];
  by_status: CountItem[];
  by_department: CountItem[];
}

type RangeDays = 7 | 30 | 90;

const CHART_COLORS = ["#6D28D9", "#0284C7", "#059669", "#EA580C", "#DB2777", "#475569"];
const PRIORITY_COLORS: Record<string, string> = {
  P1: "#DC2626",
  P2: "#EA580C",
  P3: "#D97706",
  P4: "#059669",
  unknown: "#64748B",
};

const TOOLTIP_STYLE = {
  backgroundColor: "#FFFFFF",
  border: "1px solid #E2E8F0",
  borderRadius: "12px",
  color: "#0F172A",
  fontSize: "12px",
  boxShadow: "0 12px 30px -8px rgba(15, 23, 42, 0.18)",
};

function formatLabel(value: string): string {
  return value
    .replace(/_/g, " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function formatDay(value: string): string {
  return new Date(`${value}T00:00:00`).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  });
}

function MetricCard({
  label,
  value,
  hint,
  icon: Icon,
  tone,
}: {
  label: string;
  value: number;
  hint: string;
  icon: LucideIcon;
  tone: string;
}) {
  return (
    <article className="group rounded-3xl border border-slate-200/80 bg-white p-5 shadow-sm transition duration-200 hover:-translate-y-1 hover:shadow-lg">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="text-xs font-semibold uppercase tracking-[0.12em] text-slate-500">
            {label}
          </div>
          <div className="mt-3 font-mono text-3xl font-semibold tracking-tight text-slate-950 tabular-nums">
            {value.toLocaleString()}
          </div>
        </div>
        <div className={`grid h-11 w-11 shrink-0 place-items-center rounded-2xl ${tone}`}>
          <Icon className="h-5 w-5" />
        </div>
      </div>
      <div className="mt-4 border-t border-slate-100 pt-3 text-[11px] text-slate-500">{hint}</div>
    </article>
  );
}

function Panel({
  title,
  subtitle,
  icon: Icon,
  children,
  className = "",
}: {
  title: string;
  subtitle: string;
  icon: LucideIcon;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      className={`civic-card rounded-3xl border border-slate-200/80 bg-white p-5 shadow-sm ${className}`}
    >
      <div className="mb-4 flex items-start gap-3">
        <div className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-slate-100 text-slate-600">
          <Icon className="h-4 w-4" />
        </div>
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
          <p className="mt-0.5 text-[11px] text-slate-500">{subtitle}</p>
        </div>
      </div>
      {children}
    </section>
  );
}

function HorizontalBars({
  data,
  color,
  emptyLabel,
}: {
  data: CountItem[];
  color: string;
  emptyLabel: string;
}) {
  const visible = data.slice(0, 10);
  const gradientId = `bar-gradient-${color.replace("#", "")}`;

  if (visible.length === 0) {
    return (
      <div className="grid h-[250px] place-items-center rounded-2xl bg-slate-50 text-xs text-slate-500">
        {emptyLabel}
      </div>
    );
  }

  return (
    <ResponsiveContainer width="100%" height={260}>
      <BarChart
        data={visible}
        layout="vertical"
        margin={{ top: 4, right: 30, bottom: 4, left: 4 }}
      >
        <defs>
          <linearGradient id={gradientId} x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor={color} stopOpacity={0.65} />
            <stop offset="100%" stopColor={color} />
          </linearGradient>
        </defs>
        <CartesianGrid horizontal={false} stroke="#E8EDF4" />
        <XAxis
          type="number"
          allowDecimals={false}
          axisLine={false}
          tickLine={false}
          tick={{ fill: "#64748B", fontSize: 10 }}
        />
        <YAxis
          type="category"
          dataKey="name"
          width={112}
          axisLine={false}
          tickLine={false}
          tickFormatter={formatLabel}
          tick={{ fill: "#475569", fontSize: 10 }}
        />
        <Tooltip
          contentStyle={TOOLTIP_STYLE}
          labelFormatter={(label) => formatLabel(String(label))}
          formatter={(value) => [Number(value).toLocaleString(), "Records"]}
        />
        <Bar
          dataKey="count"
          name="Records"
          fill={`url(#${gradientId})`}
          radius={[0, 7, 7, 0]}
          barSize={15}
        >
          <LabelList
            dataKey="count"
            position="right"
            formatter={(value: number | string) => Number(value).toLocaleString()}
            fill="#475569"
            fontSize={10}
          />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

function DonutChart({
  data,
  total,
  palette,
  emptyLabel,
}: {
  data: CountItem[];
  total: number;
  palette?: Record<string, string>;
  emptyLabel: string;
}) {
  if (data.length === 0) {
    return (
      <div className="grid h-[260px] place-items-center rounded-2xl bg-slate-50 text-xs text-slate-500">
        {emptyLabel}
      </div>
    );
  }

  return (
    <ResponsiveContainer width="100%" height={260}>
      <PieChart>
        <Pie
          data={data}
          dataKey="count"
          nameKey="name"
          cx="50%"
          cy="46%"
          innerRadius={66}
          outerRadius={96}
          paddingAngle={3}
          stroke="none"
        >
          <Label
            value={total.toLocaleString()}
            position="center"
            fill="#0F172A"
            fontSize={24}
            fontWeight={700}
          />
          {data.map((item, index) => (
            <Cell
              key={item.name}
              fill={palette?.[item.name] || CHART_COLORS[index % CHART_COLORS.length]}
            />
          ))}
        </Pie>
        <Tooltip
          contentStyle={TOOLTIP_STYLE}
          formatter={(value, name) => [Number(value).toLocaleString(), formatLabel(String(name))]}
        />
        <Legend
          verticalAlign="bottom"
          iconType="circle"
          iconSize={8}
          formatter={(value) => (
            <span className="text-[11px] text-slate-600">{formatLabel(String(value))}</span>
          )}
        />
      </PieChart>
    </ResponsiveContainer>
  );
}

export function AnalyticsPage() {
  const [summary, setSummary] = useState<AnalyticsSummary | null>(null);
  const [days, setDays] = useState<RangeDays>(30);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const result = await apiFetch<AnalyticsSummary>(`/analytics/summary?days=${days}`);
      setSummary(result);
      setUpdatedAt(new Date());
    } catch (reason) {
      setError(String(reason));
    } finally {
      setLoading(false);
    }
  }, [days]);

  useEffect(() => {
    void loadSummary();
  }, [loadSummary]);

  if (!summary && loading) {
    return (
      <div className="space-y-5">
        <div className="h-44 animate-pulse rounded-3xl bg-slate-200" />
        <div className="grid grid-cols-2 gap-4 xl:grid-cols-5">
          {Array.from({ length: 5 }, (_, index) => (
            <div key={index} className="h-32 animate-pulse rounded-3xl bg-slate-200" />
          ))}
        </div>
        <div className="h-80 animate-pulse rounded-3xl bg-slate-200" />
      </div>
    );
  }

  if (!summary) {
    return (
      <div className="civic-card flex flex-wrap items-center justify-between gap-4 rounded-3xl border border-red-200 bg-red-50 p-6 text-sm text-red-800">
        <span>Could not load analytics: {error}</span>
        <button onClick={() => void loadSummary()} className="btn-ghost">
          Try again
        </button>
      </div>
    );
  }

  const priorities = [...summary.by_priority].sort((a, b) => a.name.localeCompare(b.name));
  const statusTotal = summary.by_status.reduce((sum, item) => sum + item.count, 0);
  const channelTotal = summary.by_channel.reduce((sum, item) => sum + item.count, 0);

  return (
    <div className="space-y-6 pb-6">
      <header className="relative isolate overflow-hidden rounded-[28px] bg-gradient-to-br from-slate-950 via-indigo-950 to-violet-950 p-6 text-white shadow-xl md:p-8">
        <div className="pointer-events-none absolute -right-14 -top-20 -z-10 h-64 w-64 rounded-full bg-fuchsia-500/30 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-28 left-1/3 -z-10 h-64 w-64 rounded-full bg-cyan-400/20 blur-3xl" />
        <div className="flex flex-col justify-between gap-7 xl:flex-row xl:items-end">
          <div className="max-w-2xl">
            <div className="mb-4 inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/10 px-3 py-1.5 text-[10px] font-semibold uppercase tracking-[0.2em] text-indigo-100">
              <Activity className="h-3.5 w-3.5 text-cyan-300" />
              City operations intelligence
            </div>
            <h1 className="font-headline text-3xl font-semibold tracking-tight md:text-4xl">
              Analytics overview
            </h1>
            <p className="mt-2 max-w-xl text-sm leading-6 text-indigo-100/80">
              See complaint flow, operational pressure, and service patterns across the city.
              Counts are computed from the records available to your account.
            </p>
          </div>

          <div className="flex flex-wrap items-end gap-2">
            <label className="flex flex-col gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-indigo-100/70">
              Trend window
              <span className="relative">
                <CalendarDays className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-indigo-100" />
                <select
                  value={days}
                  onChange={(event) => setDays(Number(event.target.value) as RangeDays)}
                  className="h-11 appearance-none rounded-xl border border-white/15 bg-white/10 py-2 pl-9 pr-9 text-sm font-medium normal-case tracking-normal text-white outline-none transition focus:border-cyan-300"
                >
                  <option value={7} className="text-slate-900">Last 7 days</option>
                  <option value={30} className="text-slate-900">Last 30 days</option>
                  <option value={90} className="text-slate-900">Last 90 days</option>
                </select>
              </span>
            </label>
            <button
              onClick={() => void loadSummary()}
              disabled={loading}
              className="inline-flex h-11 items-center gap-2 rounded-xl border border-white/15 bg-white/10 px-4 text-sm font-medium text-white transition hover:bg-white/20 disabled:opacity-60"
            >
              <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        </div>
        <div className="mt-6 flex items-center gap-2 border-t border-white/10 pt-4 text-[11px] text-indigo-100/70">
          <span className="relative flex h-2 w-2">
            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-300 opacity-60" />
            <span className="relative inline-flex h-2 w-2 rounded-full bg-emerald-300" />
          </span>
          Database snapshot
          {updatedAt && (
            <span className="ml-auto inline-flex items-center gap-1.5">
              <Clock3 className="h-3.5 w-3.5" />
              Updated {updatedAt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
            </span>
          )}
        </div>
      </header>

      {error && (
        <div className="rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-800">
          Refresh failed; showing the last successfully loaded snapshot. {error}
        </div>
      )}

      <section className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-5">
        <MetricCard
          label="Ticket records"
          value={summary.ticket_count}
          hint="Complaint records stored"
          icon={Ticket}
          tone="bg-violet-50 text-violet-700"
        />
        <MetricCard
          label="Incidents"
          value={summary.incident_count}
          hint="Consolidated operational cases"
          icon={FileText}
          tone="bg-sky-50 text-sky-700"
        />
        <MetricCard
          label="Pending review"
          value={summary.pending_reviews}
          hint="Waiting for an operator decision"
          icon={AlertTriangle}
          tone="bg-amber-50 text-amber-700"
        />
        <MetricCard
          label="Unresolved"
          value={summary.unresolved_incidents}
          hint="Incidents not marked resolved"
          icon={CheckCircle2}
          tone="bg-emerald-50 text-emerald-700"
        />
        <MetricCard
          label="P1 priority"
          value={summary.p1_incidents}
          hint="Critical-priority incidents"
          icon={ShieldAlert}
          tone="bg-rose-50 text-rose-700"
        />
      </section>

      <section className="grid grid-cols-1 gap-4 2xl:grid-cols-3">
        <Panel
          title="Complaint and incident activity"
          subtitle={`Daily records across the last ${days} days`}
          icon={TrendingUp}
          className="2xl:col-span-2"
        >
          <div className="h-[320px]">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={summary.daily_activity} margin={{ top: 8, right: 12, bottom: 4, left: -16 }}>
                <defs>
                  <linearGradient id="ticketTrendFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#7C3AED" stopOpacity={0.3} />
                    <stop offset="95%" stopColor="#7C3AED" stopOpacity={0} />
                  </linearGradient>
                  <linearGradient id="incidentTrendFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#06B6D4" stopOpacity={0.24} />
                    <stop offset="95%" stopColor="#06B6D4" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid vertical={false} stroke="#E8EDF4" />
                <XAxis
                  dataKey="name"
                  tickFormatter={formatDay}
                  minTickGap={22}
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: "#64748B", fontSize: 10 }}
                />
                <YAxis
                  allowDecimals={false}
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: "#64748B", fontSize: 10 }}
                />
                <Tooltip
                  contentStyle={TOOLTIP_STYLE}
                  labelFormatter={(label) => formatDay(String(label))}
                  formatter={(value, name) => [
                    Number(value).toLocaleString(),
                    name === "tickets" ? "Tickets by reported date" : "Incidents created",
                  ]}
                />
                <Legend
                  verticalAlign="top"
                  align="right"
                  iconType="circle"
                  iconSize={8}
                  formatter={(value) => (
                    <span className="text-[11px] text-slate-600">
                      {value === "tickets" ? "Tickets" : "Incidents created"}
                    </span>
                  )}
                />
                <Area
                  type="monotone"
                  dataKey="tickets"
                  stroke="#7C3AED"
                  strokeWidth={2.5}
                  fill="url(#ticketTrendFill)"
                  activeDot={{ r: 5, strokeWidth: 0 }}
                />
                <Area
                  type="monotone"
                  dataKey="incidents"
                  stroke="#0891B2"
                  strokeWidth={2.5}
                  fill="url(#incidentTrendFill)"
                  activeDot={{ r: 5, strokeWidth: 0 }}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Panel>

        <Panel
          title="Priority mix"
          subtitle="Incidents grouped by urgency"
          icon={ShieldAlert}
        >
          <DonutChart
            data={priorities}
            total={summary.incident_count}
            palette={PRIORITY_COLORS}
            emptyLabel="No incidents to chart."
          />
        </Panel>
      </section>

      <section className="grid grid-cols-1 gap-4 xl:grid-cols-2 2xl:grid-cols-3">
        <Panel
          title="Service categories"
          subtitle="Most common complaint themes"
          icon={Activity}
        >
          <HorizontalBars
            data={summary.by_category}
            color="#4F46E5"
            emptyLabel="No category data available."
          />
        </Panel>
        <Panel
          title="Intake channels"
          subtitle="How complaints reached the system"
          icon={TrendingUp}
        >
          <DonutChart
            data={summary.by_channel}
            total={channelTotal}
            emptyLabel="No channel data available."
          />
        </Panel>
        <Panel
          title="Incident status"
          subtitle="Current operational state"
          icon={CheckCircle2}
        >
          <DonutChart
            data={summary.by_status}
            total={statusTotal}
            emptyLabel="No incident status data available."
          />
        </Panel>
        <Panel
          title="Ward hotspots"
          subtitle="Top wards by ticket volume"
          icon={MapPin}
        >
          <HorizontalBars
            data={summary.by_ward}
            color="#0891B2"
            emptyLabel="No ward data available."
          />
        </Panel>
        <Panel
          title="Language mix"
          subtitle="Detected language across tickets"
          icon={Languages}
        >
          <HorizontalBars
            data={summary.by_language}
            color="#7C3AED"
            emptyLabel="No language data available."
          />
        </Panel>
        <Panel
          title="Department workload"
          subtitle="Incidents assigned by department"
          icon={Building2}
        >
          <HorizontalBars
            data={summary.by_department}
            color="#059669"
            emptyLabel="No department data available."
          />
        </Panel>
      </section>

      <footer className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-[11px] text-slate-500">
        <span className="inline-flex items-center gap-2">
          <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
          Metrics reflect database records; accuracy and recall require labeled benchmark data.
        </span>
        <span className="inline-flex items-center gap-1.5">
          <CalendarDays className="h-3.5 w-3.5" />
          Ticket trends use reported dates; incident trends use creation dates.
        </span>
      </footer>
    </div>
  );
}
