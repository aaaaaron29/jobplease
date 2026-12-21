import { useEffect, useState } from "react";
import { Ban, BadgeCheck, EyeOff, Search, Undo2 } from "lucide-react";
import type { H1BSummary, Job } from "../types";
import { api, h1bApi } from "../api";
import { useToast } from "./Toast";

/** New H-1B approvals over the imported years at which an employer counts as a regular sponsor. */
const REGULAR = 25;

const fyRange = (s: H1BSummary) => {
  const ys = s.years.map((y) => y.fy);
  return ys.length ? `FY${String(ys[0]).slice(2)}–${String(ys[ys.length - 1]).slice(2)}` : "";
};
const n = (x: number) => x.toLocaleString();

/** One-line verdict for a badge, or null when there's nothing to say. */
export function h1bVerdict(s?: H1BSummary): { label: string; cls: string; title: string } | null {
  if (!s || !s.state) return null;
  if (s.posting === "no_sponsorship") {
    return { label: "No sponsorship", cls: "bg-rose-100 text-rose-700", title: `The posting says: ${s.posting_quote}` };
  }
  if (s.state === "found") {
    const range = fyRange(s);
    const exempt = s.cap_exempt ? " · cap-exempt" : "";
    const trend = s.trend === "up" ? " ↑" : s.trend === "down" ? " ↓" : "";
    const title = `USCIS ${range}: ${n(s.new_approved)} new H-1B approvals (lottery hires), ${n(s.other_approved)} extensions/transfers. ` +
      `Matched ${s.employers[0]}${s.employer_count > 1 ? ` +${s.employer_count - 1}` : ""}.`;
    if (s.new_approved >= REGULAR) return { label: `H-1B ${n(s.new_approved)} new${trend}${exempt}`, cls: "bg-emerald-100 text-emerald-700", title };
    if (s.new_approved > 0) return { label: `H-1B ${n(s.new_approved)} new${trend}${exempt}`, cls: "bg-amber-100 text-amber-700", title };
    return { label: "H-1B transfers only", cls: "bg-amber-100 text-amber-700", title };
  }
  if (s.state === "not_found") {
    return { label: "No H-1B record", cls: "bg-slate-100 text-slate-600", title: `No H-1B petitions found for this employer in ${fyRange(s)} (USCIS). Open the job to pick the employer by hand.` };
  }
  return null;
}

export function H1BChip({ job }: { job: Pick<Job, "h1b"> }) {
  const v = h1bVerdict(job.h1b);
  if (!v) return null;
  return <span className={`badge ${v.cls} whitespace-nowrap`} title={v.title} data-testid="h1b-chip">{v.label}</span>;
}

