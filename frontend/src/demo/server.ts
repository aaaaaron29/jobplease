/**
 * In-browser stand-in for the FastAPI backend, used only by the static demo build
 * (`VITE_DEMO=1`). It answers the same /api routes from fictional data held in
 * memory, so every view works without a server. Changes last until the page reloads.
 */
import type { Deadline, EmailEvent, Job, JobMatch, OutreachContact, Status } from "../types";
import { STATUSES } from "../types";
import { DEMO_POSTING, H1B_EMPLOYERS, ago, dayAgo, nyToUtc, seedContacts, seedDeadlines, seedEmails, seedJobs } from "./data";

export class DemoError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

const db = (() => {
  const jobs = seedJobs();
  return {
    jobs,
    emails: seedEmails(),
    deadlines: seedDeadlines(jobs),
    contacts: seedContacts(),
    settings: { follow_up_days: 14, auto_apply: false, last_poll_at: ago(0, 0.3) },
    undo: new Map<number, { prevStatus: string; prevChanged: string; created: boolean }>(),
  };
})();
let seq = 1000;
const nowISO = () => new Date().toISOString();

const norm = (s = "") => s.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
const findJob = (id: number) => {
  const j = db.jobs.find((x) => x.id === id);
  if (!j) throw new DemoError(404, "Job not found");
  return j;
};

function withExtras(j: Job): Job {
  return {
    ...j,
    pending_emails: db.emails.filter((e) => e.state === "pending" && e.job_id === j.id).length,
    deadlines: db.deadlines
      .filter((d) => d.job_id === j.id)
      .sort((a, b) => a.due_at.localeCompare(b.due_at))
      .map(({ id, kind, title, due_at, has_time, scheduled, undated, done }) => ({ id, kind, title, due_at, has_time, scheduled, undated, done })),
  };
}

function setStatus(j: Job, status: string, subject = "") {
  if (!status || status === j.status) return;
  j.status = status as Status;
  j.status_changed_at = nowISO();
  j.history = [...(j.history || []), { status, changed_at: j.status_changed_at, email_subject: subject }];
  if (status !== "Saved" && !j.date_applied) j.date_applied = dayAgo(0);
}

function newJob(data: Partial<Job>): Job {
  const t = nowISO();
  const j: Job = {
    id: ++seq, title: "", company: "", location: "", work_mode: "", salary: "", description: "", summary: "", date_posted: "",
    url: "", status: "Saved", date_applied: "", notes: "", resume_version: "", priority: 0, created_at: t, updated_at: t,
    status_changed_at: t, ref_ids: "", source: data.url ? "url" : "manual", history: [], confirmed_by_email: false,
    email_updates: [], pending_emails: 0, deadlines: [], h1b_name: "", h1b: undefined,
    ...data,
  } as Job;
  delete (j as any).skipDuplicateCheck;
  if (j.status !== "Saved" && !j.date_applied) j.date_applied = dayAgo(0);
  j.history = [{ status: j.status, changed_at: t, email_subject: "" }];
  db.jobs.unshift(j);
  return j;
}

function matches(p: { company?: string; title?: string; url?: string }): JobMatch[] {
  const c = norm(p.company), t = norm(p.title);
  if (!c) return [];
  return db.jobs
    .filter((j) => norm(j.company) === c && (!p.url || j.url !== p.url))
    .map((j) => ({
      id: j.id, company: j.company, title: j.title, status: j.status, source: j.source,
      reason: t && norm(j.title) === t ? "Same company and title" : "Same company",
      already_tracked: !!p.url && j.url === p.url,
    }));
}

function emailOut(e: EmailEvent): EmailEvent {
  const j = e.job_id ? db.jobs.find((x) => x.id === e.job_id) : undefined;
  return { ...e, job_title: j?.title || "", job_company: j?.company || "", job_status: j?.status || "" };
}

function deadlineOut(d: Deadline): Deadline {
  const j = d.job_id ? db.jobs.find((x) => x.id === d.job_id) : undefined;
  return { ...d, job_company: j?.company || "", job_title: j?.title || "", job_status: j?.status || "" };
}

