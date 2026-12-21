import type { Stats } from "../types";

export function StatsBar({ stats }: { stats: Stats | null }) {
  if (!stats) return null;
  const items = [
    { label: "Total", value: stats.total },
    { label: "Saved", value: stats.by_status.Saved || 0 },
    { label: "Applied", value: stats.by_status.Applied || 0 },
    { label: "Assessment", value: stats.by_status.Assessment || 0 },
    { label: "Phone Screen", value: stats.by_status["Phone Screen"] || 0 },
    { label: "Interview", value: stats.by_status.Interview || 0 },
    { label: "Offer", value: stats.by_status.Offer || 0 },
    { label: "Response Rate", value: `${stats.response_rate}%` },
    { label: "Avg Days in Status", value: stats.avg_days_in_status },
  ];
  return (
    <div className="grid grid-cols-3 sm:grid-cols-5 lg:grid-cols-9 gap-2">
      {items.map((it) => (
        <div key={it.label} className="card p-3">
          <div className="text-xs text-muted uppercase tracking-wide">{it.label}</div>
          <div className="text-2xl font-semibold mt-1">{it.value}</div>
        </div>
      ))}
    </div>
  );
}
