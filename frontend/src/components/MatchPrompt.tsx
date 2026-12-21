import { useState } from "react";
import { Plus, X, ClipboardCheck, ExternalLink } from "lucide-react";
import type { JobMatch, ScrapedJob } from "../types";
import { statusClass } from "../types";
import { SourceIcons } from "./SourceIcons";

/** After a scrape: "this looks like a job you already have", with fill-in / open / create-new choices. */
export function MatchPrompt({ scraped, onFill, onOpen, onCreateNew, onClose }: {
  scraped: ScrapedJob;
  onFill: (match: JobMatch) => Promise<void>;
  onOpen: (match: JobMatch) => void;
  onCreateNew: () => void;
  onClose: () => void;
}) {
  const [busy, setBusy] = useState<number | null>(null);
  const posting = [scraped.company, scraped.title].filter(Boolean).join(" — ") || scraped.url;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4" onClick={onClose}>
      <div className="absolute inset-0 bg-black/30" />
      <div className="relative card w-full max-w-lg p-5 space-y-4" role="dialog" aria-label="Existing job found"
        onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className="font-semibold">This looks like a job you already track</h2>
            <p className="text-sm text-muted mt-0.5 line-clamp-2">Scraped: {posting}</p>
          </div>
          <button className="btn-ghost" onClick={onClose} aria-label="Close"><X size={16} /></button>
        </div>

        <div className="space-y-2">
          {scraped.matches.map((m) => (
            <div key={m.id} className="rounded-md border border-border p-3 flex flex-wrap items-center gap-2">
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2 text-sm">
                  <span className="font-medium truncate">{m.company} — {m.title || "(no title)"}</span>
                  <SourceIcons job={{ source: m.source, url: m.already_tracked ? scraped.url : "" }} />
                </div>
                <div className="text-xs text-muted mt-0.5 flex items-center gap-2">
                  <span className={`badge ${statusClass(m.status)}`}>{m.status}</span> {m.reason}
                </div>
              </div>
              {m.already_tracked ? (
                <button className="btn-secondary" onClick={() => onOpen(m)}>
                  <ExternalLink size={14} /> Open
                </button>
              ) : (
                <button className="btn-primary" disabled={busy !== null}
                  onClick={async () => { setBusy(m.id); try { await onFill(m); } finally { setBusy(null); } }}>
                  <ClipboardCheck size={14} /> {busy === m.id ? "Filling…" : "Fill in details"}
                </button>
              )}
            </div>
          ))}
        </div>

        <p className="text-xs text-muted">Filling in adds only missing fields (location, salary, description, link). Nothing already on the job is overwritten.</p>

        <div className="flex justify-end">
          <button className="btn-ghost" onClick={onCreateNew}><Plus size={14} /> Create as a new job</button>
        </div>
      </div>
    </div>
  );
}
