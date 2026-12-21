/**
 * Fictional sample data for the static demo (`npm run build:demo`).
 * Every company, person, ID, and email here is invented. Dates are relative to
 * the moment the page loads, so follow-ups, deadlines, and goals always look current.
 */
import type { Deadline, DeadlineKind, EmailEvent, H1BSummary, Job, OutreachContact, Status } from "../types";

const DAY = 86_400_000;
const HOUR = 3_600_000;
const now = Date.now();

/** UTC ISO string `days` days (and `hours` hours) before now; negative = in the future. */
export const ago = (days: number, hours = 0) => new Date(now - days * DAY - hours * HOUR).toISOString();
/** Calendar day (America/New_York) `days` ago, as YYYY-MM-DD. */
export const dayAgo = (days: number) =>
  new Date(now - days * DAY).toLocaleDateString("en-CA", { timeZone: "America/New_York" });

const FY = [2021, 2022, 2023, 2024, 2025];

function h1b(employer: string, perYear: number[], other: number[], extra: Partial<H1BSummary> = {}): H1BSummary {
  const years = FY.map((fy, i) => ({ fy, new_approved: perYear[i], new_denied: Math.round(perYear[i] * 0.03), other_approved: other[i] }));
  const sum = (k: "new_approved" | "new_denied" | "other_approved") => years.reduce((a, y) => a + y[k], 0);
  const first = perYear[0] + perYear[1], last = perYear[3] + perYear[4];
  return {
    state: "found", employers: [employer], employer_count: 1, years,
    new_approved: sum("new_approved"), new_denied: sum("new_denied"), other_approved: sum("other_approved"),
    trend: last > first * 1.2 ? "up" : last < first * 0.8 ? "down" : "flat",
    cap_exempt: false, chosen: "", posting: "", posting_quote: "", ...extra,
  };
}
const NO_RECORD: H1BSummary = {
  state: "not_found", employers: [], employer_count: 0, years: FY.map((fy) => ({ fy, new_approved: 0, new_denied: 0, other_approved: 0 })),
  new_approved: 0, new_denied: 0, other_approved: 0, trend: "", cap_exempt: false, chosen: "", posting: "", posting_quote: "",
};

/** Employers the H-1B picker can search. */
export const H1B_EMPLOYERS = [
  { name: "ACME ROBOTICS INC", state: "CA", new_approved: 212, other_approved: 540 },
  { name: "ACME ROBOTICS SERVICES LLC", state: "TX", new_approved: 9, other_approved: 31 },
  { name: "GLOBEX SYSTEMS CORP", state: "NY", new_approved: 486, other_approved: 1302 },
  { name: "NORTHWIND ANALYTICS LLC", state: "WA", new_approved: 64, other_approved: 150 },
  { name: "BLUEFIN LABS INC", state: "MA", new_approved: 17, other_approved: 44 },
  { name: "PINECREST BANK NA", state: "NC", new_approved: 0, other_approved: 23 },
  { name: "ZEPHYR CLOUD INC", state: "WA", new_approved: 131, other_approved: 377 },
  { name: "QUARRY DATA INC", state: "IL", new_approved: 38, other_approved: 82 },
  { name: "SOLACE AI INC", state: "CA", new_approved: 45, other_approved: 61 },
];

interface Seed {
  company: string; title: string; status: Status; location: string; work_mode: string; salary?: string;
  appliedDaysAgo?: number; changedDaysAgo: number; priority?: number; source?: string; confirmed?: boolean;
  notes?: string; resume?: string; ref?: string; h1b?: H1BSummary; summary?: string;
  updates?: { type: EmailEvent["event_type"]; daysAgo: number; subject: string }[];
}

