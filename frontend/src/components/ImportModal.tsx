import { useMemo, useRef, useState } from "react";
import { Upload, X } from "lucide-react";
import { api } from "../api";
import type { Job } from "../types";
import { STATUSES } from "../types";
import { dupKey, knownStatus, parseCsv, toImportRows, type ParsedImport } from "../lib/csv";
import { useToast } from "./Toast";

/** Pick a CSV, preview it, map unknown statuses, then add the rows as jobs. */
export function ImportModal({ open, jobs, onClose, onDone }: {
  open: boolean;
  jobs: Job[];
  onClose: () => void;
  onDone: () => void;
}) {
  const [fileName, setFileName] = useState("");
  const [parsed, setParsed] = useState<ParsedImport | null>(null);
  const [error, setError] = useState("");
  const [skipDups, setSkipDups] = useState(true);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [progress, setProgress] = useState<{ done: number; total: number; failed: number } | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const toast = useToast();

  const existing = useMemo(() => new Set(jobs.map(dupKey)), [jobs]);
  const rows = parsed?.rows ?? [];
  const dups = rows.filter((r) => existing.has(dupKey(r.job)));
  const unknown = [...new Set(rows.map((r) => r.rawStatus).filter((s) => s && !knownStatus(s)))];
  const toAdd = skipDups ? rows.filter((r) => !existing.has(dupKey(r.job))) : rows;
  const busy = progress !== null && progress.done < progress.total;

  if (!open) return null;

  function reset() {
    setFileName(""); setParsed(null); setError(""); setMapping({}); setProgress(null);
    if (input.current) input.current.value = "";
  }

  function close() {
    if (busy) return;
    reset();
    onClose();
  }

  async function pick(file: File | undefined) {
    reset();
    if (!file) return;
    setFileName(file.name);
    try {
      const p = toImportRows(parseCsv(await file.text()));
      setParsed(p);
      setMapping(Object.fromEntries([...new Set(p.rows.map((r) => r.rawStatus))]
        .filter((s) => s && !knownStatus(s)).map((s) => [s, "Rejected"])));
    } catch (e: any) {
      setError(e.message);
    }
  }

  function finalJob(r: ParsedImport["rows"][number]): Partial<Job> {
    const job = { ...r.job };
    const known = knownStatus(r.rawStatus);
    if (known) job.status = known as Job["status"];
    else if (r.rawStatus) {
      job.status = mapping[r.rawStatus] as Job["status"];
      job.notes = [job.notes, `Status in import file: ${r.rawStatus}`].filter(Boolean).join("\n");
    } else job.status = job.date_applied ? "Applied" : "Saved";
    return job;
  }

  /** Statuses to pass through, in order, ending at the final one. Stages at or past the final one are dropped. */
  function stepsFor(r: ParsedImport["rows"][number], final: string): string[] {
    const rank = (s: string) => STATUSES.indexOf(s as Job["status"]);
    const ends = final === "Rejected" || final === "Ghosted";
    const before = r.passed.filter((s) => ends || rank(s) < rank(final)).sort((a, b) => rank(a) - rank(b));
    return [...new Set([...before, final])];
  }

  async function run() {
    const list = toAdd.map((r) => { const job = finalJob(r); return { job, steps: stepsFor(r, job.status as string) }; });
    let failed = 0;
    setProgress({ done: 0, total: list.length, failed: 0 });
    for (let i = 0; i < list.length; i++) {
      try {
        // Create at the first stage, then step to the final status, so the history (which the
        // Flow view reads) records stages like an interview that ended in Ghosted.
        const { job, steps } = list[i];
        const created = await api.createJob({ ...job, status: steps[0] as Job["status"] });
        for (const st of steps.slice(1)) await api.updateJob(created.id, { status: st as Job["status"] });
      } catch { failed++; }
      setProgress({ done: i + 1, total: list.length, failed });
    }
    onDone();
    toast.push(failed ? `Imported ${list.length - failed} jobs, ${failed} failed` : `Imported ${list.length} jobs`,
      failed ? "error" : "success");
  }

  const finished = progress !== null && progress.done === progress.total;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40" onClick={close}>
      <div className="card p-6 w-[30rem] max-h-[90vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
        <div className="flex justify-between items-center mb-4">
          <h2 className="text-lg font-semibold">Import CSV</h2>
          <button className="btn-ghost" onClick={close} disabled={busy}><X size={18} /></button>
        </div>

        <input ref={input} type="file" accept=".csv,text/csv" className="hidden"
          onChange={(e) => pick(e.target.files?.[0])} data-testid="import-file" />
        <button className="btn-secondary w-full justify-center" onClick={() => input.current?.click()} disabled={busy}>
          <Upload size={16} /> {fileName || "Choose a CSV file"}
        </button>
        <p className="text-xs text-muted mt-2">
          The first row names the columns. Title or company is required; status, date_applied, location,
          url, notes and the other Export CSV columns are used when present.
        </p>

        {error && <p className="text-sm text-rose-600 mt-3">{error}</p>}

        {parsed && !finished && (
          <div className="mt-4 space-y-3 text-sm">
            <p><b>{rows.length}</b> rows read{dups.length > 0 && <>, <b>{dups.length}</b> already tracked (same company and title)</>}.</p>
            {dups.length > 0 && (
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={skipDups} onChange={(e) => setSkipDups(e.target.checked)} />
                Skip the {dups.length} already tracked
              </label>
            )}
            {unknown.length > 0 && (
              <div className="space-y-2">
                <p className="text-muted">These statuses are not app statuses. Choose one for each; the original is kept in the notes.</p>
                {unknown.map((s) => (
                  <div key={s} className="flex items-center gap-2">
                    <span className="w-28 truncate" title={s}>"{s}"</span>
                    <span className="text-muted">becomes</span>
                    <select className="input w-auto" value={mapping[s]}
                      onChange={(e) => setMapping({ ...mapping, [s]: e.target.value })}>
                      {STATUSES.map((st) => <option key={st}>{st}</option>)}
                    </select>
                  </div>
                ))}
              </div>
            )}
            {parsed.ignored.length > 0 && (
              <p className="text-xs text-muted">Columns not used: {parsed.ignored.join(", ")}</p>
            )}
          </div>
        )}

        {progress && (
          <p className="text-sm mt-4" data-testid="import-progress">
            {finished ? "Done: " : "Importing… "}{progress.done - progress.failed} of {progress.total} added
            {progress.failed > 0 && `, ${progress.failed} failed`}
          </p>
        )}

        <div className="flex justify-end gap-2 mt-4">
          <button className="btn-secondary" onClick={close} disabled={busy}>{finished ? "Close" : "Cancel"}</button>
          {!finished && (
            <button className="btn-primary" onClick={run} disabled={!parsed || toAdd.length === 0 || busy}>
              Import {parsed ? toAdd.length : ""} jobs
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
