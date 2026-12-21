import { useEffect, useState } from "react";
import { Plus, Trash2, ExternalLink, Copy, Check, ChevronDown, ChevronRight, X } from "lucide-react";
import { api } from "../api";
import type { Job, OutreachContact, OutreachJob, ScrapedJob } from "../types";
import { OUTREACH_STATUSES, RELATIONSHIP_TYPES } from "../types";
import { useToast } from "./Toast";
import { todayISO } from "../lib/time";

const STATUS_COLOR: Record<string, string> = {
  "Not Started": "bg-slate-100 text-slate-600",
  "Drafted":     "bg-indigo-100 text-indigo-700",
  "Sent":        "bg-amber-100 text-amber-700",
  "Replied":     "bg-emerald-100 text-emerald-700",
  "No Response": "bg-rose-100 text-rose-600",
};

function buildPrompt(job: OutreachJob, contact: OutreachContact): string {
  const desc = job.description.slice(0, 800).trim();
  return `I'm applying for ${job.title} at ${job.company}. Here's the job description:\n\n${desc}${job.description.length > 800 ? "..." : ""}\n\nI want to reach out to ${contact.name || "[contact name]"}, who is a ${contact.title || "[their title]"} at ${job.company}. They are ${contact.contact_type || "[connection type]"} (Penn State connection).\n\nPlease write a short, personalized LinkedIn connection request message (under 300 characters) that:\n- Mentions our PSU connection if they're an alumnus\n- References the specific role I'm applying for\n- Is warm but professional\n- Does not feel generic`;
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }
  return (
    <button onClick={copy} className="btn-secondary text-xs flex items-center gap-1.5">
      {copied ? <><Check size={13} /> Copied!</> : <><Copy size={13} /> Copy Prompt</>}
    </button>
  );
}

