import { Link2, Mail, FileQuestion } from "lucide-react";
import type { Job } from "../types";

/** Small icons for where a job came from, plus a hint when an email-only job lacks details. */
export function SourceIcons({ job, size = 12 }: { job: Pick<Job, "source" | "url">; size?: number }) {
  const tags = (job.source || "").split(" ");
  const fromUrl = tags.includes("url");
  const fromEmail = tags.includes("email");
  return (
    <span className="inline-flex items-center gap-1 text-muted shrink-0">
      {fromUrl && <span title="Added from a posting URL" aria-label="from URL"><Link2 size={size} /></span>}
      {fromEmail && <span title="Updated from application emails" aria-label="from email"><Mail size={size} /></span>}
      {fromEmail && !job.url && (
        <span title="Missing details: open the job and paste the posting URL to fill them in"
          aria-label="missing details" className="text-amber-500">
          <FileQuestion size={size} />
        </span>
      )}
    </span>
  );
}
