import { useEffect, useMemo, useState } from "react";
import { Check, ExternalLink, Pencil, RefreshCw, Undo2, X, AlertTriangle, Mail, AlarmClock } from "lucide-react";
import { email, type ApplyEdits } from "../api";
import type { EmailEvent, EmailStatus, Job } from "../types";
import { STATUSES, statusClass } from "../types";
import { useToast } from "./Toast";
import { fmtDateTime, fmtDay, parseUTC, whenShort, fmtDue, untilLabel } from "../lib/time";

type Tab = "pending" | "applied" | "dismissed";

const EVENT_LABEL: Record<EmailEvent["event_type"], string> = {
  confirmation: "Applied",
  rejection: "Rejection",
  assessment: "Assessment",
  interview: "Interview",
  offer: "Offer",
  other: "Other",
};

const EVENT_CLASS: Record<EmailEvent["event_type"], string> = {
  confirmation: "bg-blue-100 text-blue-700",
  rejection: "bg-rose-100 text-rose-700",
  assessment: "bg-teal-100 text-teal-700",
  interview: "bg-violet-100 text-violet-700",
  offer: "bg-emerald-100 text-emerald-700",
  other: "bg-slate-100 text-slate-700",
};

function timeAgo(iso: string | null): string {
  if (!iso) return "never";
  const then = parseUTC(iso).getTime();
  const mins = Math.round((Date.now() - then) / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.round(mins / 60);
  return hours < 24 ? `${hours} h ago` : `${Math.round(hours / 24)} d ago`;
}

const shortDate = fmtDay;

function Proposal({ e }: { e: EmailEvent }) {
  const job = `${e.job_company || e.company}${e.job_title ? ` — ${e.job_title}` : ""}`;
  if (e.state === "applied") {
    if (e.created_job) return <span>Created <b>{job}</b>{e.auto_applied && " automatically"}</span>;
    if (e.job_id) return <span>Updated <b>{job}</b> to <span className={`badge ${statusClass(e.job_status)}`}>{e.job_status}</span>{e.auto_applied && " automatically"}</span>;
    return <span>Marked as seen</span>;
  }
  switch (e.proposed_action) {
    case "create":
      return <span>Add <b>{e.company}{e.role && ` — ${e.role}`}</b> as <span className={`badge ${statusClass(e.proposed_status)}`}>{e.proposed_status}</span></span>;
    case "update":
      return (
        <span>
          Move <b>{job}</b>: <span className={`badge ${statusClass(e.job_status)}`}>{e.job_status}</span> →{" "}
          <span className={`badge ${statusClass(e.proposed_status)}`}>{e.proposed_status}</span>
        </span>
      );
    case "none":
      return <span className="text-muted">No change needed: {e.reason}</span>;
    default:
      return <span className="text-amber-700 flex items-center gap-1"><AlertTriangle size={14} /> Needs a decision: {e.reason}</span>;
  }
}

function EditForm({ e, jobs, onCancel, onSubmit }: {
  e: EmailEvent;
  jobs: Job[];
  onCancel: () => void;
  onSubmit: (edits: ApplyEdits) => void;
}) {
  // Jobs at the same company first, then everything else.
  const firstWord = e.company.toLowerCase().split(" ")[0];
  const atCompany = (j: Job) => !!firstWord && j.company.toLowerCase().includes(firstWord);
  const sortedJobs = useMemo(
    () => [...jobs].sort((a, b) => Number(atCompany(b)) - Number(atCompany(a)) || a.company.localeCompare(b.company)),
    [jobs, e.company],
  );

  const initialAction = e.proposed_action !== "review" ? e.proposed_action
    : e.job_id || jobs.some(atCompany) ? "update" : "create";
  const [action, setAction] = useState<"create" | "update" | "none">(initialAction);
  const [jobId, setJobId] = useState<number | "">(e.job_id ?? "");
  const [status, setStatus] = useState(e.proposed_status || "Applied");
  const [company, setCompany] = useState(e.company);
  const [role, setRole] = useState(e.role);

  function submit() {
    if (action === "create") onSubmit({ action, company, role, status });
    else if (action === "update") onSubmit({ action, job_id: jobId === "" ? undefined : jobId, status });
    else onSubmit({ action });
  }

  return (
    <div className="mt-3 p-3 rounded-md bg-slate-50 border border-border grid gap-3 sm:grid-cols-2">
      <div className="sm:col-span-2">
        <label className="label">Action</label>
        <select className="input" value={action} onChange={(ev) => setAction(ev.target.value as typeof action)}>
          <option value="create">Create a new job</option>
          <option value="update">Update an existing job</option>
          <option value="none">No change (mark as seen)</option>
        </select>
      </div>
      {action === "create" && <>
        <div><label className="label">Company</label><input className="input" value={company} onChange={(ev) => setCompany(ev.target.value)} /></div>
        <div><label className="label">Role</label><input className="input" value={role} onChange={(ev) => setRole(ev.target.value)} /></div>
      </>}
      {action === "update" && (
        <div>
          <label className="label">Job</label>
          <select className="input" value={jobId} onChange={(ev) => setJobId(ev.target.value ? Number(ev.target.value) : "")}>
            <option value="">Choose a job…</option>
            {sortedJobs.map((j) => <option key={j.id} value={j.id}>{j.company} — {j.title || "(no title)"} ({j.status})</option>)}
          </select>
        </div>
      )}
      {action !== "none" && (
        <div>
          <label className="label">Status</label>
          <select className="input" value={status} onChange={(ev) => setStatus(ev.target.value)}>
            {STATUSES.map((s) => <option key={s}>{s}</option>)}
          </select>
        </div>
      )}
      <div className="sm:col-span-2 flex gap-2 justify-end">
        <button className="btn-ghost" onClick={onCancel}>Cancel</button>
        <button className="btn-primary" onClick={submit} disabled={action === "update" && jobId === ""}>
          <Check size={14} /> Save and apply
        </button>
      </div>
    </div>
  );
}

function EventCard({ e, jobs, onChanged }: { e: EmailEvent; jobs: Job[]; onChanged: () => void }) {
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  async function run(fn: () => Promise<unknown>, message: string) {
    setBusy(true);
    try {
      await fn();
      toast.push(message, "success");
      setEditing(false);
      onChanged();
    } catch (err: any) {
      toast.push(err.message, "error");
    } finally {
      setBusy(false);
    }
  }

  const canApprove = e.proposed_action !== "review";

  return (
    <div className="card p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className={`badge ${EVENT_CLASS[e.event_type]}`}>{EVENT_LABEL[e.event_type]}</span>
        <span className="font-medium">{e.company || "Unknown company"}</span>
        {e.role && <span className="text-sm text-muted">· {e.role}</span>}
        <span className="ml-auto text-xs text-muted">
          <span title={fmtDateTime(e.received_at)}>{whenShort(e.received_at) === fmtDay(e.received_at)
            ? fmtDateTime(e.received_at) : whenShort(e.received_at)}</span>{e.confidence > 0 && ` · ${Math.round(e.confidence * 100)}% sure`}
        </span>
      </div>
      <div className="mt-1 text-sm text-muted truncate" title={e.subject}>{e.subject}</div>
      {e.summary && <div className="mt-1 text-sm">{e.summary}</div>}
      {e.due_at && (
        <div className="mt-1.5 inline-flex items-center gap-1.5 rounded-md bg-amber-50 border border-amber-200 px-2 py-0.5 text-xs" data-testid="email-due">
          <AlarmClock size={12} className="text-amber-600" />
          {e.due_kind === "scheduled" ? "Scheduled" : "Due"} {fmtDue(e.due_at, e.due_has_time)}
          <span className="text-muted">· {untilLabel(e.due_at, e.due_has_time)}{e.state === "pending" ? " · added to Upcoming when approved" : ""}</span>
        </div>
      )}
      {!e.due_at && e.due_kind === "undated" && (
        <div className="mt-1.5 inline-flex items-center gap-1.5 rounded-md bg-amber-50 border border-amber-200 px-2 py-0.5 text-xs" data-testid="email-due">
          <AlarmClock size={12} className="text-amber-600" />
          No date given, do soon
          {e.state === "pending" && <span className="text-muted">· added to Upcoming when approved</span>}
        </div>
      )}
      {e.error && <div className="mt-1 text-sm text-rose-700">Couldn't classify: {e.error}</div>}

      <div className="mt-3 text-sm">
        <Proposal e={e} />
      </div>

      <div className="mt-3 flex flex-wrap gap-2">
        {e.state === "pending" && <>
          <button className="btn-primary" disabled={busy || !canApprove} onClick={() => run(() => email.apply(e.id), "Applied")}
            title={canApprove ? "Apply this change" : "Use Edit to choose what to do"}>
            <Check size={14} /> Approve
          </button>
          <button className="btn-secondary" disabled={busy} onClick={() => setEditing((v) => !v)}>
            <Pencil size={14} /> Edit
          </button>
          <button className="btn-ghost" disabled={busy} onClick={() => run(() => email.dismiss(e.id), "Dismissed")}>
            <X size={14} /> Dismiss
          </button>
        </>}
        {e.state !== "pending" && (
          <button className="btn-secondary" disabled={busy} onClick={() => run(() => email.undo(e.id), "Moved back to pending")}>
            <Undo2 size={14} /> {e.state === "applied" ? "Undo" : "Restore"}
          </button>
        )}
        <a className="btn-ghost ml-auto" href={e.gmail_url} target="_blank" rel="noreferrer">
          <ExternalLink size={14} /> Open in Gmail
        </a>
      </div>

      {editing && (
        <EditForm e={e} jobs={jobs} onCancel={() => setEditing(false)}
          onSubmit={(edits) => run(() => email.apply(e.id, edits), "Applied")} />
      )}
    </div>
  );
}

export function InboxView({ jobs, status, onChanged }: {
  jobs: Job[];
  status: EmailStatus | null;
  onChanged: () => void;
}) {
  const [tab, setTab] = useState<Tab>("pending");
  const [events, setEvents] = useState<EmailEvent[] | null>(null);
  const [checking, setChecking] = useState(false);
  const toast = useToast();

  async function load() {
    try {
      setEvents(await email.events(tab));
    } catch (err: any) {
      toast.push("Failed to load inbox: " + err.message, "error");
    }
  }

  useEffect(() => { setEvents(null); load(); }, [tab]);

  function changed() {
    load();
    onChanged();
  }

  async function checkNow() {
    setChecking(true);
    try {
      const r = await email.poll();
      if (r.status === "busy") toast.push("A check is already running", "info");
      else toast.push(`Checked ${r.fetched} new email${r.fetched === 1 ? "" : "s"}: ${r.pending} to review${r.auto_applied ? `, ${r.auto_applied} applied automatically` : ""}${r.more ? " (more next time)" : ""}`, "success");
      changed();
    } catch (err: any) {
      toast.push(err.message, "error");
      onChanged();
    } finally {
      setChecking(false);
    }
  }

  async function toggleAuto(enabled: boolean) {
    try {
      await email.setAutoApply(enabled);
      onChanged();
    } catch (err: any) {
      toast.push(err.message, "error");
    }
  }

  const ready = status?.gmail_connected && status?.llm_configured;

  return (
    <div className="space-y-4">
      <div className="card p-4 flex flex-wrap items-center gap-3">
        <Mail size={18} className="text-accent" />
        <div className="mr-auto">
          <div className="font-medium">Application emails</div>
          <div className="text-xs text-muted">
            {status === null ? "…" :
              !status.gmail_connected ? "Gmail not connected" :
              !status.llm_configured ? "ANTHROPIC_API_KEY not set" :
              `Last checked ${timeAgo(status.last_poll_at)}${status.poll_minutes > 0 ? ` · every ${status.poll_minutes} min` : ""}`}
          </div>
        </div>
        <label className="flex items-center gap-2 text-sm" title="Confirmations and clear rejections (85%+ sure) are applied without review. Interviews and offers always need approval.">
          <input type="checkbox" checked={!!status?.auto_apply} onChange={(ev) => toggleAuto(ev.target.checked)} />
          Auto-apply confirmations and rejections
        </label>
        <button className="btn-secondary" onClick={checkNow} disabled={checking || !ready}>
          <RefreshCw size={14} className={checking ? "animate-spin" : ""} /> {checking ? "Checking…" : "Check now"}
        </button>
      </div>

      {status?.last_error && (
        <div className="card p-3 text-sm text-rose-700 border-rose-200 bg-rose-50 flex gap-2">
          <AlertTriangle size={16} className="shrink-0 mt-0.5" /> Last check failed: {status.last_error}
        </div>
      )}

      {status && !ready && (
        <div className="card p-4 text-sm space-y-1">
          <div className="font-medium">Setup needed</div>
          {!status.gmail_connected && <div>Connect Gmail: <code>python -m backend.cli gmail-auth</code></div>}
          {!status.llm_configured && <div>Add <code>ANTHROPIC_API_KEY</code> to <code>.env</code> and restart the server.</div>}
        </div>
      )}

      <div className="flex rounded-md border border-border overflow-hidden w-fit">
        {(["pending", "applied", "dismissed"] as Tab[]).map((t) => (
          <button key={t}
            className={`px-4 py-2 text-sm capitalize ${tab === t ? "bg-accent text-white" : "bg-white hover:bg-slate-50"}`}
            onClick={() => setTab(t)}>
            {t === "pending" ? `To review${status?.pending ? ` (${status.pending})` : ""}` : t}
          </button>
        ))}
      </div>

      {events === null ? null : events.length === 0 ? (
        <div className="card p-8 text-center text-sm text-muted">
          {tab === "pending" ? "Nothing to review." : `No ${tab} emails.`}
        </div>
      ) : (
        <div className="space-y-3">
          {events.map((e) => <EventCard key={e.id} e={e} jobs={jobs} onChanged={changed} />)}
        </div>
      )}
    </div>
  );
}
