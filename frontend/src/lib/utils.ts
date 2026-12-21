import type { Job } from "../types";
import { parseUTC } from "./time";

export function daysSince(iso: string): number {
  if (!iso) return 0;
  return Math.floor((Date.now() - parseUTC(iso).getTime()) / 86400000);
}

export function isStale(job: Job, threshold: number): boolean {
  return job.status === "Applied" && daysSince(job.status_changed_at) >= threshold;
}

export function fmtDate(iso: string): string {
  if (!iso) return "—";
  // Parse date parts directly to avoid UTC-midnight rolling back a day in local time
  const [year, month, day] = iso.split("T")[0].split("-").map(Number);
  return new Date(year, month - 1, day).toLocaleDateString();
}

export const STATUS_COLORS: Record<string, string> = {
  Saved: "bg-slate-400",
  Applied: "bg-blue-500",
  Assessment: "bg-teal-500",
  "Phone Screen": "bg-cyan-500",
  Interview: "bg-violet-500",
  Offer: "bg-emerald-500",
  Rejected: "bg-rose-500",
  Ghosted: "bg-amber-500",
};
