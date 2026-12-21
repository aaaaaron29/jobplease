export const STATUSES = [
  "Saved",
  "Applied",
  "Assessment",
  "Phone Screen",
  "Interview",
  "Offer",
  "Rejected",
  "Ghosted",
] as const;

export type Status = typeof STATUSES[number];

export interface Job {
  id: number;
  title: string;
  company: string;
  location: string;
  work_mode: string;
  salary: string;
  description: string;
  summary: string;
  date_posted: string;
  url: string;
  status: Status;
  date_applied: string;
  notes: string;
  resume_version: string;
  priority: number;
  created_at: string;
  updated_at: string;
  status_changed_at: string;
  ref_ids: string;
  /** Space-separated: "url", "email", "manual". */
  source: string;
  history?: { status: string; changed_at: string; email_subject: string }[];
  /** An application-confirmation email has been applied to this job. */
  confirmed_by_email: boolean;
  /** Applied emails about this job, oldest first. */
  email_updates: { id: number; event_type: EmailEvent["event_type"]; received_at: string; subject: string }[];
  /** Emails matched to this job still waiting in the Inbox. */
  pending_emails: number;
  /** Deadlines and appointments on this job, soonest first. */
  deadlines?: { id: number; kind: DeadlineKind; title: string; due_at: string; has_time: boolean; scheduled: boolean; undated: boolean; done: boolean }[];
  /** H-1B Data Hub employer picked by hand: "" = match by company, "-" = hidden. */
  h1b_name?: string;
  h1b?: H1BSummary;
}

/** USCIS H-1B Employer Data Hub history for a job's employer (backend/h1b.py). */
export interface H1BSummary {
  state: "no_data" | "found" | "not_found" | "ignored";
  employers: string[];
  employer_count: number;
  years: { fy: number; new_approved: number; new_denied: number; other_approved: number }[];
  new_approved: number;
  new_denied: number;
  other_approved: number;
  trend: "up" | "down" | "flat" | "";
  cap_exempt: boolean;
  chosen: string;
  /** What the posting's text says about sponsorship. */
  posting: "no_sponsorship" | "sponsors" | "";
  posting_quote: string;
}

export interface JobMatch {
  id: number;
  company: string;
  title: string;
  status: string;
  source: string;
  reason: string;
  already_tracked: boolean;
}

export interface Stats {
  total: number;
  by_status: Record<string, number>;
  response_rate: number;
  avg_days_in_status: number;
  needs_follow_up: number;
  follow_up_days: number;
}

export interface GoalsData {
  today: number;
  week: number;
  week_start: string;
  daily: { date: string; count: number }[];
  weeks: { week_start: string; week_end: string; count: number; is_current: boolean }[];
  daily_goal: number;
  weekly_goal: number;
}

export interface ScrapedJob {
  title: string;
  company: string;
  location: string;
  work_mode: string;
  salary: string;
  description: string;
  summary: string;
  date_posted: string;
  url: string;
  source: string;
  partial: boolean;
  ref_id: string;
  matches: JobMatch[];
}

export const statusClass = (s: string) => "s-" + s.replace(" ", "");

export type EmailAction = "create" | "update" | "none" | "review";

export interface EmailEvent {
  id: number;
  gmail_id: string;
  received_at: string;
  sender: string;
  subject: string;
  snippet: string;
  event_type: "confirmation" | "rejection" | "assessment" | "interview" | "offer" | "other";
  company: string;
  role: string;
  confidence: number;
  summary: string;
  error: string;
  proposed_action: EmailAction;
  proposed_status: string;
  reason: string;
  job_id: number | null;
  job_title: string;
  job_company: string;
  job_status: string;
  state: "pending" | "applied" | "dismissed";
  auto_applied: boolean;
  created_job: boolean;
  gmail_url: string;
  /** Deadline or appointment the email states, if any ("undated": asks for something, no date). */
  due_at: string | null;
  due_has_time: boolean;
  due_kind: "deadline" | "scheduled" | "undated" | "";
}

export type DeadlineKind = "assessment" | "interview" | "offer" | "other";

export interface Deadline {
  id: number;
  job_id: number | null;
  job_company: string;
  job_title: string;
  job_status: string;
  email_event_id: number | null;
  email_subject: string;
  gmail_url: string;
  kind: DeadlineKind;
  title: string;
  due_at: string;
  has_time: boolean;
  /** Happens at due_at (an interview) rather than being due by it. */
  scheduled: boolean;
  /** No date given: "do this soon". due_at is then when it came in. */
  undated: boolean;
  /** YYYY-MM-DD ("" when undated) and HH:MM ("" for a whole day) in the app timezone, for editing. */
  local_date: string;
  local_time: string;
  notes: string;
  done: boolean;
}

export interface DeadlineInput {
  job_id?: number | null;
  kind?: DeadlineKind;
  title?: string;
  date?: string;
  time?: string;
  scheduled?: boolean;
  notes?: string;
  done?: boolean;
}

export interface EmailStatus {
  gmail_connected: boolean;
  llm_configured: boolean;
  pending: number;
  auto_apply: boolean;
  last_poll_at: string | null;
  last_error: string;
  poll_minutes: number;
}

export interface PollResult {
  status: "ok" | "busy";
  fetched?: number;
  classified?: number;
  pending?: number;
  auto_applied?: number;
  more?: boolean;
}

export const OUTREACH_STATUSES = ["Not Started", "Drafted", "Sent", "Replied", "No Response"] as const;
export type OutreachStatus = typeof OUTREACH_STATUSES[number];

export const RELATIONSHIP_TYPES = ["Alumni", "HR / Recruiter", "In the Role", "Team Member", "Other"] as const;

export interface OutreachContact {
  id: number;
  job_id: number;
  name: string;
  title: string;
  contact_type: string;
  linkedin_url: string;
  message: string;
  status: OutreachStatus;
  notes: string;
  created_at: string;
}

export interface OutreachJob {
  job_id: number;
  title: string;
  company: string;
  location: string;
  work_mode: string;
  status: string;
  date_applied: string;
  url: string;
  description: string;
  contacts: OutreachContact[];
}