const SEEDS: Seed[] = [
  {
    company: "Acme Robotics", title: "Software Engineer, Perception", status: "Interview", location: "San Jose, CA", work_mode: "Hybrid",
    salary: "$135k–$165k", appliedDaysAgo: 24, changedDaysAgo: 3, priority: 5, source: "url", confirmed: true, ref: "R0456789",
    resume: "v4-robotics", notes: "Onsite loop is 4 rounds. Review the sensor-fusion project.",
    summary: "Build perception pipelines (camera + lidar) for warehouse robots. C++ and Python, ROS 2.",
    h1b: h1b("ACME ROBOTICS INC", [31, 38, 44, 47, 52], [96, 104, 110, 112, 118]),
    updates: [
      { type: "confirmation", daysAgo: 24, subject: "Thank you for applying to Acme Robotics" },
      { type: "assessment", daysAgo: 17, subject: "Acme Robotics: online coding assessment" },
      { type: "interview", daysAgo: 3, subject: "Invitation: virtual onsite with Acme Robotics" },
    ],
  },
  {
    company: "Globex Systems", title: "Backend Engineer I", status: "Phone Screen", location: "New York, NY", work_mode: "Onsite",
    salary: "$140k–$155k", appliedDaysAgo: 15, changedDaysAgo: 2, priority: 4, source: "url manual", confirmed: true, ref: "GLX-20931",
    resume: "v4-backend", summary: "Payments ledger team. Go, Postgres, Kafka.",
    h1b: h1b("GLOBEX SYSTEMS CORP", [88, 95, 101, 99, 103], [240, 255, 268, 270, 269]),
    updates: [
      { type: "confirmation", daysAgo: 15, subject: "Your application to Globex Systems" },
      { type: "interview", daysAgo: 2, subject: "Next steps: recruiter call with Globex" },
    ],
  },
  {
    company: "Northwind Analytics", title: "Data Engineer", status: "Assessment", location: "Seattle, WA", work_mode: "Remote",
    salary: "$120k–$140k", appliedDaysAgo: 9, changedDaysAgo: 1, priority: 4, source: "email", confirmed: true,
    h1b: h1b("NORTHWIND ANALYTICS LLC", [9, 11, 12, 15, 17], [25, 28, 30, 32, 35]),
    updates: [
      { type: "confirmation", daysAgo: 9, subject: "Northwind Analytics: application received" },
      { type: "assessment", daysAgo: 1, subject: "Complete your take-home for Northwind" },
    ],
  },
  {
    company: "Zephyr Cloud", title: "Site Reliability Engineer", status: "Offer", location: "Remote (US)", work_mode: "Remote",
    salary: "$150k–$175k", appliedDaysAgo: 41, changedDaysAgo: 1, priority: 5, source: "url", confirmed: true, ref: "4821",
    notes: "Offer call scheduled. Compare equity with the Acme loop outcome.", resume: "v3-infra",
    h1b: h1b("ZEPHYR CLOUD INC", [20, 23, 26, 29, 33], [70, 72, 75, 78, 82]),
    updates: [
      { type: "confirmation", daysAgo: 41, subject: "Thanks for applying to Zephyr Cloud" },
      { type: "interview", daysAgo: 20, subject: "Zephyr Cloud: final round schedule" },
      { type: "offer", daysAgo: 1, subject: "Your offer from Zephyr Cloud" },
    ],
  },
  {
    company: "Bluefin Labs", title: "ML Engineer, New Grad", status: "Applied", location: "Boston, MA", work_mode: "Hybrid",
    appliedDaysAgo: 19, changedDaysAgo: 19, priority: 3, source: "url", confirmed: false,
    h1b: h1b("BLUEFIN LABS INC", [2, 3, 3, 4, 5], [8, 8, 9, 9, 10]),
  },
  {
    company: "Pinecrest Bank", title: "Software Engineer, Fraud Platform", status: "Applied", location: "Charlotte, NC", work_mode: "Onsite",
    salary: "$110k–$125k", appliedDaysAgo: 16, changedDaysAgo: 16, priority: 2, source: "url", confirmed: true,
    h1b: { ...h1b("PINECREST BANK NA", [0, 0, 0, 0, 0], [4, 5, 4, 5, 5]) },
    updates: [{ type: "confirmation", daysAgo: 16, subject: "Pinecrest Bank – we received your application" }],
  },
  {
    company: "Quarry Data", title: "Full Stack Engineer", status: "Rejected", location: "Chicago, IL", work_mode: "Hybrid",
    appliedDaysAgo: 30, changedDaysAgo: 6, priority: 3, source: "email", confirmed: true,
    h1b: h1b("QUARRY DATA INC", [6, 7, 8, 8, 9], [15, 16, 16, 17, 18]),
    updates: [
      { type: "confirmation", daysAgo: 30, subject: "Quarry Data application confirmation" },
      { type: "rejection", daysAgo: 6, subject: "Update on your Quarry Data application" },
    ],
  },
  {
    company: "Solace AI", title: "Applied AI Engineer", status: "Saved", location: "San Francisco, CA", work_mode: "Onsite",
    salary: "$160k–$190k", changedDaysAgo: 2, priority: 5, source: "url", confirmed: false,
    notes: "Referral possible through a former classmate. Ask before applying.",
    h1b: h1b("SOLACE AI INC", [0, 2, 8, 15, 20], [4, 8, 12, 17, 20]),
  },
  {
    company: "Halcyon Energy", title: "Software Engineer, Grid Forecasting", status: "Applied", location: "Denver, CO", work_mode: "Hybrid",
    appliedDaysAgo: 4, changedDaysAgo: 4, priority: 4, source: "url", confirmed: true, h1b: NO_RECORD,
    updates: [{ type: "confirmation", daysAgo: 4, subject: "Halcyon Energy: thanks for your interest" }],
  },
  {
    company: "Kestrel Security", title: "Security Engineer I", status: "Applied", location: "Austin, TX", work_mode: "Onsite",
    appliedDaysAgo: 3, changedDaysAgo: 3, priority: 3, source: "url", confirmed: false,
    h1b: { ...NO_RECORD, posting: "no_sponsorship", posting_quote: "Applicants must be authorized to work in the U.S. without sponsorship." },
  },
  {
    company: "Redwood Mobility", title: "Embedded Software Engineer", status: "Ghosted", location: "Detroit, MI", work_mode: "Onsite",
    appliedDaysAgo: 52, changedDaysAgo: 22, priority: 2, source: "url", confirmed: true, h1b: NO_RECORD,
    updates: [{ type: "confirmation", daysAgo: 52, subject: "Redwood Mobility careers: application received" }],
  },
  {
    company: "Tidewater Logistics", title: "Platform Engineer", status: "Applied", location: "Remote (US)", work_mode: "Remote",
    appliedDaysAgo: 1, changedDaysAgo: 1, priority: 3, source: "email", confirmed: true, h1b: NO_RECORD,
    updates: [{ type: "confirmation", daysAgo: 1, subject: "Tidewater Logistics – application submitted" }],
  },
];

