import { useMemo, useState } from "react";
import { AlertCircle } from "lucide-react";
import type { Job, Status } from "../types";
import { STATUSES, statusClass } from "../types";
import { Stars } from "./Stars";
import { TrackingBadges } from "./TrackingBadges";
import { H1BChip } from "./H1B";
import { age, fmtDateTime } from "../lib/time";
import { fmtDate, isStale } from "../lib/utils";

type SortKey = "title" | "company" | "status" | "date_applied" | "priority" | "location";

export function TableView({
  jobs,
  selected,
  setSelected,
  onOpen,
  onStatusChange,
  followUpDays,
  filterStaleOnly,
}: {
  jobs: Job[];
  selected: Set<number>;
  setSelected: (s: Set<number>) => void;
  onOpen: (j: Job) => void;
  onStatusChange: (id: number, status: Status) => void;
  followUpDays: number;
  filterStaleOnly: boolean;
}) {
  const [sortKey, setSortKey] = useState<SortKey>("date_applied");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");

  const sorted = useMemo(() => {
    const list = filterStaleOnly ? jobs.filter((j) => isStale(j, followUpDays)) : jobs;
    return [...list].sort((a, b) => {
      const av = (a[sortKey] ?? "") as any;
      const bv = (b[sortKey] ?? "") as any;
      if (av < bv) return sortDir === "asc" ? -1 : 1;
      if (av > bv) return sortDir === "asc" ? 1 : -1;
      return 0;
    });
  }, [jobs, sortKey, sortDir, filterStaleOnly, followUpDays]);

  const toggleSort = (k: SortKey) => {
    if (sortKey === k) setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    else {
      setSortKey(k);
      setSortDir("asc");
    }
  };

  const allChecked = sorted.length > 0 && sorted.every((j) => selected.has(j.id));
  const toggleAll = () => {
    const ns = new Set(selected);
    if (allChecked) sorted.forEach((j) => ns.delete(j.id));
    else sorted.forEach((j) => ns.add(j.id));
    setSelected(ns);
  };

  const toggleRow = (id: number) => {
    const ns = new Set(selected);
    if (ns.has(id)) ns.delete(id);
    else ns.add(id);
    setSelected(ns);
  };

  const Th = ({ k, label }: { k: SortKey; label: string }) => (
    <th
      className="text-left px-3 py-2 font-medium text-muted cursor-pointer select-none hover:text-ink"
      onClick={() => toggleSort(k)}
    >
      {label}
      {sortKey === k && <span className="ml-1">{sortDir === "asc" ? "↑" : "↓"}</span>}
    </th>
  );

  return (
    <div className="card overflow-hidden">
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 border-b border-border">
            <tr>
              <th className="px-3 py-2 w-8">
                <input type="checkbox" checked={allChecked} onChange={toggleAll} />
              </th>
              <Th k="title" label="Title" />
              <Th k="company" label="Company" />
              <Th k="location" label="Location" />
              <Th k="status" label="Status" />
              <th className="text-left px-3 py-2 font-medium text-muted"
                title="Who added the job, whether a confirmation email arrived, and the latest email update">Tracking</th>
              <Th k="date_applied" label="Applied" />
              <Th k="priority" label="Priority" />
              <th className="px-3 py-2"></th>
            </tr>
          </thead>
          <tbody>
            {sorted.length === 0 && (
              <tr>
                <td colSpan={9} className="text-center py-12 text-muted">
                  No jobs found.
                </td>
              </tr>
            )}
            {sorted.map((j) => {
              const stale = isStale(j, followUpDays);
              return (
                <tr
                  key={j.id}
                  className="border-b border-border hover:bg-slate-50 cursor-pointer"
                  onClick={() => onOpen(j)}
                >
                  <td className="px-3 py-2" onClick={(e) => e.stopPropagation()}>
                    <input
                      type="checkbox"
                      checked={selected.has(j.id)}
                      onChange={() => toggleRow(j.id)}
                    />
                  </td>
                  <td className="px-3 py-2 font-medium">
                    <div className="flex items-center gap-2">
                      {stale && <AlertCircle size={14} className="text-amber-500 shrink-0" />}
                      <span className="line-clamp-1">{j.title || "(untitled)"}</span>
                    </div>
                  </td>
                  <td className="px-3 py-2">
                    <div>{j.company}</div>
                    <H1BChip job={j} />
                  </td>
                  <td className="px-3 py-2 text-muted">
                    {[j.location, j.work_mode].filter(Boolean).join(" · ")}
                  </td>
                  <td className="px-3 py-2" onClick={(e) => e.stopPropagation()}>
                    <select
                      value={j.status}
                      onChange={(e) => onStatusChange(j.id, e.target.value as Status)}
                      className={`badge ${statusClass(j.status)} border-0 focus:outline-none`}
                    >
                      {STATUSES.map((s) => (
                        <option key={s} value={s}>{s}</option>
                      ))}
                    </select>
                  </td>
                  <td className="px-3 py-2"><TrackingBadges job={j} /></td>
                  <td className="px-3 py-2 text-muted">{fmtDate(j.date_applied)}</td>
                  <td className="px-3 py-2"><Stars value={j.priority} /></td>
                  <td className="px-3 py-2 text-xs text-muted">
                    {j.status === "Applied" && (
                      <span title={`In ${j.status} since ${fmtDateTime(j.status_changed_at)}`}>{age(j.status_changed_at)}</span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
