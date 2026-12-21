import { useEffect, useMemo, useState } from "react";
import { GitMerge, Loader2, Search } from "lucide-react";
import type { Job, JobMatch } from "../types";
import { statusClass } from "../types";
import { useToast } from "./Toast";
import { api } from "../api";

type Candidate = { id: number; company: string; title: string; status: string; source?: string; reason?: string };

const emailOnly = (j: { source?: string }) => {
  const tags = (j.source || "").split(" ");
  return tags.includes("email") && !tags.includes("url") && !tags.includes("manual");
};

/**
 * Which job survives a merge: the one added by hand (it has the posting and the user's edits);
 * the email-created duplicate is folded into it. Otherwise the job being viewed is folded in.
 */
export function mergeDirection(current: Candidate, other: Candidate): { from: Candidate; into: Candidate } {
  if (!emailOnly(current) && emailOnly(other)) return { from: other, into: current };
  return { from: current, into: other };
}

const label = (j: Candidate) => `${j.company || "(no company)"} — ${j.title || "(no title)"}`;

/**
 * Merge the job in the panel with a duplicate: suggested matches up top (shown as a banner
 * for email-created jobs), plus a search over every job.
 */
export function MergeJobs({ job, onMerged }: { job: Job; onMerged: (kept: Job) => void }) {
  const [suggested, setSuggested] = useState<JobMatch[]>([]);
  const [open, setOpen] = useState(false);
  const [all, setAll] = useState<Job[] | null>(null);
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState<Candidate | null>(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  useEffect(() => {
    setSuggested([]); setOpen(false); setPicked(null); setQuery("");
    let live = true;
    api.matchJobs({ company: job.company, title: job.title, url: job.url })
      .then((m) => live && setSuggested(m.filter((x) => x.id !== job.id)))
      .catch(() => {});
    return () => { live = false; };
  }, [job.id]);

  useEffect(() => {
    if (open && !all) api.listJobs().then(setAll).catch((e) => toast.push(e.message, "error"));
  }, [open]);

  const results = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!all || !q) return [];
    return all
      .filter((j) => j.id !== job.id && `${j.company} ${j.title}`.toLowerCase().includes(q))
      .slice(0, 8);
  }, [all, query, job.id]);

  async function merge() {
    if (!picked) return;
    const { from, into } = mergeDirection(job, picked);
    setBusy(true);
    try {
      const kept = await api.mergeJob(from.id, into.id);
      toast.push(`Merged into ${label(kept)}`, "success");
      onMerged(kept);
    } catch (e: any) {
      toast.push("Merge failed: " + e.message, "error");
    } finally {
      setBusy(false);
    }
  }

  const row = (c: Candidate) => (
    <div key={c.id} className="flex flex-wrap items-center gap-2 rounded-md bg-white border border-border p-2">
      <div className="min-w-0 flex-1 text-sm">
        <div className="font-medium truncate">{label(c)}</div>
        <div className="text-xs text-muted flex items-center gap-2">
          <span className={`badge ${statusClass(c.status || "")}`}>{c.status}</span> {c.reason}
        </div>
      </div>
      <button className="btn-secondary" onClick={() => setPicked(c)} disabled={busy}>
        <GitMerge size={14} /> Merge
      </button>
    </div>
  );

  if (picked) {
    const { from, into } = mergeDirection(job, picked);
    return (
      <div className="rounded-md border border-blue-200 bg-blue-50 p-3 space-y-2" role="alert" data-testid="merge-confirm">
        <div className="text-sm font-medium">Merge these jobs?</div>
        <p className="text-sm">
          Keep <b>{label(into)}</b> and fold <b>{label(from)}</b> into it.
        </p>
        <p className="text-xs text-muted">
          The kept job's fields stay; its blanks are filled from the other. Emails, contacts, and history move over,
          the status moves forward if the other job got further (e.g. a rejection), and the other job is deleted.
          Each moved email can still be undone from the Inbox.
        </p>
        <div className="flex justify-end gap-2">
          <button className="btn-ghost" onClick={() => setPicked(null)} disabled={busy}>Cancel</button>
          <button className="btn-primary" onClick={merge} disabled={busy}>
            {busy ? <Loader2 size={14} className="animate-spin" /> : <GitMerge size={14} />} Merge
          </button>
        </div>
      </div>
    );
  }

  const banner = suggested.length > 0 && (emailOnly(job) || suggested.some((s) => emailOnly(s)));
  return (
    <div className="space-y-2">
      {banner && (
        <div className="rounded-md border border-blue-200 bg-blue-50 p-3 space-y-2" data-testid="merge-suggest">
          <div className="text-sm font-medium flex items-center gap-1.5"><GitMerge size={14} /> Possible duplicate</div>
          <p className="text-xs text-muted">An email may have created a second copy of this application.</p>
          {suggested.map(row)}
        </div>
      )}
      {!open ? (
        <button className="btn-ghost text-xs" onClick={() => setOpen(true)}>
          <GitMerge size={13} /> Merge with another job…
        </button>
      ) : (
        <div className="rounded-md border border-border p-3 space-y-2">
          <div className="flex items-center gap-2">
            <Search size={14} className="text-muted" />
            <input className="input" autoFocus placeholder="Search company or title" value={query}
              onChange={(e) => setQuery(e.target.value)} aria-label="Find job to merge with" />
            <button className="btn-ghost" onClick={() => setOpen(false)}>Close</button>
          </div>
          {!all && <Loader2 size={14} className="animate-spin" />}
          {results.map((j) => row(j))}
          {all && query.trim() && !results.length && <div className="text-xs text-muted">No matching jobs.</div>}
        </div>
      )}
    </div>
  );
}