// Older applications that fill out the table, the Goals chart, and the stats.
const FILLER: [string, string, Status, number, number][] = [
  ["Lumen Freight", "Software Engineer", "Rejected", 48, 33],
  ["Saltmarsh Foods", "Data Analyst, Engineering", "Ghosted", 45, 28],
  ["Meridian Insurance", "Associate Software Engineer", "Rejected", 38, 21],
  ["Vantage Games", "Gameplay Engineer", "Applied", 35, 35],
  ["Juniper Learning", "Frontend Engineer", "Rejected", 27, 12],
  ["Corvid Health", "Software Engineer, Clinical Data", "Applied", 22, 22],
  ["Larkspur Media", "Backend Engineer", "Rejected", 20, 9],
  ["Copperline Telecom", "Network Automation Engineer", "Applied", 13, 13],
  ["Silverleaf Retail", "Software Engineer II", "Applied", 11, 11],
  ["Harbor & Finch", "Python Developer", "Rejected", 10, 4],
  ["Aster Biotech", "Research Software Engineer", "Applied", 8, 8],
  ["Ironwood Capital", "Software Engineer, Trading Tools", "Applied", 6, 6],
  ["Foxglove Studios", "Tools Engineer", "Applied", 5, 5],
  ["Granite Peak Health", "Software Engineer", "Applied", 2, 2],
  ["Willow Robotics", "Controls Software Engineer", "Applied", 0, 0],
  ["Beacon Civic Tech", "Software Engineer", "Applied", 0, 0],
];

