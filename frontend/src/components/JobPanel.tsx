import { useEffect, useState } from "react";
import { X, Trash2, ExternalLink, FileQuestion, Loader2, Mail, GitMerge } from "lucide-react";
import type { Job, JobMatch, ScrapedJob, Status } from "../types";
import { STATUSES, statusClass } from "../types";
import { fmtDateTime, fmtDue, todayISO, untilLabel } from "../lib/time";
import { KIND_CLASS, KIND_LABEL } from "./Upcoming";
import { Stars } from "./Stars";
import { TrackingBadges, UPDATE_CLASS, UPDATE_LABEL, shortDate } from "./TrackingBadges";
import { useToast } from "./Toast";
import { MergeJobs } from "./MergeJobs";
import { H1BSection } from "./H1B";
import { api } from "../api";

type Props = {
  job: Job | Partial<Job> | null;
  onClose: () => void;
  onSaved: (j: Job) => void;
  onDeleted: (id: number) => void;
  /** Called after the job changes without closing the panel (e.g. filled from a URL). */
  onChanged?: () => void;
  /** Show another job in the panel (e.g. the existing one a new job duplicates). */
  onOpenJob?: (j: Job) => void;
};

function FillFromUrl({ jobId, onFilled }: { jobId: number; onFilled: (j: Job) => void }) {
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  async function fill() {
    if (!url.trim()) return;
    setBusy(true);
    try {
      const scraped = await api.scrape(url.trim());
      const job = await api.fillJob(jobId, scraped);
      toast.push("Details filled in from the posting", "success");
      setUrl("");
      onFilled(job);
    } catch (e: any) {
      toast.push("Fill failed: " + e.message, "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="rounded-md border border-amber-200 bg-amber-50 p-3">
      <div className="text-sm font-medium flex items-center gap-1.5"><FileQuestion size={14} className="text-amber-600" /> Missing details</div>
      <p className="text-xs text-muted mt-0.5">This job came from an email. Paste the posting URL to fill in location, salary, and description. Existing fields aren't changed.</p>
      <div className="flex gap-2 mt-2">
        <input className="input" placeholder="https://…" value={url} onChange={(e) => setUrl(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && fill()} aria-label="Posting URL" />
        <button className="btn-primary" onClick={fill} disabled={busy || !url.trim()}>
          {busy ? <Loader2 size={14} className="animate-spin" /> : "Fill in"}
        </button>
      </div>
    </div>
  );
}

const empty = (): Partial<Job> => ({
  title: "", company: "", location: "", work_mode: "", salary: "",
  description: "", summary: "", date_posted: "", url: "",
  status: "Applied", date_applied: todayISO(), notes: "", resume_version: "", priority: 3,
});

/** A new job the user already chose to create despite matches (skips the duplicate check). */
export type NewJobDraft = Partial<Job> & { skipDuplicateCheck?: boolean };

function DuplicateCheck({ matches, onMerge, onOpen, onCreateAnyway, busy }: {
  matches: JobMatch[];
  onMerge: (m: JobMatch) => void;
  onOpen: (m: JobMatch) => void;
  onCreateAnyway: () => void;
  busy: boolean;
}) {
  return (
    <div className="rounded-md border border-blue-200 bg-blue-50 p-3 space-y-2" role="alert">
      <div className="text-sm font-medium">You may already track this job</div>
      <p className="text-xs text-muted">
        An email may have added it first. Merging fills in only the fields that job is missing, plus the link, and keeps its status and history.
      </p>
      {matches.map((m) => (
        <div key={m.id} className="flex flex-wrap items-center gap-2 rounded-md bg-white border border-border p-2">
          <div className="min-w-0 flex-1 text-sm">
            <div className="font-medium truncate">{m.company} — {m.title || "(no title)"}</div>
            <div className="text-xs text-muted flex items-center gap-2">
              <span className={`badge ${statusClass(m.status)}`}>{m.status}</span> {m.reason}
            </div>
          </div>
          {m.already_tracked
            ? <button className="btn-secondary" onClick={() => onOpen(m)} disabled={busy}>Open it</button>
            : <button className="btn-primary" onClick={() => onMerge(m)} disabled={busy}><GitMerge size={14} /> Merge into this job</button>}
        </div>
      ))}
      <div className="flex justify-end">
        <button className="btn-ghost" onClick={onCreateAnyway} disabled={busy}>Create a separate job anyway</button>
      </div>
    </div>
  );
}

export function JobPanel({ job, onClose, onSaved, onDeleted, onChanged, onOpenJob }: Props) {
  const [form, setForm] = useState<NewJobDraft>(empty());
  const [confirming, setConfirming] = useState(false);
  const [dupes, setDupes] = useState<JobMatch[] | null>(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  useEffect(() => {
    setForm(job ? { ...empty(), ...job } : empty());
    setConfirming(false);
    setDupes(null);
  }, [job]);

  if (!job) return null;
  const isNew = !("id" in job) || !job.id;

  const set = (k: keyof Job, v: any) => setForm((f) => ({ ...f, [k]: v }));

  async function create(skipCheck: boolean) {
    const { skipDuplicateCheck, ...data } = form;
    if (!skipCheck && !skipDuplicateCheck) {
      const matches = await api.matchJobs(data as Partial<ScrapedJob>);
      if (matches.length) {
        setDupes(matches);
        return null;
      }
    }
    return api.createJob(data);
  }

  async function merge(m: JobMatch) {
    setBusy(true);
    try {
      const { skipDuplicateCheck, ...data } = form;
      const merged = await api.fillJob(m.id, data as Partial<ScrapedJob>);
      toast.push(`Merged into ${merged.company} — ${merged.title || "job"}`, "success");
      onSaved(merged);
    } catch (e: any) {
      toast.push("Merge failed: " + e.message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function openExisting(m: JobMatch) {
    try {
      const existing = await api.getJob(m.id);
      if (onOpenJob) onOpenJob(existing);
      else onSaved(existing);
    } catch (e: any) {
      toast.push(e.message, "error");
    }
  }

  async function save(skipCheck = false) {
    try {
      let saved: Job;
      if (isNew) {
        const created = await create(skipCheck);
        if (!created) return; // duplicate check is showing
        saved = created;
        toast.push("Job saved", "success");
      } else {
        saved = await api.updateJob((job as Job).id, form);
        toast.push("Job updated", "success");
      }
      onSaved(saved);
    } catch (e: any) {
      toast.push("Save failed: " + e.message, "error");
    }
  }

  async function del() {
    if (!confirming) {
      setConfirming(true);
      return;
    }
    try {
      await api.deleteJob((job as Job).id);
      toast.push("Job deleted", "success");
      onDeleted((job as Job).id);
    } catch (e: any) {
      toast.push("Delete failed: " + e.message, "error");
    }
  }

  return (
    <div className="fixed inset-0 z-40 flex justify-end" onClick={onClose}>
      <div className="absolute inset-0 bg-black/30" />
      <div
        className="relative bg-card w-full max-w-2xl h-full overflow-y-auto shadow-card"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="sticky top-0 bg-card border-b border-border px-6 py-4 flex items-center justify-between">
          <h2 className="text-lg font-semibold">{isNew ? "New Job" : "Edit Job"}</h2>
          <button className="btn-ghost" onClick={onClose}><X size={18} /></button>
        </div>

        <div className="p-6 space-y-4">
          {isNew && dupes && (
            <DuplicateCheck matches={dupes} busy={busy} onMerge={merge} onOpen={openExisting}
              onCreateAnyway={() => { setDupes(null); save(true); }} />
          )}
          {!isNew && (
            <MergeJobs job={job as Job} onMerged={(kept) => { if (onOpenJob) onOpenJob(kept); else onSaved(kept); }} />
          )}
          {!isNew && !form.url && (
            <FillFromUrl jobId={(job as Job).id} onFilled={(j) => { setForm({ ...empty(), ...j }); onChanged?.(); }} />
          )}
          <div className="grid grid-cols-2 gap-4">
            <div className="col-span-2">
              <label className="label">Title</label>
              <input className="input" value={form.title || ""} onChange={(e) => set("title", e.target.value)} />
            </div>
            <div>
              <label className="label">Company</label>
              <input className="input" value={form.company || ""} onChange={(e) => set("company", e.target.value)} />
            </div>
            <div>
              <label className="label">Location</label>
              <input className="input" value={form.location || ""} onChange={(e) => set("location", e.target.value)} />
            </div>
            <div>
              <label className="label">Work mode</label>
              <select className="input" value={form.work_mode || ""} onChange={(e) => set("work_mode", e.target.value)}>
                <option value="">—</option>
                <option>Remote</option>
                <option>Hybrid</option>
                <option>Onsite</option>
              </select>
            </div>
            <div>
              <label className="label">Salary</label>
              <input className="input" value={form.salary || ""} onChange={(e) => set("salary", e.target.value)} />
            </div>
            <div>
              <label className="label">Status</label>
              <select className="input" value={form.status || "Saved"} onChange={(e) => set("status", e.target.value as Status)}>
                {STATUSES.map((s) => <option key={s}>{s}</option>)}
              </select>
            </div>
            <div>
              <label className="label">Date applied</label>
              <input type="date" className="input" value={form.date_applied || ""} onChange={(e) => set("date_applied", e.target.value)} />
            </div>
            <div>
              <label className="label">Resume version</label>
              <input className="input" value={form.resume_version || ""} onChange={(e) => set("resume_version", e.target.value)} />
            </div>
            <div>
              <label className="label">Priority</label>
              <div className="py-2"><Stars value={form.priority || 3} onChange={(v) => set("priority", v)} size={20} /></div>
            </div>
            <div className="col-span-2">
              <label className="label">URL</label>
              <div className="flex gap-2">
                <input className="input" value={form.url || ""} onChange={(e) => set("url", e.target.value)} />
                {form.url && (
                  <a href={form.url} target="_blank" rel="noreferrer" className="btn-secondary">
                    <ExternalLink size={16} />
                  </a>
                )}
              </div>
            </div>
            <div className="col-span-2">
              <label className="label">Summary</label>
              <textarea className="input" rows={2} value={form.summary || ""} onChange={(e) => set("summary", e.target.value)} />
            </div>
            <div className="col-span-2">
              <label className="label">Description</label>
              <textarea className="input" rows={8} value={form.description || ""} onChange={(e) => set("description", e.target.value)} />
            </div>
            <div className="col-span-2">
              <label className="label">Notes</label>
              <textarea className="input" rows={4} value={form.notes || ""} onChange={(e) => set("notes", e.target.value)} placeholder="Contacts, interview prep, debrief..." />
            </div>
          </div>

          {!isNew && (
            <div>
              <label className="label">Tracking</label>
              <TrackingBadges job={form as Job} />
              {!!form.email_updates?.length && (
                <ol className="mt-2 space-y-1.5">
                  {[...form.email_updates].reverse().map((u) => (
                    <li key={u.id} className="text-sm flex items-center gap-2 min-w-0">
                      <span className={`badge ${UPDATE_CLASS[u.event_type]}`}>{UPDATE_LABEL[u.event_type]}</span>
                      <span className="text-xs text-muted shrink-0">{shortDate(u.received_at)}</span>
                      <span className="text-xs truncate" title={u.subject}>{u.subject}</span>
                    </li>
                  ))}
                </ol>
              )}
            </div>
          )}

          {!isNew && (form as Job).h1b && (
            <H1BSection job={form as Job} onUpdated={(j) => { setForm({ ...empty(), ...j }); onChanged?.(); }} />
          )}

          {!isNew && !!(job as Job).deadlines?.length && (
            <div data-testid="job-deadlines">
              <label className="label">Deadlines &amp; interviews</label>
              <ul className="space-y-1.5">
                {(job as Job).deadlines!.map((d) => (
                  <li key={d.id} className={`text-sm flex flex-wrap items-center gap-2 ${d.done ? "text-muted line-through" : ""}`}>
                    <span className={`badge ${KIND_CLASS[d.kind]}`}>{KIND_LABEL[d.kind]}</span>
                    {d.undated ? <>{d.title} · <span className="text-xs text-amber-600">no date, do soon</span></> : <>
                      {d.title} · {fmtDue(d.due_at, d.has_time)}
                      {!d.done && <span className="text-xs text-muted">({untilLabel(d.due_at, d.has_time)})</span>}
                    </>}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {!isNew && !!form.history?.length && (
            <div>
              <label className="label">Status history</label>
              <ol className="space-y-1.5">
                {[...form.history].reverse().map((h, i) => (
                  <li key={i} className="text-sm flex flex-wrap items-center gap-2">
                    <span className={`badge ${statusClass(h.status)}`}>{h.status}</span>
                    <span className="text-muted text-xs">{fmtDateTime(h.changed_at)}</span>
                    {h.email_subject && (
                      <span className="text-xs text-muted flex items-center gap-1 min-w-0" title={h.email_subject}>
                        <Mail size={12} className="shrink-0" /> <span className="truncate">from email “{h.email_subject}”</span>
                      </span>
                    )}
                  </li>
                ))}
              </ol>
            </div>
          )}
        </div>

        <div className="sticky bottom-0 bg-card border-t border-border px-6 py-4 flex items-center justify-between">
          {!isNew ? (
            <button className={confirming ? "btn-danger" : "btn-secondary"} onClick={del}>
              <Trash2 size={16} /> {confirming ? "Click again to confirm" : "Delete"}
            </button>
          ) : <span />}
          <div className="flex gap-2">
            <button className="btn-secondary" onClick={onClose}>Cancel</button>
            <button className="btn-primary" onClick={() => save()}>{isNew ? "Create" : "Save"}</button>
          </div>
        </div>
      </div>
    </div>
  );
}

export function panelFromScrape(s: ScrapedJob): Partial<Job> {
  return {
    title: s.title, company: s.company, location: s.location,
    work_mode: s.work_mode, salary: s.salary, description: s.description,
    summary: s.summary, date_posted: s.date_posted, url: s.url,
    status: "Saved", priority: 3,
  };
}
