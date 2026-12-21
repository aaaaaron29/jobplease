import { useEffect, useState } from "react";
import { api } from "../api";
import type { GoalsData } from "../types";
import { weekdayToday } from "../lib/time";

function barColor(count: number, goal: number) {
  if (count === 0) return "#e2e8f0";
  const pct = count / goal;
  if (pct >= 1) return "#10b981";
  if (pct >= 0.8) return "#22c55e";
  if (pct >= 0.5) return "#f59e0b";
  return "#f43f5e";
}

function progressColor(pct: number) {
  if (pct >= 100) return "bg-emerald-500";
  if (pct >= 80) return "bg-green-500";
  if (pct >= 50) return "bg-amber-400";
  return "bg-rose-500";
}

function ProgressBar({ value, goal, label }: { value: number; goal: number; label: string }) {
  const pct = Math.min((value / goal) * 100, 100);
  const remaining = goal - value;
  return (
    <div className="space-y-2">
      <div className="flex justify-between items-baseline">
        <span className="font-medium text-sm">{label}</span>
        <span className="text-2xl font-bold tabular-nums">
          {value}<span className="text-base font-normal text-muted"> / {goal}</span>
        </span>
      </div>
      <div className="h-5 bg-slate-100 rounded-full overflow-hidden">
        <div
          className={`h-full rounded-full transition-all duration-500 ${progressColor(pct)}`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <p className="text-xs text-muted text-right">
        {pct >= 100
          ? "Goal reached!"
          : `${Math.round(pct)}%  —  ${remaining} more to go`}
      </p>
    </div>
  );
}

function BarChart({ daily, goal }: { daily: GoalsData["daily"]; goal: number }) {
  const maxCount = Math.max(...daily.map((d) => d.count), goal);
  const W = 700;
  const H = 200;
  const padTop = 24;
  const padBottom = 44;
  const padSide = 10;
  const chartH = H - padTop - padBottom;
  const chartW = W - padSide * 2;
  const slotW = chartW / daily.length;
  const barW = slotW * 0.55;
  const goalY = padTop + chartH - (goal / maxCount) * chartH;

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" style={{ height: 220 }}>
      {/* Goal dashed line */}
      <line
        x1={padSide} y1={goalY}
        x2={W - padSide} y2={goalY}
        stroke="#6366f1" strokeWidth={1.5} strokeDasharray="5 4"
      />
      <text x={W - padSide - 3} y={goalY - 5} fontSize={10} fill="#6366f1" textAnchor="end" fontWeight="500">
        daily goal ({goal})
      </text>

      {daily.map((d, i) => {
        const barH = Math.max((d.count / maxCount) * chartH, d.count > 0 ? 2 : 0);
        const x = padSide + i * slotW + (slotW - barW) / 2;
        const y = padTop + chartH - barH;
        const fill = barColor(d.count, goal);
        const [, month, day] = d.date.split("-");
        const label = `${parseInt(month)}/${parseInt(day)}`;
        const isToday = d.date === daily[daily.length - 1].date;

        return (
          <g key={d.date}>
            <rect x={x} y={y} width={barW} height={Math.max(barH, 2)} fill={fill} rx={3} />
            {d.count > 0 && (
              <text x={x + barW / 2} y={y - 5} fontSize={9} fill="#475569" textAnchor="middle">
                {d.count}
              </text>
            )}
            <text
              x={x + barW / 2}
              y={H - padBottom + 14}
              fontSize={isToday ? 10 : 9}
              fill={isToday ? "#6366f1" : "#94a3b8"}
              textAnchor="middle"
              fontWeight={isToday ? "600" : "400"}
            >
              {label}
            </text>
            {isToday && (
              <text x={x + barW / 2} y={H - padBottom + 27} fontSize={8} fill="#6366f1" textAnchor="middle">
                today
              </text>
            )}
          </g>
        );
      })}
    </svg>
  );
}

function localDate(isoDate: string, opts?: Intl.DateTimeFormatOptions) {
  const [y, m, d] = isoDate.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, opts ?? {
    weekday: "short", month: "short", day: "numeric",
  });
}