const CITIES = ["Atlanta, GA", "Pittsburgh, PA", "Remote (US)", "Raleigh, NC", "Portland, OR", "Minneapolis, MN", "Phoenix, AZ", "Columbus, OH"];

let nextEventId = 100;

function build(s: Seed, id: number): Job {
  const updates = (s.updates || []).map((u) => ({ id: nextEventId++, event_type: u.type, received_at: ago(u.daysAgo, 3), subject: u.subject }));
  const slug = s.company.toLowerCase().replace(/[^a-z]+/g, "");
  const history: Job["history"] = [];
  if (s.appliedDaysAgo !== undefined) history.push({ status: "Applied", changed_at: ago(s.appliedDaysAgo, 2), email_subject: "" });
  for (const u of s.updates || []) {
    const st = { assessment: "Assessment", interview: s.status === "Phone Screen" ? "Phone Screen" : "Interview", offer: "Offer", rejection: "Rejected" }[u.type as string];
    if (st) history.push({ status: st, changed_at: ago(u.daysAgo, 3), email_subject: u.subject });
  }
  if (s.status === "Ghosted") history.push({ status: "Ghosted", changed_at: ago(s.changedDaysAgo), email_subject: "" });
  const created = ago(s.appliedDaysAgo ?? s.changedDaysAgo, 4);
  return {
    id, title: s.title, company: s.company, location: s.location, work_mode: s.work_mode, salary: s.salary || "",
    description: s.summary ? `${s.summary}\n\nAbout the role (sample text): ship production code with a small team, own services end to end, and work with product and design.` : "",
    summary: s.summary || "", date_posted: "", url: s.source?.includes("url") ? `https://careers.example.com/${slug}/jobs/${s.ref || id}` : "",
    status: s.status, date_applied: s.appliedDaysAgo !== undefined ? dayAgo(s.appliedDaysAgo) : "",
    notes: s.notes || "", resume_version: s.resume || "", priority: s.priority || 0,
    created_at: created, updated_at: ago(s.changedDaysAgo), status_changed_at: ago(s.changedDaysAgo),
    ref_ids: s.ref || "", source: s.source || "url", history, confirmed_by_email: !!s.confirmed,
    email_updates: updates, pending_emails: 0, deadlines: [], h1b_name: "", h1b: s.h1b,
  };
}

export function seedJobs(): Job[] {
  const jobs = SEEDS.map((s, i) => build(s, i + 1));
  FILLER.forEach(([company, title, status, applied, changed], i) => {
    jobs.push(build({
      company, title, status, location: CITIES[i % CITIES.length], work_mode: i % 3 ? "Hybrid" : "Remote",
      appliedDaysAgo: applied, changedDaysAgo: changed, priority: 1 + (i % 3), source: i % 2 ? "url" : "email",
      confirmed: i % 4 !== 1, h1b: i % 3 === 0 ? NO_RECORD : undefined,
      updates: status === "Rejected" ? [{ type: "rejection", daysAgo: changed, subject: `Your application with ${company}` }] : [],
    }, jobs.length + 1));
  });
  return jobs;
}

