import type { Job, JobMatch, ScrapedJob, Stats, GoalsData, OutreachContact, OutreachJob, EmailEvent, EmailStatus, PollResult, Deadline, DeadlineInput } from "./types";

const API = "/api";

/** Fired on window when any API call returns 401, so the app can show the login screen. */
export const AUTH_REQUIRED_EVENT = "auth:required";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** True in the static demo build (`npm run build:demo`): no backend, fictional data in memory. */
export const DEMO = import.meta.env.VITE_DEMO === "1";

async function req<T>(path: string, init?: RequestInit, { authEvent = true } = {}): Promise<T> {
  if (DEMO) {
    const demo = await import("./demo/server");
    try {
      return await demo.handle(path, init);
    } catch (e: any) {
      throw new ApiError(e?.status ?? 500, e?.message ?? "Demo error");
    }
  }
  const res = await fetch(API + path, {
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    ...init,
  });
  if (!res.ok) {
    if (res.status === 401 && authEvent) window.dispatchEvent(new Event(AUTH_REQUIRED_EVENT));
    let detail = res.statusText;
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") detail = body.detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detail || `HTTP ${res.status}`);
  }
  return res.json();
}

export const h1bApi = {
  status: () => req<{ years: number[]; imported_at: string; source: string }>("/h1b/status"),
  search: (q: string) =>
    req<{ name: string; state: string; new_approved: number; other_approved: number }[]>(`/h1b/search?q=${encodeURIComponent(q)}`),
};

export const auth = {
  me: () => req<{ authenticated: boolean; expires_at: string }>("/auth/me", undefined, { authEvent: false }),
  login: (password: string) =>
    req<{ authenticated: boolean }>("/auth/login", { method: "POST", body: JSON.stringify({ password }) }, { authEvent: false }),
  logout: () => req<{ authenticated: boolean }>("/auth/logout", { method: "POST" }, { authEvent: false }),
};

export const api = {
  listJobs: () => req<Job[]>("/jobs"),
  getJob: (id: number) => req<Job>(`/jobs/${id}`),
  createJob: (data: Partial<Job>) =>
    req<Job>("/jobs", { method: "POST", body: JSON.stringify(data) }),
  updateJob: (id: number, data: Partial<Job>) =>
    req<Job>(`/jobs/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteJob: (id: number) =>
    req<{ ok: boolean }>(`/jobs/${id}`, { method: "DELETE" }),
  scrape: (url: string) =>
    req<ScrapedJob>("/jobs/scrape", { method: "POST", body: JSON.stringify({ url }) }),
  /** Existing jobs a job about to be created may duplicate (e.g. one an email created first). */
  matchJobs: (posting: Partial<ScrapedJob>) =>
    req<JobMatch[]>("/jobs/matches", { method: "POST", body: JSON.stringify(posting) }),
  /** Merge job `id` (a duplicate) into `intoId`; `id` is deleted and its emails move over. */
  mergeJob: (id: number, intoId: number) =>
    req<Job>(`/jobs/${id}/merge`, { method: "POST", body: JSON.stringify({ into_id: intoId }) }),
  /** Fill an existing job's blank fields from a scraped posting (never overwrites). */
  fillJob: (id: number, posting: Partial<ScrapedJob>) =>
    req<Job>(`/jobs/${id}/fill`, { method: "POST", body: JSON.stringify(posting) }),
  bulkStatus: (ids: number[], status: string) =>
    req<{ updated: number }>("/jobs/bulk/status", {
      method: "POST",
      body: JSON.stringify({ ids, status }),
    }),
  bulkDelete: (ids: number[]) =>
    req<{ deleted: number }>("/jobs/bulk/delete", {
      method: "POST",
      body: JSON.stringify({ ids }),
    }),
  stats: () => req<Stats>("/stats"),
  goals: () => req<GoalsData>("/stats/goals"),
  getSettings: () => req<{ follow_up_days: number; timezone: string }>("/settings"),
  setSetting: (key: string, value: string) =>
    req(`/settings/${key}`, { method: "PUT", body: JSON.stringify({ value }) }),
  exportCsvUrl: () => `${API}/export/csv`,
  /** Demo only: there is no server to download from, so the CSV is built in the browser. */
  exportDemoCsv: async () => {
    if (!DEMO) return;
    const { exportCsvUrl } = await import("./demo/server");
    Object.assign(document.createElement("a"), { href: exportCsvUrl(), download: "jobs-demo.csv" }).click();
  },
  listOutreach: () => req<OutreachJob[]>("/outreach"),
  createContact: (data: Omit<OutreachContact, "id" | "created_at">) =>
    req<OutreachContact>("/outreach/contacts", { method: "POST", body: JSON.stringify(data) }),
  updateContact: (id: number, data: Partial<OutreachContact>) =>
    req<OutreachContact>(`/outreach/contacts/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteContact: (id: number) =>
    req<{ ok: boolean }>(`/outreach/contacts/${id}`, { method: "DELETE" }),
};

export interface ApplyEdits {
  action?: "create" | "update" | "none";
  job_id?: number;
  status?: string;
  company?: string;
  role?: string;
}

export const deadlines = {
  list: () => req<Deadline[]>("/deadlines"),
  pendingEmails: () => req<{ count: number }>("/deadlines/pending-emails"),
  create: (d: DeadlineInput) => req<Deadline>("/deadlines", { method: "POST", body: JSON.stringify(d) }),
  update: (id: number, d: DeadlineInput) =>
    req<Deadline>(`/deadlines/${id}`, { method: "PATCH", body: JSON.stringify(d) }),
  remove: (id: number) => req<{ ok: boolean }>(`/deadlines/${id}`, { method: "DELETE" }),
};

export const email = {
  status: () => req<EmailStatus>("/email/status"),
  events: (state: "pending" | "applied" | "dismissed" | "all" = "pending") =>
    req<EmailEvent[]>(`/email/events?state=${state}`),
  poll: () => req<PollResult>("/email/poll", { method: "POST", body: "{}" }),
  apply: (id: number, edits: ApplyEdits = {}) =>
    req<EmailEvent>(`/email/events/${id}/apply`, { method: "POST", body: JSON.stringify(edits) }),
  dismiss: (id: number) => req<EmailEvent>(`/email/events/${id}/dismiss`, { method: "POST", body: "{}" }),
  undo: (id: number) => req<EmailEvent>(`/email/events/${id}/undo`, { method: "POST", body: "{}" }),
  setAutoApply: (enabled: boolean) =>
    req<{ auto_apply: boolean }>("/email/auto-apply", { method: "PUT", body: JSON.stringify({ enabled }) }),
};
