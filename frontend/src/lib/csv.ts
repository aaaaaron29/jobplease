import type { Job } from "../types";
import { STATUSES } from "../types";

/** Parse RFC 4180 CSV text (quoted fields, "" escapes, CRLF or LF) into rows of strings. */
export function parseCsv(text: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
  let quoted = false;
  const src = text.replace(/^\uFEFF/, "");
  for (let i = 0; i < src.length; i++) {
    const c = src[i];
    if (quoted) {
      if (c === '"' && src[i + 1] === '"') { field += '"'; i++; }
      else if (c === '"') quoted = false;
      else field += c;
    } else if (c === '"') quoted = true;
    else if (c === ",") { row.push(field); field = ""; }
    else if (c === "\n" || c === "\r") {
      if (c === "\r" && src[i + 1] === "\n") i++;
      row.push(field); field = "";
      rows.push(row); row = [];
    } else field += c;
  }
  if (field !== "" || row.length) { row.push(field); rows.push(row); }
  return rows.filter((r) => r.some((v) => v.trim() !== ""));
}

/** Columns copied straight onto a job; the same names Export CSV writes. */
const FIELDS = ["title", "company", "location", "work_mode", "salary", "status", "date_applied",
  "url", "resume_version", "notes", "summary", "date_posted"] as const;

/** Other header names accepted for a field. */
const ALIASES: Record<string, string> = {
  job_title: "title", role: "title", position: "title",
  employer: "company", company_name: "company",
  applied: "date_applied", applied_date: "date_applied", date: "date_applied", applied_on: "date_applied",
  link: "url", job_url: "url", posting_url: "url",
  note: "notes", comments: "notes",
};

/** Date columns for a stage the job passed through: recorded in its status history on import. */
const STAGE_DATES: Record<string, string> = { interview_date: "Interview", offer_date: "Offer" };

/** Columns with no field of their own, kept as a line in the notes. */
const NOTE_LINES: Record<string, string> = {
  interview_date: "Interview", rejected_date: "Rejected", offer_date: "Offer", follow_up_date: "Follow up",
};

export interface ImportRow {
  job: Partial<Job>;
  rawStatus: string; // as written in the file, before mapping
  passed: string[]; // stages a date column says the job reached, e.g. ["Interview"]
}

export interface ParsedImport {
  rows: ImportRow[];
  ignored: string[]; // header names that were not used
}

const norm = (h: string) => h.trim().toLowerCase().replace(/[\s-]+/g, "_");

/** Turn parsed CSV rows (header first) into jobs. Fails when there is no title or company column. */
export function toImportRows(table: string[][]): ParsedImport {
  const [header, ...body] = table;
  if (!header) throw new Error("The file is empty.");
  const keys = header.map((h) => { const n = norm(h); return ALIASES[n] ?? n; });
  if (!keys.includes("title") && !keys.includes("company")) {
    throw new Error("No title or company column found. The first row must be a header.");
  }
  const ignored = header.filter((_, i) => !(FIELDS as readonly string[]).includes(keys[i])
    && !(keys[i] in NOTE_LINES) && keys[i] !== "priority");
  const rows = body.map((cells) => {
    const job: Record<string, unknown> = {};
    const extra: string[] = [];
    const passed: string[] = [];
    keys.forEach((k, i) => {
      const v = (cells[i] ?? "").trim();
      if (!v) return;
      if ((FIELDS as readonly string[]).includes(k)) job[k] = v;
      else if (k === "priority") { const p = parseInt(v, 10); if (p >= 1 && p <= 5) job.priority = p; }
      else if (k in NOTE_LINES) {
        extra.push(`${NOTE_LINES[k]}: ${v}`);
        if (k in STAGE_DATES) passed.push(STAGE_DATES[k]);
      }
    });
    if (extra.length) job.notes = [job.notes, ...extra].filter(Boolean).join("\n");
    const rawStatus = String(job.status ?? "");
    return { job: job as Partial<Job>, rawStatus, passed };
  }).filter((r) => r.job.title || r.job.company);
  return { rows, ignored };
}

/** The app status a file's status matches, ignoring case; undefined when it matches none. */
export function knownStatus(raw: string): string | undefined {
  return STATUSES.find((s) => s.toLowerCase() === raw.trim().toLowerCase());
}

/** Key used to spot a job that is already tracked: company and title, case and spacing ignored. */
export const dupKey = (j: Partial<Job>) =>
  `${(j.company ?? "").trim().toLowerCase().replace(/\s+/g, " ")}|${(j.title ?? "").trim().toLowerCase().replace(/\s+/g, " ")}`;