function WeekHistory({ weeks, goal }: { weeks: GoalsData["weeks"]; goal: number }) {
  return (
    <div className="divide-y divide-border">
      {weeks.map((w) => {
        const pct = Math.min((w.count / goal) * 100, 100);
        const color = progressColor(pct);
        const startLabel = localDate(w.week_start, { month: "short", day: "numeric" });
        const endLabel = localDate(w.week_end, { month: "short", day: "numeric" });
        return (
          <div key={w.week_start} className={`flex items-center gap-4 py-3 ${w.is_current ? "bg-indigo-50/50 -mx-6 px-6" : ""}`}>
            <div className="w-32 shrink-0 text-xs text-muted">
              {startLabel} – {endLabel}
              {w.is_current && <span className="ml-1.5 text-indigo-500 font-medium">← now</span>}
            </div>
            <div className="flex-1 h-3 bg-slate-100 rounded-full overflow-hidden">
              <div className={`h-full rounded-full ${color}`} style={{ width: `${pct}%` }} />
            </div>
            <div className="w-16 text-right tabular-nums text-sm font-medium shrink-0">
              {w.count}
              <span className="text-muted font-normal text-xs"> / {goal}</span>
            </div>
            <div className="w-10 text-right text-xs text-muted shrink-0">
              {pct >= 100 ? "✓" : `${Math.round(pct)}%`}
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function GoalsView() {
  const [data, setData] = useState<GoalsData | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.goals().then(setData).catch((e) => setError(e.message));
  }, []);

  if (error) return <div className="card p-6 text-rose-500">Failed to load: {error}</div>;
  if (!data) return <div className="card p-6 text-muted">Loading...</div>;

  const weekPct = Math.min((data.week / data.weekly_goal) * 100, 100);
  const daysLeft = 7 - weekdayToday() || 7; // days remaining in week, in the app timezone (Sun wraps to 7)
  const weekEnd = localDate(
    new Date(new Date(data.week_start + "T12:00:00").getTime() + 6 * 86400000)
      .toISOString().slice(0, 10)
  );

  return (
    <div className="space-y-5">
      {/* Progress cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        <div className="card p-6">
          <p className="text-xs text-muted uppercase tracking-wide mb-3 font-medium">Today</p>
          <ProgressBar value={data.today} goal={data.daily_goal} label="Applications" />
        </div>
        <div className="card p-6">
          <p className="text-xs text-muted uppercase tracking-wide mb-1 font-medium">This Week</p>
          <p className="text-xs text-muted mb-3">{localDate(data.week_start)} — {weekEnd}</p>
          <ProgressBar value={data.week} goal={data.weekly_goal} label="Applications" />
          {weekPct < 100 && (
            <p className="text-xs text-muted mt-2">
              {daysLeft} day{daysLeft !== 1 ? "s" : ""} left · need{" "}
              <span className="font-medium text-ink">{Math.max(0, data.weekly_goal - data.week)}</span> more
            </p>
          )}
        </div>
      </div>

      {/* Weekly history */}
      <div className="card p-6">
        <h2 className="font-semibold text-sm mb-4">Week-by-Week History</h2>
        <WeekHistory weeks={data.weeks} goal={data.weekly_goal} />
      </div>

      {/* Bar chart */}
      <div className="card p-6">
        <h2 className="font-semibold text-sm mb-1">Daily Applications — Last 14 Days</h2>
        <p className="text-xs text-muted mb-4">Dashed line = daily goal of {data.daily_goal}</p>
        <BarChart daily={data.daily} goal={data.daily_goal} />
        <div className="flex gap-5 mt-2 justify-center flex-wrap">
          {[
            { color: "#10b981", label: "Goal met (100%+)" },
            { color: "#22c55e", label: "Close (80–99%)" },
            { color: "#f59e0b", label: "Halfway (50–79%)" },
            { color: "#f43f5e", label: "Under 50%" },
          ].map(({ color, label }) => (
            <span key={label} className="flex items-center gap-1.5 text-xs text-muted">
              <span className="inline-block w-3 h-3 rounded" style={{ background: color }} />
              {label}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}