function stats() {
  const by_status = Object.fromEntries(STATUSES.map((s) => [s, 0])) as Record<string, number>;
  db.jobs.forEach((j) => by_status[j.status]++);
  const past = new Set(["Assessment", "Phone Screen", "Interview", "Offer", "Rejected"]);
  const appliedOrPast = db.jobs.filter((j) => j.status === "Applied" || past.has(j.status)).length;
  const movedPast = db.jobs.filter((j) => past.has(j.status)).length;
  const days = (iso: string) => Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
  const deltas = db.jobs.map((j) => days(j.status_changed_at));
  return {
    total: db.jobs.length,
    by_status,
    response_rate: appliedOrPast ? Math.round((movedPast / appliedOrPast) * 1000) / 10 : 0,
    avg_days_in_status: deltas.length ? Math.round((deltas.reduce((a, b) => a + b, 0) / deltas.length) * 10) / 10 : 0,
    needs_follow_up: db.jobs.filter((j) => j.status === "Applied" && days(j.status_changed_at) >= db.settings.follow_up_days).length,
    follow_up_days: db.settings.follow_up_days,
  };
}

function goals() {
  const counts: Record<string, number> = {};
  db.jobs.forEach((j) => { if (j.date_applied) counts[j.date_applied] = (counts[j.date_applied] || 0) + 1; });
  const today = dayAgo(0);
  const dow = (new Date(today + "T12:00:00Z").getUTCDay() + 6) % 7; // Monday = 0
  const shift = (iso: string, d: number) => new Date(new Date(iso + "T12:00:00Z").getTime() + d * 86_400_000).toISOString().slice(0, 10);
  const weekStart = shift(today, -dow);
  const sumRange = (a: string, b: string) => Object.entries(counts).filter(([k]) => k >= a && k <= b).reduce((s, [, v]) => s + v, 0);
  const daily = Array.from({ length: 14 }, (_, i) => { const d = shift(today, i - 13); return { date: d, count: counts[d] || 0 }; });
  const weeks = Array.from({ length: 10 }, (_, w) => {
    const ws = shift(weekStart, -7 * w), we = shift(ws, 6);
    return { week_start: ws, week_end: we, count: sumRange(ws, we), is_current: w === 0 };
  });
  return { today: counts[today] || 0, week: sumRange(weekStart, today), week_start: weekStart, daily, weeks, daily_goal: 3, weekly_goal: 15 };
}

function outreach() {
  const ids = new Set(db.contacts.map((c) => c.job_id));
  return db.jobs
    .filter((j) => ids.has(j.id) || ["Interview", "Phone Screen", "Saved"].includes(j.status))
    .map((j) => ({
      job_id: j.id, title: j.title, company: j.company, location: j.location, work_mode: j.work_mode, status: j.status,
      date_applied: j.date_applied, url: j.url, description: j.description, contacts: db.contacts.filter((c) => c.job_id === j.id),
    }));
}

function applyEmail(e: EmailEvent, edits: any) {
  if (e.state === "applied") throw new DemoError(400, "Already applied.");
  const action = edits.action || e.proposed_action;
  const status = edits.status || e.proposed_status;
  if (action === "review") throw new DemoError(400, "Choose what to do with this email: Edit, then pick an action.");
  let created = false, prevStatus = "", prevChanged = "";
  if (action === "create") {
    const j = newJob({ company: edits.company ?? e.company, title: edits.role ?? e.role, status: (status || "Applied") as Status, source: "email", notes: `Added from email: ${e.subject}` });
    j.confirmed_by_email = e.event_type === "confirmation";
    e.job_id = j.id;
    created = true;
  } else if (action === "update") {
    const id = edits.job_id ?? e.job_id;
    if (!id) throw new DemoError(400, "Choose a job to update.");
    const j = findJob(id);
    prevStatus = j.status; prevChanged = j.status_changed_at;
    setStatus(j, status, e.subject);
    if (e.event_type === "confirmation") j.confirmed_by_email = true;
    e.job_id = j.id;
  }
  if (e.job_id) {
    const j = findJob(e.job_id);
    j.email_updates = [...j.email_updates, { id: e.id, event_type: e.event_type, received_at: e.received_at, subject: e.subject }];
    if (e.due_kind) {
      db.deadlines.push({
        id: ++seq, job_id: j.id, job_company: "", job_title: "", job_status: "", email_event_id: e.id, email_subject: e.subject,
        gmail_url: e.gmail_url, kind: e.event_type === "interview" ? "interview" : e.event_type === "offer" ? "offer" : "assessment",
        title: e.summary, due_at: e.due_at || e.received_at, has_time: e.due_has_time, scheduled: e.due_kind === "scheduled",
        undated: e.due_kind === "undated", local_date: e.due_at ? e.due_at.slice(0, 10) : "", local_time: "", notes: "", done: false,
      });
    }
  }
  db.undo.set(e.id, { prevStatus, prevChanged, created });
  e.state = "applied";
  e.created_job = created;
}