function ContactRow({
  contact,
  job,
  onUpdate,
  onDelete,
}: {
  contact: OutreachContact;
  job: OutreachJob;
  onUpdate: (id: number, data: Partial<OutreachContact>) => void;
  onDelete: (id: number) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const [form, setForm] = useState(contact);
  const [dirty, setDirty] = useState(false);
  const toast = useToast();

  function set(k: keyof OutreachContact, v: string) {
    setForm((f) => ({ ...f, [k]: v }));
    setDirty(true);
  }

  async function save() {
    await onUpdate(contact.id, {
      name: form.name, title: form.title, contact_type: form.contact_type,
      linkedin_url: form.linkedin_url, message: form.message, status: form.status, notes: form.notes,
    });
    setDirty(false);
    toast.push("Contact saved", "success");
  }

  return (
    <div className="border border-border rounded-lg overflow-hidden">
      <div
        className="flex items-center gap-3 px-4 py-3 cursor-pointer hover:bg-slate-50"
        onClick={() => setExpanded((v) => !v)}
      >
        {expanded ? <ChevronDown size={14} className="text-muted shrink-0" /> : <ChevronRight size={14} className="text-muted shrink-0" />}
        <div className="flex-1 min-w-0">
          <span className="font-medium text-sm">{contact.name || <span className="text-muted italic">Unnamed contact</span>}</span>
          {contact.title && <span className="text-xs text-muted ml-2">— {contact.title}</span>}
          {contact.contact_type && <span className="text-xs text-muted ml-2">· {contact.contact_type}</span>}
        </div>
        <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${STATUS_COLOR[contact.status] ?? STATUS_COLOR["Not Started"]}`}>
          {contact.status}
        </span>
        {contact.linkedin_url && (
          <a href={contact.linkedin_url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} className="text-muted hover:text-accent">
            <ExternalLink size={14} />
          </a>
        )}
        <button onClick={(e) => { e.stopPropagation(); onDelete(contact.id); }} className="text-muted hover:text-rose-500">
          <Trash2 size={14} />
        </button>
      </div>

      {expanded && (
        <div className="border-t border-border p-4 space-y-3 bg-slate-50/50">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="label">Name</label>
              <input className="input" value={form.name} onChange={(e) => set("name", e.target.value)} placeholder="Jane Smith" />
            </div>
            <div>
              <label className="label">Their Title</label>
              <input className="input" value={form.title} onChange={(e) => set("title", e.target.value)} placeholder="Senior Data Analyst" />
            </div>
            <div>
              <label className="label">Relationship</label>
              <select className="input" value={form.contact_type} onChange={(e) => set("contact_type", e.target.value)}>
                <option value="">—</option>
                {RELATIONSHIP_TYPES.map((r) => <option key={r}>{r}</option>)}
              </select>
            </div>
            <div>
              <label className="label">Status</label>
              <select className="input" value={form.status} onChange={(e) => set("status", e.target.value as OutreachContact["status"])}>
                {OUTREACH_STATUSES.map((s) => <option key={s}>{s}</option>)}
              </select>
            </div>
            <div className="col-span-2">
              <label className="label">LinkedIn URL</label>
              <input className="input" value={form.linkedin_url} onChange={(e) => set("linkedin_url", e.target.value)} placeholder="https://linkedin.com/in/..." />
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="label mb-0">Message</label>
              <CopyButton text={buildPrompt(job, form)} />
            </div>
            <textarea
              className="input"
              rows={4}
              value={form.message}
              onChange={(e) => set("message", e.target.value)}
              placeholder="Paste your drafted message here after generating it in claude.ai..."
            />
          </div>

          <div>
            <label className="label">Notes</label>
            <textarea className="input" rows={2} value={form.notes} onChange={(e) => set("notes", e.target.value)} placeholder="Mutual connections, conversation history..." />
          </div>

          {dirty && (
            <div className="flex justify-end">
              <button className="btn-primary" onClick={save}>Save</button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function AddContactForm({ jobId, onAdded }: { jobId: number; onAdded: (c: OutreachContact) => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [title, setTitle] = useState("");
  const [contact_type, setRelationship] = useState("");
  const toast = useToast();

  async function submit() {
    const contact = await api.createContact({
      job_id: jobId, name, title, contact_type,
      linkedin_url: "", message: "", status: "Not Started", notes: "",
    });
    onAdded(contact);
    setName(""); setTitle(""); setRelationship("");
    setOpen(false);
    toast.push("Contact added", "success");
  }

  if (!open) return (
    <button className="btn-secondary text-xs flex items-center gap-1.5 w-full justify-center" onClick={() => setOpen(true)}>
      <Plus size={13} /> Add Contact
    </button>
  );

  return (
    <div className="border border-border rounded-lg p-3 space-y-2 bg-white">
      <div className="grid grid-cols-3 gap-2">
        <input className="input text-sm" placeholder="Name" value={name} onChange={(e) => setName(e.target.value)} />
        <input className="input text-sm" placeholder="Their title" value={title} onChange={(e) => setTitle(e.target.value)} />
        <select className="input text-sm" value={contact_type} onChange={(e) => setRelationship(e.target.value)}>
          <option value="">Relationship</option>
          {RELATIONSHIP_TYPES.map((r) => <option key={r}>{r}</option>)}
        </select>
      </div>
      <div className="flex gap-2 justify-end">
        <button className="btn-secondary text-xs" onClick={() => setOpen(false)}><X size={13} /></button>
        <button className="btn-primary text-xs" onClick={submit}>Add</button>
      </div>
    </div>
  );
}

function JobCard({
  entry,
  onUpdate,
  onDeleteContact,
  onAddContact,
}: {
  entry: OutreachJob;
  onUpdate: (id: number, data: Partial<OutreachContact>) => void;
  onDeleteContact: (id: number) => void;
  onAddContact: (c: OutreachContact) => void;
}) {
  const [expanded, setExpanded] = useState(true);
  const total = entry.contacts.length;
  const sent = entry.contacts.filter((c) => c.status === "Sent" || c.status === "Replied").length;
  const replied = entry.contacts.filter((c) => c.status === "Replied").length;

  return (
    <div className="card overflow-hidden">
      <div
        className="flex items-center gap-3 px-5 py-4 cursor-pointer hover:bg-slate-50"
        onClick={() => setExpanded((v) => !v)}
      >
        {expanded ? <ChevronDown size={15} className="text-muted shrink-0" /> : <ChevronRight size={15} className="text-muted shrink-0" />}
        <div className="flex-1 min-w-0">
          <div className="flex items-baseline gap-2">
            <span className="font-semibold">{entry.company}</span>
            <span className="text-sm text-muted truncate">— {entry.title}</span>
          </div>
          <div className="text-xs text-muted mt-0.5">{entry.location}{entry.work_mode ? ` · ${entry.work_mode}` : ""}</div>
        </div>
        <div className="flex items-center gap-3 shrink-0 text-xs text-muted">
          <span>{total} contact{total !== 1 ? "s" : ""}</span>
          {sent > 0 && <span className="text-amber-600">{sent} sent</span>}
          {replied > 0 && <span className="text-emerald-600">{replied} replied</span>}
          {entry.url && (
            <a href={entry.url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} className="hover:text-accent">
              <ExternalLink size={13} />
            </a>
          )}
        </div>
      </div>

      {expanded && (
        <div className="border-t border-border px-5 py-4 space-y-2">
          {entry.contacts.map((c) => (
            <ContactRow key={c.id} contact={c} job={entry} onUpdate={onUpdate} onDelete={onDeleteContact} />
          ))}
          <AddContactForm jobId={entry.job_id} onAdded={onAddContact} />
        </div>
      )}
    </div>
  );
}

function AddJobPanel({
  jobs,
  onAdded,
  onClose,
}: {
  jobs: Job[];
  onAdded: (jobId: number) => void;
  onClose: () => void;
}) {
  const [mode, setMode] = useState<"url" | "existing">("url");
  const [url, setUrl] = useState("");
  const [scraping, setScraping] = useState(false);
  const [scraped, setScraped] = useState<ScrapedJob | null>(null);
  const [selectedJobId, setSelectedJobId] = useState<number | "">("");
  const toast = useToast();

  async function scrape() {
    if (!url.trim()) return;
    setScraping(true);
    try {
      const result = await api.scrape(url.trim());
      setScraped(result);
    } catch (e: any) {
      toast.push("Scrape failed: " + e.message, "error");
    } finally {
      setScraping(false);
    }
  }

  async function saveAndAdd() {
    try {
      const job = await api.createJob({
        title: scraped!.title,
        company: scraped!.company,
        location: scraped!.location,
        work_mode: scraped!.work_mode,
        salary: scraped!.salary,
        description: scraped!.description,
        summary: scraped!.summary,
        date_posted: scraped!.date_posted,
        url: url.trim(),
        status: "Applied",
        date_applied: todayISO(), // calendar day in the app timezone (toISOString would be the UTC day)
        priority: 3,
      });
      toast.push(`Added ${job.company} to tracker`, "success");
      onAdded(job.id);
      onClose();
    } catch (e: any) {
      toast.push("Failed: " + e.message, "error");
    }
  }

  function addExisting() {
    if (!selectedJobId) return;
    onAdded(Number(selectedJobId));
    onClose();
  }

  return (
    <div className="card p-5 space-y-4">
      <div className="flex items-center justify-between">
        <h3 className="font-semibold">Add Job to Outreach</h3>
        <button className="btn-ghost" onClick={onClose}><X size={16} /></button>
      </div>

      <div className="flex rounded-md border border-border overflow-hidden text-sm">
        <button className={`flex-1 px-3 py-2 ${mode === "url" ? "bg-accent text-white" : "bg-white hover:bg-slate-50"}`} onClick={() => setMode("url")}>
          Paste Job URL
        </button>
        <button className={`flex-1 px-3 py-2 ${mode === "existing" ? "bg-accent text-white" : "bg-white hover:bg-slate-50"}`} onClick={() => setMode("existing")}>
          From Tracker
        </button>
      </div>

      {mode === "url" && (
        <div className="space-y-3">
          <div className="flex gap-2">
            <input
              className="input flex-1"
              placeholder="https://..."
              value={url}
              onChange={(e) => { setUrl(e.target.value); setScraped(null); }}
              onKeyDown={(e) => e.key === "Enter" && scrape()}
            />
            <button className="btn-primary" onClick={scrape} disabled={scraping}>
              {scraping ? "Scraping..." : "Scrape"}
            </button>
          </div>

          {scraped && (
            <div className="border border-border rounded-lg p-3 space-y-1 bg-slate-50 text-sm">
              <div className="font-medium">{scraped.title}</div>
              <div className="text-muted">{scraped.company} · {scraped.location}</div>
              {scraped.salary && <div className="text-muted">{scraped.salary}</div>}
              <div className="flex justify-end pt-1">
                <button className="btn-primary text-sm" onClick={saveAndAdd}>
                  Add to Tracker + Start Outreach
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {mode === "existing" && (
        <div className="space-y-3">
          <select className="input" value={selectedJobId} onChange={(e) => setSelectedJobId(Number(e.target.value) || "")}>
            <option value="">Select a job...</option>
            {jobs.map((j) => (
              <option key={j.id} value={j.id}>{j.company} — {j.title}</option>
            ))}
          </select>
          <div className="flex justify-end">
            <button className="btn-primary" onClick={addExisting} disabled={!selectedJobId}>
              Start Outreach
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export function OutreachView({ jobs }: { jobs: Job[] }) {
  const [entries, setEntries] = useState<OutreachJob[]>([]);
  const [showAdd, setShowAdd] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();

  async function load() {
    try {
      setEntries(await api.listOutreach());
    } catch (e: any) {
      setError(e.message);
    }
  }

  useEffect(() => { load(); }, []);

  async function handleUpdate(id: number, data: Partial<OutreachContact>) {
    await api.updateContact(id, data);
    setEntries((prev) =>
      prev.map((e) => ({
        ...e,
        contacts: e.contacts.map((c) => (c.id === id ? { ...c, ...data } : c)),
      }))
    );
  }

  async function handleDelete(id: number) {
    await api.deleteContact(id);
    setEntries((prev) =>
      prev.map((e) => ({ ...e, contacts: e.contacts.filter((c) => c.id !== id) }))
        .filter((e) => e.contacts.length > 0)
    );
    toast.push("Contact removed", "success");
  }

  function handleAddContact(contact: OutreachContact) {
    setEntries((prev) =>
      prev.map((e) =>
        e.job_id === contact.job_id ? { ...e, contacts: [...e.contacts, contact] } : e
      )
    );
  }

  async function handleJobAdded(jobId: number) {
    const existing = entries.find((e) => e.job_id === jobId);
    if (existing) {
      toast.push("Already tracking outreach for this job", "error");
      return;
    }
    const contact = await api.createContact({
      job_id: jobId, name: "", title: "", contact_type: "",
      linkedin_url: "", message: "", status: "Not Started", notes: "",
    });
    await load();
    toast.push("Outreach tracking started", "success");
  }

  if (error) return <div className="card p-6 text-rose-500">Failed to load: {error}</div>;

  const trackedIds = new Set(entries.map((e) => e.job_id));
  const availableJobs = jobs.filter((j) => !trackedIds.has(j.id));

  return (
    <div className="space-y-4">
      {showAdd ? (
        <AddJobPanel jobs={availableJobs} onAdded={handleJobAdded} onClose={() => setShowAdd(false)} />
      ) : (
        <button className="btn-primary flex items-center gap-2" onClick={() => setShowAdd(true)}>
          <Plus size={16} /> Add Job for Outreach
        </button>
      )}

      {entries.length === 0 && !showAdd && (
        <div className="card p-10 text-center text-muted">
          <p className="font-medium mb-1">No outreach tracked yet</p>
          <p className="text-sm">Add a job above to start tracking connections and messages.</p>
        </div>
      )}

      {entries.map((entry) => (
        <JobCard
          key={entry.job_id}
          entry={entry}
          onUpdate={handleUpdate}
          onDeleteContact={handleDelete}
          onAddContact={handleAddContact}
        />
      ))}
    </div>
  );
}
