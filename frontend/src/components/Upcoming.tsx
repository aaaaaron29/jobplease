import { useMemo, useState } from "react";
import {
  AlarmClock, CalendarClock, CalendarPlus, Check, ChevronLeft, ChevronRight, Inbox, Mail, Pencil, Plus, Trash2, X,
} from "lucide-react";
import type { Deadline, DeadlineInput, DeadlineKind, Job } from "../types";
import { deadlines as api } from "../api";
import { fmtDue, localDateOf, todayISO, untilLabel, whenShort } from "../lib/time";
import { useToast } from "./Toast";

export const KIND_LABEL: Record<DeadlineKind, string> = {
  assessment: "Assessment", interview: "Interview", offer: "Offer", other: "Reminder",
};
export const KIND_CLASS: Record<DeadlineKind, string> = {
  assessment: "s-Assessment", interview: "s-Interview", offer: "s-Offer", other: "bg-slate-100 text-slate-700",
};
const KIND_DOT: Record<DeadlineKind, string> = {
  assessment: "bg-teal-500", interview: "bg-violet-500", offer: "bg-emerald-500", other: "bg-slate-400",
};

const HOUR = 3600_000;

/** Not done, has a date, and overdue or due within `hours`. */
export function dueSoon(items: Deadline[], hours: number, now = Date.now()): Deadline[] {
  return items.filter((d) => !d.done && !d.undated && new Date(d.due_at).getTime() - now <= hours * HOUR);
}

/** Not done and no date given: "do this soon". */
export function noDate(items: Deadline[]): Deadline[] {
  return items.filter((d) => !d.done && d.undated);
}

function urgency(d: Deadline, now = Date.now()): string {
  if (d.done) return "text-muted";
  if (d.undated) return "text-amber-600 font-medium";
  const ms = new Date(d.due_at).getTime() - now;
  if (ms < 0) return "text-rose-600 font-medium";
  if (ms < 48 * HOUR) return "text-amber-600 font-medium";
  return "text-muted";
}

const compactUTC = (iso: string) => new Date(iso).toISOString().replace(/[-:]|\.\d{3}/g, "");
const nextDay = (ymd: string) => {
  const [y, m, d] = ymd.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + 1)).toISOString().slice(0, 10);
};

/** Google Calendar "add event" link: a 1-hour event for appointments, an all-day one for deadlines. */
export function googleCalendarUrl(d: Deadline): string {
  const who = [d.job_company, d.job_title].filter(Boolean).join(" — ");
  let text = `${d.title || KIND_LABEL[d.kind]}${who ? ` · ${who}` : ""}`;
  let dates: string;
  if (d.scheduled && d.has_time) {
    const end = new Date(new Date(d.due_at).getTime() + HOUR).toISOString();
    dates = `${compactUTC(d.due_at)}/${compactUTC(end)}`;
  } else {
    if (d.has_time) text += ` (by ${fmtDue(d.due_at, true).split(" · ")[1]})`;
    dates = `${d.local_date.replace(/-/g, "")}/${nextDay(d.local_date).replace(/-/g, "")}`;
  }
  const details = [d.email_subject && `From email: ${d.email_subject}`, d.notes].filter(Boolean).join("\n");
  const q = new URLSearchParams({ action: "TEMPLATE", text, dates, details });
  return `https://calendar.google.com/calendar/render?${q}`;
}

// ── Month calendar ───────────────────────────────────────────────────────────