function undoEmail(e: EmailEvent) {
  if (e.state === "dismissed") { e.state = "pending"; return; }
  if (e.state !== "applied") throw new DemoError(400, "Nothing to undo.");
  const u = db.undo.get(e.id);
  db.deadlines = db.deadlines.filter((d) => d.email_event_id !== e.id);
  const j = e.job_id ? db.jobs.find((x) => x.id === e.job_id) : undefined;
  if (j && (u?.created || e.created_job)) {
    db.jobs = db.jobs.filter((x) => x !== j);
    e.job_id = null;
  } else if (j) {
    j.email_updates = j.email_updates.filter((x) => x.id !== e.id);
    if (u?.prevStatus) { j.status = u.prevStatus as Status; j.status_changed_at = u.prevChanged; j.history = (j.history || []).filter((h) => h.email_subject !== e.subject); }
  }
  e.state = "pending";
  e.auto_applied = false;
  e.created_job = false;
}

function deadlineFromInput(d: Partial<Deadline>, f: any) {
  if (f.job_id !== undefined) d.job_id = f.job_id;
  if (f.kind !== undefined) d.kind = f.kind;
  if (f.title !== undefined) d.title = f.title;
  if (f.scheduled !== undefined) d.scheduled = f.scheduled;
  if (f.notes !== undefined) d.notes = f.notes;
  if (f.done !== undefined) d.done = f.done;
  if (f.date !== undefined) {
    d.undated = !f.date;
    d.local_date = f.date || "";
    d.local_time = f.date ? f.time || "" : "";
    d.has_time = !!d.local_time;
    d.due_at = f.date ? nyToUtc(f.date, d.local_time || "23:59").toISOString() : nowISO();
  }
}

function csv(): string {
  const cols: (keyof Job)[] = ["company", "title", "status", "date_applied", "location", "work_mode", "salary", "priority", "url", "notes"];
  const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  return [cols.join(","), ...db.jobs.map((j) => cols.map((c) => esc(j[c])).join(","))].join("\n");
}

/** CSV of the current demo data, as a data: URL for the Export button. */
export const exportCsvUrl = () => "data:text/csv;charset=utf-8," + encodeURIComponent(csv());