/** Inbox: four emails waiting for review, two already applied. Job IDs refer to seedJobs(). */
export function seedEmails(): EmailEvent[] {
  const base = {
    gmail_id: "", error: "", job_title: "", job_company: "", job_status: "", auto_applied: false, created_job: false,
    gmail_url: "https://mail.google.com/", due_at: null as string | null, due_has_time: false, due_kind: "" as EmailEvent["due_kind"],
  };
  return [
    {
      ...base, id: 1, received_at: ago(0, 2), sender: "no-reply@greenhouse.example", subject: "Thanks for applying to Marlowe Robotics!",
      snippet: "We've received your application for Robotics Software Engineer and our team will review it shortly…",
      event_type: "confirmation", company: "Marlowe Robotics", role: "Robotics Software Engineer", confidence: 0.97,
      summary: "Application confirmation for Robotics Software Engineer.", proposed_action: "create", proposed_status: "Applied",
      reason: "No tracked job at Marlowe Robotics.", job_id: null, state: "pending",
    },
    {
      ...base, id: 2, received_at: ago(0, 5), sender: "talent@bluefinlabs.example", subject: "Bluefin Labs – Next steps for ML Engineer, New Grad",
      snippet: "Please book a 30-minute phone screen with our recruiting team using the link below by Friday…",
      event_type: "interview", company: "Bluefin Labs", role: "ML Engineer, New Grad", confidence: 0.93,
      summary: "Recruiter asks to book a phone screen.", proposed_action: "update", proposed_status: "Phone Screen",
      reason: "Matched by company and title.", job_id: 5, state: "pending", due_at: ago(-4), due_has_time: false, due_kind: "deadline",
    },
    {
      ...base, id: 3, received_at: ago(1, 1), sender: "noreply@myworkday.example", subject: "Update on your application",
      snippet: "Thank you for your interest in Corvid Health. After careful consideration, we have decided to move forward with other candidates…",
      event_type: "rejection", company: "Corvid Health", role: "", confidence: 0.91,
      summary: "Rejection; the email doesn't name the role.", proposed_action: "update", proposed_status: "Rejected",
      reason: "Matched by company (one open application).", job_id: 18, state: "pending",
    },
    {
      ...base, id: 4, received_at: ago(1, 6), sender: "careers@globexsystems.example", subject: "Globex Systems – coding exercise",
      snippet: "As part of the process for one of our engineering roles, please complete the following exercise…",
      event_type: "assessment", company: "Globex Systems", role: "", confidence: 0.72,
      summary: "Coding exercise, role not stated.", proposed_action: "review", proposed_status: "Assessment",
      reason: "The email doesn't name the role, so the match is uncertain.", job_id: null, state: "pending",
      due_kind: "undated",
    },
    {
      ...base, id: 5, received_at: ago(1, 3), sender: "offers@zephyrcloud.example", subject: "Your offer from Zephyr Cloud",
      snippet: "We're thrilled to extend you an offer for the Site Reliability Engineer position…",
      event_type: "offer", company: "Zephyr Cloud", role: "Site Reliability Engineer", confidence: 0.99,
      summary: "Offer extended.", proposed_action: "update", proposed_status: "Offer", reason: "Matched by requisition ID 4821.",
      job_id: 4, state: "applied",
    },
    {
      ...base, id: 6, received_at: ago(1, 4), sender: "no-reply@lever.example", subject: "Tidewater Logistics – application submitted",
      snippet: "Hi there, thanks for applying for Platform Engineer at Tidewater Logistics…",
      event_type: "confirmation", company: "Tidewater Logistics", role: "Platform Engineer", confidence: 0.98,
      summary: "Application confirmation.", proposed_action: "create", proposed_status: "Applied", reason: "No tracked job at Tidewater Logistics.",
      job_id: 12, state: "applied", auto_applied: true, created_job: true,
    },
  ];
}

type DSeed = { job_id: number | null; kind: DeadlineKind; title: string; inDays: number; hour?: number; scheduled?: boolean; undated?: boolean; subject?: string; done?: boolean };