function MonthGrid({ items, month, setMonth, selected, onSelect }: {
  items: Deadline[]; month: string; setMonth: (m: string) => void;
  selected: string | null; onSelect: (day: string | null) => void;
}) {
  const [y, m] = month.split("-").map(Number);
  const first = new Date(Date.UTC(y, m - 1, 1));
  const days = new Date(Date.UTC(y, m, 0)).getUTCDate();
  const lead = first.getUTCDay();
  const today = todayISO();
  const byDay = useMemo(() => {
    const map: Record<string, Deadline[]> = {};
    for (const d of items) if (!d.done && !d.undated) (map[localDateOf(d.due_at)] ||= []).push(d);
    return map;
  }, [items]);
  const shift = (n: number) => {
    const t = new Date(Date.UTC(y, m - 1 + n, 1));
    setMonth(t.toISOString().slice(0, 7));
  };
  const title = first.toLocaleDateString(undefined, { month: "long", year: "numeric", timeZone: "UTC" });

  return (
    <div className="rounded-md border border-border p-3">
      <div className="flex items-center justify-between mb-2">
        <button className="btn-ghost p-1" onClick={() => shift(-1)} aria-label="Previous month"><ChevronLeft size={16} /></button>
        <div className="text-sm font-medium">{title}</div>
        <button className="btn-ghost p-1" onClick={() => shift(1)} aria-label="Next month"><ChevronRight size={16} /></button>
      </div>
      <div className="grid grid-cols-7 text-center text-[11px] text-muted mb-1">
        {["S", "M", "T", "W", "T", "F", "S"].map((d, i) => <div key={i}>{d}</div>)}
      </div>
      <div className="grid grid-cols-7 gap-1">
        {Array.from({ length: lead }, (_, i) => <div key={`x${i}`} />)}
        {Array.from({ length: days }, (_, i) => {
          const day = `${month}-${String(i + 1).padStart(2, "0")}`;
          const here = byDay[day] || [];
          const isSel = selected === day;
          return (
            <button key={day} data-day={day}
              onClick={() => onSelect(isSel ? null : day)}
              title={here.map((d) => `${KIND_LABEL[d.kind]}: ${d.job_company}`).join("\n")}
              className={`h-9 rounded-md text-xs flex flex-col items-center justify-center gap-0.5 ${
                isSel ? "bg-accent text-white" : day === today ? "border border-accent" : "hover:bg-slate-50"
              } ${day < today && !isSel ? "text-muted" : ""}`}>
              {i + 1}
              <span className="flex gap-0.5 h-1.5">
                {here.slice(0, 3).map((d) => <span key={d.id} className={`w-1.5 h-1.5 rounded-full ${isSel ? "bg-white" : KIND_DOT[d.kind]}`} />)}
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

// ── Add / edit form ──────────────────────────────────────────────────────────

function DeadlineForm({ jobs, initial, onSave, onCancel }: {
  jobs: Job[]; initial?: Deadline; onSave: (d: DeadlineInput) => Promise<void>; onCancel: () => void;
}) {
  const [f, setF] = useState<DeadlineInput>(() => initial
    ? { job_id: initial.job_id, kind: initial.kind, title: initial.title, date: initial.local_date,
        time: initial.local_time, scheduled: initial.scheduled, notes: initial.notes }
    : { job_id: null, kind: "interview", title: "", date: todayISO(), time: "", scheduled: true, notes: "" });
  const undated = !f.date;
  const [busy, setBusy] = useState(false);
  const set = (k: keyof DeadlineInput, v: any) => setF((x) => ({ ...x, [k]: v }));
  const sorted = useMemo(() => [...jobs].sort((a, b) => a.company.localeCompare(b.company)), [jobs]);

  async function save() {
    setBusy(true);
    try { await onSave(f); } finally { setBusy(false); }
  }

  return (
    <div className="rounded-md border border-blue-200 bg-blue-50 p-3 space-y-2" data-testid="deadline-form">
      <div className="grid grid-cols-2 gap-2">
        <div className="col-span-2">
          <label className="label">Job</label>
          <select className="input" value={f.job_id ?? ""} aria-label="Job"
            onChange={(e) => set("job_id", e.target.value ? Number(e.target.value) : null)}>
            <option value="">— No job —</option>
            {sorted.map((j) => <option key={j.id} value={j.id}>{j.company} — {j.title || "(no title)"}</option>)}
          </select>
        </div>
        <div>
          <label className="label">Type</label>
          <select className="input" value={f.kind} aria-label="Type"
            onChange={(e) => { set("kind", e.target.value); set("scheduled", e.target.value === "interview"); }}>
            {(Object.keys(KIND_LABEL) as DeadlineKind[]).map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
          </select>
        </div>
        <div>
          <label className="label">Title</label>
          <input className="input" value={f.title} placeholder="e.g. Technical interview" aria-label="Title"
            onChange={(e) => set("title", e.target.value)} />
        </div>
        <div>
          <label className="label">Date</label>
          <input type="date" className="input" value={f.date} aria-label="Date" onChange={(e) => set("date", e.target.value)} />
        </div>
        <div>
          <label className="label">Time (optional)</label>
          <input type="time" className="input" value={f.time} aria-label="Time" disabled={undated}
            onChange={(e) => set("time", e.target.value)} />
        </div>
        {undated ? (
          <div className="col-span-2 text-xs text-muted">No date: it goes under "No date, do soon".</div>
        ) : (
          <label className="col-span-2 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={!!f.scheduled} onChange={(e) => set("scheduled", e.target.checked)} />
            Happens at this time (e.g. an interview), not just due by it
          </label>
        )}
      </div>
      <div className="flex justify-end gap-2">
        <button className="btn-ghost" onClick={onCancel} disabled={busy}>Cancel</button>
        <button className="btn-primary" onClick={save} disabled={busy}>Save</button>
      </div>
    </div>
  );
}

// ── Drawer ───────────────────────────────────────────────────────────────────

// Checked in order; each item lands in the first group it fits. Undated items go first,
// since their due_at (when they came in) would otherwise read as overdue.
const GROUPS: [string, (d: Deadline, today: string, now: number) => boolean][] = [
  ["No date, do soon", (d) => d.undated],
  ["Overdue", (d, _t, now) => new Date(d.due_at).getTime() < now && localDateOf(d.due_at) !== todayISO(new Date(now))],
  ["Today", (d, today) => localDateOf(d.due_at) === today],
  ["Next 7 days", (d, _t, now) => new Date(d.due_at).getTime() <= now + 7 * 24 * HOUR],
  ["Later", () => true],
];

export function UpcomingDrawer({ open, onClose, items, jobs, pendingEmails, onChanged, onOpenJob, onGoInbox }: {
  open: boolean; onClose: () => void; items: Deadline[]; jobs: Job[]; pendingEmails: number;
  onChanged: () => void; onOpenJob: (jobId: number) => void; onGoInbox: () => void;
}) {
  const [month, setMonth] = useState(todayISO().slice(0, 7));
  const [day, setDay] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<number | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<number | null>(null);
  const [showDone, setShowDone] = useState(false);
  const toast = useToast();

  if (!open) return null;
  const now = Date.now();
  const today = todayISO();
  const visible = day ? items.filter((d) => !d.undated && localDateOf(d.due_at) === day) : items;
  const open_ = visible.filter((d) => !d.done);
  const done = visible.filter((d) => d.done).reverse();
  const groups: [string, Deadline[]][] = [];
  const left = [...open_];
  for (const [name, test] of GROUPS) {
    const here = left.filter((d) => test(d, today, now));
    if (here.length) groups.push([name, here]);
    for (const d of here) left.splice(left.indexOf(d), 1);
  }

  async function run(fn: () => Promise<unknown>, ok?: string) {
    try {
      await fn();
      if (ok) toast.push(ok, "success");
      onChanged();
    } catch (e: any) {
      toast.push(e.message, "error");
    }
  }

  const row = (d: Deadline) => editing === d.id ? (
    <DeadlineForm key={d.id} jobs={jobs} initial={d} onCancel={() => setEditing(null)}
      onSave={(f) => run(async () => { await api.update(d.id, f); setEditing(null); }, "Saved")} />
  ) : (
    <div key={d.id} className="flex items-start gap-2 rounded-md border border-border bg-white p-2.5" data-testid="deadline">
      <button className={`mt-0.5 w-5 h-5 shrink-0 rounded border flex items-center justify-center ${
        d.done ? "bg-emerald-500 border-emerald-500 text-white" : "border-slate-300 hover:border-accent"}`}
        title={d.done ? "Mark not done" : "Mark done"} aria-label={d.done ? "Mark not done" : "Mark done"}
        onClick={() => run(() => api.update(d.id, { done: !d.done }))}>
        {d.done && <Check size={13} />}
      </button>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className={`badge ${KIND_CLASS[d.kind]}`}>{KIND_LABEL[d.kind]}</span>
          <span className={`text-sm font-medium ${d.done ? "line-through text-muted" : ""}`}>{d.title}</span>
        </div>
        {d.job_id && (
          <button className="text-sm text-left hover:text-accent truncate max-w-full block" onClick={() => onOpenJob(d.job_id!)}>
            {d.job_company} — {d.job_title || "(no title)"}
          </button>
        )}
        <div className="text-xs mt-0.5">
          {d.undated ? (
            <span className={urgency(d, now)}>No date given · came in {whenShort(d.due_at, now)}</span>
          ) : (
            <>
              <span>{d.scheduled ? "" : "Due "}{fmtDue(d.due_at, d.has_time)}</span>
              {!d.done && <span className={`ml-1.5 ${urgency(d, now)}`}>· {untilLabel(d.due_at, d.has_time, now)}</span>}
            </>
          )}
        </div>
      </div>
      <div className="flex items-center shrink-0">
        {!d.undated && <a className="btn-ghost p-1.5" href={googleCalendarUrl(d)} target="_blank" rel="noreferrer" title="Add to Google Calendar"><CalendarPlus size={14} /></a>}
        {d.gmail_url && <a className="btn-ghost p-1.5" href={d.gmail_url} target="_blank" rel="noreferrer" title="Open the email"><Mail size={14} /></a>}
        <button className="btn-ghost p-1.5" onClick={() => setEditing(d.id)} title="Edit"><Pencil size={14} /></button>
        <button className={`btn-ghost p-1.5 ${confirmDelete === d.id ? "text-rose-600" : ""}`}
          title={confirmDelete === d.id ? "Click again to delete" : "Delete"}
          onClick={() => confirmDelete === d.id
            ? run(() => api.remove(d.id), "Deleted").then(() => setConfirmDelete(null))
            : setConfirmDelete(d.id)}>
          <Trash2 size={14} />
        </button>
      </div>
    </div>
  );

  return (
    <div className="fixed inset-0 z-40 flex justify-end" onClick={onClose}>
      <div className="absolute inset-0 bg-black/30" />
      <div className="relative bg-card w-full max-w-md h-full overflow-y-auto shadow-card" onClick={(e) => e.stopPropagation()}
        role="dialog" aria-label="Upcoming">
        <div className="sticky top-0 z-10 bg-card border-b border-border px-5 py-4 flex items-center justify-between">
          <h2 className="text-lg font-semibold flex items-center gap-2"><CalendarClock size={18} /> Upcoming</h2>
          <div className="flex gap-1">
            <button className="btn-secondary" onClick={() => { setAdding(true); setEditing(null); }}><Plus size={14} /> Add</button>
            <button className="btn-ghost" onClick={onClose} aria-label="Close"><X size={18} /></button>
          </div>
        </div>
        <div className="p-5 space-y-4">
          {pendingEmails > 0 && (
            <button className="w-full rounded-md border border-amber-200 bg-amber-50 p-2.5 text-sm text-left flex items-center gap-2"
              onClick={onGoInbox}>
              <Inbox size={15} className="text-amber-600" />
              {pendingEmails} email{pendingEmails !== 1 ? "s" : ""} with a date {pendingEmails !== 1 ? "are" : "is"} waiting in the Inbox.
              <span className="ml-auto text-xs text-accent">Review</span>
            </button>
          )}
          {adding && (
            <DeadlineForm jobs={jobs} onCancel={() => setAdding(false)}
              onSave={(f) => run(async () => { await api.create(f); setAdding(false); }, "Added")} />
          )}
          <MonthGrid items={items} month={month} setMonth={setMonth} selected={day} onSelect={setDay} />
          {day && (
            <div className="text-xs text-muted flex items-center gap-2">
              Showing {fmtDue(`${day}T12:00:00Z`, false)} only
              <button className="text-accent" onClick={() => setDay(null)}>Show all</button>
            </div>
          )}
          {groups.map(([name, list]) => (
            <section key={name} className="space-y-2">
              <h3 className={`text-xs font-semibold uppercase tracking-wide ${name === "Overdue" ? "text-rose-600" : "text-muted"}`}>{name}</h3>
              {list.map(row)}
            </section>
          ))}
          {!open_.length && (
            <div className="text-sm text-muted text-center py-6">
              <AlarmClock size={20} className="mx-auto mb-1.5 opacity-60" />
              {day ? "Nothing on this day." : "Nothing coming up. Assessment deadlines and interview times from emails show up here."}
            </div>
          )}
          {done.length > 0 && (
            <section className="space-y-2">
              <button className="text-xs font-semibold uppercase tracking-wide text-muted" onClick={() => setShowDone((v) => !v)}>
                Done ({done.length}) {showDone ? "▾" : "▸"}
              </button>
              {showDone && done.map(row)}
            </section>
          )}
        </div>
      </div>
    </div>
  );
}

/** Strip on the Tracker page for anything overdue, due within 48 hours, or with no date. */
export function UpcomingBanner({ items, onOpen }: { items: Deadline[]; onOpen: () => void }) {
  const soon = [...dueSoon(items, 48), ...noDate(items)];
  if (!soon.length) return null;
  const first = soon[0];
  const overdue = dueSoon(items, 0).length > 0;
  return (
    <button onClick={onOpen} data-testid="upcoming-banner"
      className={`card p-3 w-full text-left flex items-center gap-2 transition-colors ${overdue ? "hover:bg-rose-50 border-rose-200" : "hover:bg-amber-50 border-amber-200"}`}>
      <AlarmClock size={18} className={overdue ? "text-rose-500" : "text-amber-500"} />
      <span className="font-medium">{first.job_company || first.title}</span>
      <span className="text-sm">· {first.title} · {first.undated
        ? `no date, do soon (came in ${whenShort(first.due_at)})` : untilLabel(first.due_at, first.has_time)}</span>
      {!first.undated && <span className="text-xs text-muted hidden sm:inline">({fmtDue(first.due_at, first.has_time)})</span>}
      {soon.length > 1 && <span className="text-xs text-muted">+{soon.length - 1} more</span>}
      <span className="ml-auto text-xs text-accent">Open Upcoming</span>
    </button>
  );
}