export async function handle(path: string, init?: RequestInit): Promise<any> {
  await new Promise((r) => setTimeout(r, 120)); // feel like a network call
  const method = (init?.method || "GET").toUpperCase();
  const body = init?.body ? JSON.parse(String(init.body)) : {};
  const [route, query = ""] = path.split("?");
  const q = new URLSearchParams(query);
  const seg = route.split("/").filter(Boolean);
  const id = Number(seg[1]);
  const key = `${method} /${seg.map((s) => (/^\d+$/.test(s) ? ":id" : s)).join("/")}`;

  switch (key) {
    case "GET /auth/me": return { authenticated: true, expires_at: ago(-30) };
    case "POST /auth/login": return { authenticated: true };
    case "POST /auth/logout": return { authenticated: false };

    case "GET /jobs": return db.jobs.map(withExtras);
    case "POST /jobs": return withExtras(newJob(body));
    case "GET /jobs/:id": return withExtras(findJob(id));
    case "PATCH /jobs/:id": {
      const j = findJob(id);
      const { status, ...rest } = body;
      Object.assign(j, rest, { updated_at: nowISO() });
      if (status) setStatus(j, status);
      return withExtras(j);
    }
    case "DELETE /jobs/:id": db.jobs = db.jobs.filter((j) => j.id !== id); return { ok: true };
    case "POST /jobs/scrape": {
      const posting = { ...DEMO_POSTING, url: body.url, source: "jsonld", partial: false };
      return { ...posting, matches: matches(posting) };
    }
    case "POST /jobs/matches": return matches(body);
    case "POST /jobs/:id/fill": {
      const j = findJob(id);
      for (const [k, v] of Object.entries(body)) if (v && k in j && !(j as any)[k]) (j as any)[k] = v;
      if (body.url && !j.source.includes("url")) j.source = `${j.source} url`.trim();
      return withExtras(j);
    }
    case "POST /jobs/:id/merge": {
      const from = findJob(id), into = findJob(body.into_id);
      for (const [k, v] of Object.entries(from)) if (v && typeof v !== "object" && !(into as any)[k]) (into as any)[k] = v;
      into.email_updates = [...into.email_updates, ...from.email_updates].sort((a, b) => a.received_at.localeCompare(b.received_at));
      into.confirmed_by_email ||= from.confirmed_by_email;
      if (STATUSES.indexOf(from.status) > STATUSES.indexOf(into.status)) setStatus(into, from.status);
      db.emails.forEach((e) => { if (e.job_id === from.id) e.job_id = into.id; });
      db.deadlines.forEach((d) => { if (d.job_id === from.id) d.job_id = into.id; });
      db.contacts.forEach((c) => { if (c.job_id === from.id) c.job_id = into.id; });
      db.jobs = db.jobs.filter((j) => j !== from);
      return withExtras(into);
    }
    case "POST /jobs/bulk/status": body.ids.forEach((i: number) => setStatus(findJob(i), body.status)); return { updated: body.ids.length };
    case "POST /jobs/bulk/delete": db.jobs = db.jobs.filter((j) => !body.ids.includes(j.id)); return { deleted: body.ids.length };

    case "GET /stats": return stats();
    case "GET /stats/goals": return goals();
    case "GET /settings": return { follow_up_days: db.settings.follow_up_days, timezone: "America/New_York" };
    case "PUT /settings/follow_up_days": db.settings.follow_up_days = Number(body.value); return { ok: true };

    case "GET /h1b/status": return { years: [2021, 2022, 2023, 2024, 2025], imported_at: ago(30), source: "USCIS H-1B Employer Data Hub (sample)" };
    case "GET /h1b/search": {
      const term = norm(q.get("q") || "");
      return H1B_EMPLOYERS.filter((e) => norm(e.name).includes(term));
    }

    case "GET /outreach": return outreach();
    case "POST /outreach/contacts": {
      const c: OutreachContact = { id: ++seq, created_at: nowISO(), ...body };
      db.contacts.push(c);
      return c;
    }
    case "PATCH /outreach/contacts/:id": {
      const c = db.contacts.find((x) => x.id === Number(seg[2]));
      if (!c) throw new DemoError(404, "Contact not found");
      return Object.assign(c, body);
    }
    case "DELETE /outreach/contacts/:id": db.contacts = db.contacts.filter((c) => c.id !== Number(seg[2])); return { ok: true };

    case "GET /email/status":
      return {
        gmail_connected: true, llm_configured: true, pending: db.emails.filter((e) => e.state === "pending").length,
        auto_apply: db.settings.auto_apply, last_poll_at: db.settings.last_poll_at, last_error: "", poll_minutes: 10,
      };
    case "GET /email/events": {
      const state = q.get("state") || "pending";
      return db.emails.filter((e) => state === "all" || e.state === state).sort((a, b) => b.received_at.localeCompare(a.received_at)).map(emailOut);
    }
    case "POST /email/poll": db.settings.last_poll_at = nowISO(); return { status: "ok", fetched: 0, classified: 0, pending: 0, auto_applied: 0, more: false };
    case "PUT /email/auto-apply": db.settings.auto_apply = !!body.enabled; return { auto_apply: db.settings.auto_apply };
    case "POST /email/events/:id/apply":
    case "POST /email/events/:id/dismiss":
    case "POST /email/events/:id/undo": {
      const e = db.emails.find((x) => x.id === Number(seg[2]));
      if (!e) throw new DemoError(404, "Email not found");
      if (seg[3] === "apply") applyEmail(e, body);
      else if (seg[3] === "undo") undoEmail(e);
      else { if (e.state === "applied") throw new DemoError(400, "Undo it first."); e.state = "dismissed"; }
      return emailOut(e);
    }

    case "GET /deadlines": return db.deadlines.map(deadlineOut);
    case "GET /deadlines/pending-emails": return { count: db.emails.filter((e) => e.state === "pending" && e.due_kind).length };
    case "POST /deadlines": {
      const d = { id: ++seq, job_id: null, email_event_id: null, email_subject: "", gmail_url: "", kind: "other", title: "", scheduled: false, notes: "", done: false } as Deadline;
      deadlineFromInput(d, { date: "", ...body });
      db.deadlines.push(d);
      return deadlineOut(d);
    }
    case "PATCH /deadlines/:id": {
      const d = db.deadlines.find((x) => x.id === id);
      if (!d) throw new DemoError(404, "Not found");
      deadlineFromInput(d, body);
      return deadlineOut(d);
    }
    case "DELETE /deadlines/:id": db.deadlines = db.deadlines.filter((d) => d.id !== id); return { ok: true };
  }
  throw new DemoError(404, `The demo doesn't support ${method} ${route}`);
}