const DEADLINES: DSeed[] = [
  { job_id: 1, kind: "interview", title: "Virtual onsite (4 rounds)", inDays: 2, hour: 15, scheduled: true, subject: "Invitation: virtual onsite with Acme Robotics" },
  { job_id: 3, kind: "assessment", title: "Take-home: pipeline exercise", inDays: 1, hour: 23, subject: "Complete your take-home for Northwind" },
  { job_id: 2, kind: "interview", title: "Recruiter call", inDays: 5, hour: 11, scheduled: true, subject: "Next steps: recruiter call with Globex" },
  { job_id: 4, kind: "offer", title: "Respond to offer", inDays: 9, subject: "Your offer from Zephyr Cloud" },
  { job_id: 8, kind: "other", title: "Ask about a referral before applying", inDays: 0, undated: true },
  { job_id: 1, kind: "assessment", title: "Online coding assessment", inDays: -15, hour: 23, subject: "Acme Robotics: online coding assessment", done: true },
];

/** UTC instant for a wall-clock time in America/New_York. */
export function nyToUtc(date: string, time: string): Date {
  const [y, m, d] = date.split("-").map(Number);
  const [hh, mm] = (time || "00:00").split(":").map(Number);
  const guess = Date.UTC(y, m - 1, d, hh, mm);
  const asNy = new Date(new Date(guess).toLocaleString("en-US", { timeZone: "America/New_York" }));
  const asUtc = new Date(new Date(guess).toLocaleString("en-US", { timeZone: "UTC" }));
  return new Date(guess + (asUtc.getTime() - asNy.getTime()));
}

export function seedDeadlines(jobs: Job[]): Deadline[] {
  return DEADLINES.map((s, i) => {
    const date = dayAgo(-s.inDays);
    const time = s.hour !== undefined ? `${String(s.hour).padStart(2, "0")}:${s.hour === 23 ? "59" : "00"}` : "";
    const job = jobs.find((j) => j.id === s.job_id);
    return {
      id: i + 1, job_id: s.job_id, job_company: job?.company || "", job_title: job?.title || "", job_status: job?.status || "",
      email_event_id: null, email_subject: s.subject || "", gmail_url: s.subject ? "https://mail.google.com/" : "",
      kind: s.kind, title: s.title, due_at: s.undated ? ago(1) : nyToUtc(date, time).toISOString(), has_time: !!time,
      scheduled: !!s.scheduled, undated: !!s.undated, local_date: s.undated ? "" : date, local_time: time, notes: "", done: !!s.done,
    };
  });
}

export function seedContacts(): OutreachContact[] {
  const c = (id: number, job_id: number, name: string, title: string, contact_type: string, status: OutreachContact["status"], message = "", notes = "") =>
    ({ id, job_id, name, title, contact_type, linkedin_url: "https://www.linkedin.com/", message, status, notes, created_at: ago(10 - id) });
  return [
    c(1, 1, "Jordan Rivera", "Senior Software Engineer, Perception", "In the Role", "Replied",
      "Hi Jordan, I applied for the Perception role and would love to hear how the team approaches sensor fusion.", "Offered to share interview tips."),
    c(2, 1, "Sam Okafor", "Technical Recruiter", "HR / Recruiter", "Sent", "Hi Sam, following up on my onsite scheduling."),
    c(3, 8, "Priya Natarajan", "ML Engineer", "Alumni", "Drafted", "Hi Priya, fellow alum here. I'm looking at the Applied AI Engineer role…"),
    c(4, 5, "Alex Chen", "Engineering Manager", "Team Member", "No Response", "Hi Alex, I applied for the New Grad ML role on your team."),
    c(5, 2, "Morgan Lee", "Backend Engineer", "Alumni", "Not Started"),
  ];
}

/** What "scraping" any pasted URL returns in the demo. */
export const DEMO_POSTING = {
  title: "Platform Engineer, Developer Experience", company: "Zephyr Cloud", location: "Seattle, WA", work_mode: "Hybrid",
  salary: "$145k–$170k", date_posted: dayAgo(3), ref_id: "5190",
  summary: "Build the internal developer platform: CI, preview environments, and service templates.",
  description: "Build the internal developer platform: CI, preview environments, and service templates.\n\nSample posting text for the demo. In the real app the scraper reads JSON-LD, the page's HTML, a headless browser render, or asks Claude, in that order.",
};