/** Job panel section: per-year counts, the matched employer, and picking a different one. */
export function H1BSection({ job, onUpdated }: { job: Job; onUpdated: (j: Job) => void }) {
  const s = job.h1b;
  const [picking, setPicking] = useState(false);
  const [q, setQ] = useState(job.company);
  const [results, setResults] = useState<{ name: string; state: string; new_approved: number; other_approved: number }[]>([]);
  const toast = useToast();

  useEffect(() => {
    if (!picking || q.trim().length < 2) { setResults([]); return; }
    const t = setTimeout(() => { h1bApi.search(q).then(setResults).catch(() => setResults([])); }, 250);
    return () => clearTimeout(t);
  }, [q, picking]);

  if (!s || s.state === "no_data") return null;

  async function choose(name: string) {
    try {
      onUpdated(await api.updateJob(job.id, { h1b_name: name }));
      setPicking(false);
    } catch (e: any) {
      toast.push(e.message, "error");
    }
  }

  const v = h1bVerdict(s);
  const max = Math.max(1, ...s.years.map((y) => y.new_approved + y.other_approved));

  return (
    <div data-testid="job-h1b">
      <label className="label">H-1B sponsorship</label>
      {s.state === "ignored" ? (
        <div className="text-sm text-muted flex items-center gap-2">
          Hidden for this job. <button className="text-accent text-xs" onClick={() => choose("")}>Show again</button>
        </div>
      ) : (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            {v && <span className={`badge ${v.cls}`}>{v.label}</span>}
            {s.state === "found" && (
              <span className="text-xs text-muted">
                {n(s.new_approved)} new · {n(s.new_denied)} denied · {n(s.other_approved)} extensions/transfers ({fyRange(s)})
              </span>
            )}
          </div>
          {s.posting && (
            <div className={`text-xs flex items-start gap-1.5 ${s.posting === "no_sponsorship" ? "text-rose-700" : "text-emerald-700"}`}>
              {s.posting === "no_sponsorship" ? <Ban size={13} className="mt-0.5 shrink-0" /> : <BadgeCheck size={13} className="mt-0.5 shrink-0" />}
              <span>Posting: “{s.posting_quote}”</span>
            </div>
          )}
          {s.state === "found" && (
            <>
              <div className="flex items-end gap-2 h-16" aria-label="H-1B approvals per fiscal year">
                {s.years.map((y) => (
                  <div key={y.fy} className="flex-1 flex flex-col items-center gap-0.5" title={`FY${y.fy}: ${n(y.new_approved)} new, ${n(y.new_denied)} denied, ${n(y.other_approved)} extensions/transfers`}>
                    <span className="text-[10px] text-muted">{n(y.new_approved)}</span>
                    <div className="w-full flex flex-col-reverse rounded-sm overflow-hidden bg-slate-100" style={{ height: 36 }}>
                      <div className="bg-emerald-500" style={{ height: `${(y.new_approved / max) * 100}%` }} />
                      <div className="bg-emerald-200" style={{ height: `${(y.other_approved / max) * 100}%` }} />
                    </div>
                    <span className="text-[10px] text-muted">FY{String(y.fy).slice(2)}</span>
                  </div>
                ))}
              </div>
              <div className="text-[11px] text-muted flex items-center gap-3">
                <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-sm bg-emerald-500" /> new hires (lottery or cap-exempt)</span>
                <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-sm bg-emerald-200" /> extensions/transfers</span>
              </div>
              <div className="text-xs text-muted">
                {s.chosen ? "Picked by hand: " : "Matched: "}{s.employers.join(", ")}
                {s.employer_count > s.employers.length && ` +${s.employer_count - s.employers.length} more`}
                {s.cap_exempt && " · universities and their nonprofits are cap-exempt (no lottery)"}
              </div>
            </>
          )}
          <div className="flex flex-wrap gap-3 text-xs">
            <button className="text-accent flex items-center gap-1" onClick={() => setPicking((p) => !p)}>
              <Search size={12} /> {s.state === "found" ? "Wrong employer?" : "Pick the employer"}
            </button>
            {s.chosen && <button className="text-accent flex items-center gap-1" onClick={() => choose("")}><Undo2 size={12} /> Match automatically</button>}
            <button className="text-muted flex items-center gap-1 hover:text-slate-700" onClick={() => choose("-")}><EyeOff size={12} /> Hide</button>
          </div>
          {picking && (
            <div className="rounded-md border border-border p-2 space-y-1.5" data-testid="h1b-picker">
              <input className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Employer name as USCIS lists it"
                aria-label="Search H-1B employers" autoFocus />
              {results.map((r) => (
                <button key={r.name} className="w-full text-left text-sm rounded px-2 py-1 hover:bg-slate-50 flex justify-between gap-2"
                  onClick={() => choose(r.name)}>
                  <span className="truncate">{r.name}{r.state && <span className="text-muted"> · {r.state}</span>}</span>
                  <span className="text-xs text-muted shrink-0">{n(r.new_approved)} new · {n(r.other_approved)} other</span>
                </button>
              ))}
              {q.trim().length >= 2 && !results.length && <div className="text-xs text-muted px-1">No employers found.</div>}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
