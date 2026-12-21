import { Check, FileQuestion, Inbox, Mail, User, AlertTriangle } from "lucide-react";
import type { Job } from "../types";
import { fmtDateTime, whenShort } from "../lib/time";

type EmailType = "confirmation" | "rejection" | "assessment" | "interview" | "offer" | "other";

export const UPDATE_LABEL: Record<EmailType, string> = {
  confirmation: "Confirmed",
  rejection: "Rejected",
  assessment: "Assessment",
  interview: "Interview",
  offer: "Offer",
  other: "Email",
};

export const UPDATE_CLASS: Record<EmailType, string> = {
  confirmation: "bg-emerald-50 text-emerald-700",
  rejection: "bg-rose-100 text-rose-700",
  assessment: "bg-teal-100 text-teal-700",
  interview: "bg-violet-100 text-violet-700",
  offer: "bg-emerald-100 text-emerald-700",
  other: "bg-slate-100 text-slate-700",
};

export { whenShort as shortDate } from "../lib/time";

type TrackingJob = Pick<Job, "source" | "url" | "status" | "confirmed_by_email" | "email_updates" | "pending_emails">;

/** How a job was tracked: who added it, whether an email confirmed it, and the latest email update. */
export function tracking(job: TrackingJob) {
  const tags = (job.source || "").split(" ");
  const addedByYou = tags.includes("url") || tags.includes("manual");
  const confirmed = !!job.confirmed_by_email;
  const updates = (job.email_updates || []).filter((u) => u.event_type !== "confirmation" && u.event_type !== "other");
  const latest = updates[updates.length - 1];
  let origin: { label: string; title: string; cls: string; icon: "you" | "email" | "both" };
  if (addedByYou && confirmed) {
    origin = { label: "You + email", title: "Added by you, and a confirmation email arrived", cls: "bg-emerald-50 text-emerald-700", icon: "both" };
  } else if (addedByYou) {
    origin = { label: "Added by you", title: "Added manually or from a pasted URL; no confirmation email yet", cls: "bg-slate-100 text-slate-700", icon: "you" };
  } else if (confirmed) {
    origin = { label: "Email confirmed", title: "Created from an application-confirmation email", cls: "bg-blue-50 text-blue-700", icon: "email" };
  } else {
    origin = { label: "From email", title: "Created from an application email", cls: "bg-blue-50 text-blue-700", icon: "email" };
  }
  return {
    origin,
    // Marked Applied by hand but the application email never came: worth checking the application went through.
    unconfirmed: addedByYou && !confirmed && job.status === "Applied",
    latest: latest as (typeof updates)[number] | undefined,
    pending: job.pending_emails || 0,
    missingDetails: !addedByYou && !job.url,
  };
}

function OriginIcon({ kind, size }: { kind: "you" | "email" | "both"; size: number }) {
  if (kind === "you") return <User size={size} />;
  if (kind === "email") return <Mail size={size} />;
  return <Check size={size} />;
}

/** Full badges for the table and job panel. */
export function TrackingBadges({ job }: { job: TrackingJob }) {
  const t = tracking(job);
  return (
    <div className="flex flex-wrap items-center gap-1">
      <span className={`badge gap-1 ${t.origin.cls}`} title={t.origin.title} data-testid="origin">
        <OriginIcon kind={t.origin.icon} size={11} /> {t.origin.label}
      </span>
      {t.unconfirmed && (
        <span className="badge gap-1 bg-amber-50 text-amber-700" title="Marked Applied, but no confirmation email has arrived">
          <AlertTriangle size={11} /> No confirmation yet
        </span>
      )}
      {t.latest && (
        <span className={`badge gap-1 ${UPDATE_CLASS[t.latest.event_type as EmailType]}`}
          title={`${t.latest.subject} — ${fmtDateTime(t.latest.received_at)}`} data-testid="latest-update">
          <Mail size={11} /> {UPDATE_LABEL[t.latest.event_type as EmailType]} · {whenShort(t.latest.received_at)}
        </span>
      )}
      {t.pending > 0 && (
        <span className="badge gap-1 bg-accent/10 text-accent" title="Open the Inbox tab to review">
          <Inbox size={11} /> {t.pending} to review
        </span>
      )}
      {t.missingDetails && (
        <span className="text-amber-500" title="Missing details: open the job and paste the posting URL" aria-label="missing details">
          <FileQuestion size={13} />
        </span>
      )}
    </div>
  );
}

/** Compact icon-only version for Kanban cards. */
export function TrackingIcons({ job }: { job: TrackingJob }) {
  const t = tracking(job);
  return (
    <span className="inline-flex items-center gap-1 shrink-0">
      <span className={`rounded-full p-0.5 ${t.origin.cls}`} title={`${t.origin.label}: ${t.origin.title}`}>
        <OriginIcon kind={t.origin.icon} size={10} />
      </span>
      {t.unconfirmed && <span className="text-amber-500" title="No confirmation email yet"><AlertTriangle size={11} /></span>}
      {t.latest && (
        <span className={`badge px-1.5 py-0 text-[10px] ${UPDATE_CLASS[t.latest.event_type as EmailType]}`} title={t.latest.subject}>
          {UPDATE_LABEL[t.latest.event_type as EmailType]}
        </span>
      )}
      {t.pending > 0 && <span className="text-accent" title={`${t.pending} email(s) to review`}><Inbox size={11} /></span>}
      {t.missingDetails && <span className="text-amber-500" title="Missing details"><FileQuestion size={11} /></span>}
    </span>
  );
}
