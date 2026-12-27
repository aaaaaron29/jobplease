import { useEffect, useMemo, useState } from "react";
import { Briefcase, Download, Upload, Search, Settings as SettingsIcon, LayoutGrid, Table as TableIcon, Workflow, AlertCircle, Trash2, BarChart2, MessageSquare, LogOut, Inbox, CalendarClock } from "lucide-react";
import { api, auth, deadlines, email, ApiError, AUTH_REQUIRED_EVENT, DEMO } from "./api";
import { LoginScreen } from "./components/LoginScreen";
import { InboxView } from "./components/InboxView";
import type { Deadline, EmailStatus, Job, JobMatch, ScrapedJob, Stats, Status } from "./types";
import { UpcomingBanner, UpcomingDrawer, dueSoon, noDate } from "./components/Upcoming";
import { MatchPrompt } from "./components/MatchPrompt";
import { getAppTimeZone, setAppTimeZone, zoneLabel } from "./lib/time";
import { STATUSES } from "./types";
import { ToastProvider, useToast } from "./components/Toast";
import { ScrapeBar } from "./components/ScrapeBar";
import { StatsBar } from "./components/StatsBar";
import { TableView } from "./components/TableView";
import { KanbanView } from "./components/KanbanView";
import { FlowView } from "./components/FlowView";
import { JobPanel, panelFromScrape } from "./components/JobPanel";
import { SettingsModal } from "./components/SettingsModal";
import { ImportModal } from "./components/ImportModal";
import { GoalsView } from "./components/GoalsView";
import { OutreachView } from "./components/OutreachView";
import { isStale } from "./lib/utils";

function Inner({ onLogout }: { onLogout: () => void }) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [stats, setStats] = useState<Stats | null>(null);
  const [page, setPage] = useState<"tracker" | "inbox" | "goals" | "outreach">("tracker");
  const [emailStatus, setEmailStatus] = useState<EmailStatus | null>(null);
  const [matchPrompt, setMatchPrompt] = useState<ScrapedJob | null>(null);
  const [tzLabel, setTzLabel] = useState(zoneLabel());
  const [view, setView] = useState<"table" | "kanban" | "flow">("table");
  const [openJob, setOpenJob] = useState<Job | Partial<Job> | null>(null);
  const [search, setSearch] = useState("");
  const [filterStatus, setFilterStatus] = useState<string>("All");
  const [filterCompany, setFilterCompany] = useState("");
  const [filterPriority, setFilterPriority] = useState<number>(0);
  const [filterStaleOnly, setFilterStaleOnly] = useState(false);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [followUpDays, setFollowUpDays] = useState(14);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [bulkStatus, setBulkStatus] = useState<Status>("Applied");
  const [confirmBulkDelete, setConfirmBulkDelete] = useState(false);
  const [upcoming, setUpcoming] = useState<Deadline[]>([]);
  const upcomingCount = dueSoon(upcoming, 7 * 24).length + noDate(upcoming).length;
  const [datedPending, setDatedPending] = useState(0);
  const [upcomingOpen, setUpcomingOpen] = useState(false);
  const toast = useToast();

  async function refreshUpcoming() {
    try {
      const [items, pending] = await Promise.all([deadlines.list(), deadlines.pendingEmails()]);
      setUpcoming(items);
      setDatedPending(pending.count);
    } catch {
      /* optional; keep the last value */
    }
  }

  async function openJobById(id: number) {
    try {
      setUpcomingOpen(false);
      setOpenJob(await api.getJob(id));
    } catch (e: any) {
      toast.push(e.message, "error");
    }
  }

  async function refresh() {
    try {
      const [j, s] = await Promise.all([api.listJobs(), api.stats()]);
      setJobs(j);
      setStats(s);
      setFollowUpDays(s.follow_up_days);
      refreshUpcoming();
    } catch (e: any) {
      toast.push("Failed to load: " + e.message, "error");
    }
  }

  async function refreshEmailStatus() {
    try {
      setEmailStatus(await email.status());
      refreshUpcoming();
    } catch {
      /* badge is optional; keep the last value */
    }
  }

  useEffect(() => {
    // Show every date in the server's timezone (default Eastern), not the device's.
    api.getSettings().then((s) => { if (s.timezone) { setAppTimeZone(s.timezone); setTzLabel(zoneLabel()); } }).catch(() => {});
    refresh();
    refreshEmailStatus();
    const timer = setInterval(refreshEmailStatus, 60_000);
    return () => clearInterval(timer);
  }, []);

  const filtered = useMemo(() => {
    return jobs.filter((j) => {
      if (filterStatus !== "All" && j.status !== filterStatus) return false;
      if (filterCompany && !j.company.toLowerCase().includes(filterCompany.toLowerCase())) return false;
      if (filterPriority > 0 && j.priority !== filterPriority) return false;
      if (search) {
        const q = search.toLowerCase();
        if (!(j.title + j.company + j.notes).toLowerCase().includes(q)) return false;
      }
      return true;
    });
  }, [jobs, filterStatus, filterCompany, filterPriority, search]);

  async function handleScraped(s: ScrapedJob) {
    if (s.matches?.length) setMatchPrompt(s);
    else setOpenJob(panelFromScrape(s));
  }

  async function fillFromScrape(match: JobMatch) {
    if (!matchPrompt) return;
    try {
      const job = await api.fillJob(match.id, matchPrompt);
      toast.push(`Filled in ${job.company} — ${job.title || "job"}`, "success");
      setMatchPrompt(null);
      setOpenJob(job);
      refresh();
    } catch (e: any) {
      toast.push("Fill failed: " + e.message, "error");
    }
  }

  async function openMatch(match: JobMatch) {
    setMatchPrompt(null);
    try {
      setOpenJob(await api.getJob(match.id));
    } catch (e: any) {
      toast.push(e.message, "error");
    }
  }

  function handleSaved(j: Job) {
    setOpenJob(null);
    refresh();
  }

  function handleDeleted(_id: number) {
    setOpenJob(null);
    refresh();
  }

  async function handleStatusChange(id: number, status: Status) {
    try {
      await api.updateJob(id, { status });
      toast.push(`Status → ${status}`, "success");
      refresh();
    } catch (e: any) {
      toast.push("Update failed: " + e.message, "error");
    }
  }

  async function applyBulkStatus() {
    if (!selected.size) return;
    await api.bulkStatus([...selected], bulkStatus);
    toast.push(`Updated ${selected.size} jobs`, "success");
    setSelected(new Set());
    refresh();
  }

  async function applyBulkDelete() {
    if (!selected.size) return;
    if (!confirmBulkDelete) {
      setConfirmBulkDelete(true);
      setTimeout(() => setConfirmBulkDelete(false), 3000);
      return;
    }
    await api.bulkDelete([...selected]);
    toast.push(`Deleted ${selected.size} jobs`, "success");
    setSelected(new Set());
    setConfirmBulkDelete(false);
    refresh();
  }

  const staleCount = jobs.filter((j) => isStale(j, followUpDays)).length;

  return (
    <div className="min-h-full">
      {DEMO && (
        <div className="bg-amber-50 border-b border-amber-200 text-amber-900 text-sm">
          <div className="max-w-[1400px] mx-auto px-6 py-2 flex flex-wrap items-center gap-x-2">
            <span><b>Demo</b> with fictional companies and emails. Nothing is sent anywhere, and changes reset when the page reloads.</span>
            <a className="ml-auto underline" href="https://github.com/aaaaaron29/jobplease">Source and setup on GitHub</a>
          </div>
        </div>
      )}
      <header className="bg-card border-b border-border">
        <div className="max-w-[1400px] mx-auto px-6 py-4 flex items-center justify-between">
          <div className="flex items-center gap-3" title={`Dates and times are shown in ${getAppTimeZone()} (${tzLabel})`}>
            <div className="w-9 h-9 rounded-lg bg-accent text-white flex items-center justify-center">
              <Briefcase size={18} />
            </div>
            <h1 className="text-lg font-semibold">jobplease</h1>
          </div>
          <nav className="flex rounded-md border border-border overflow-hidden">
            <button
              className={`px-4 py-2 text-sm flex items-center gap-1.5 ${page === "tracker" ? "bg-accent text-white" : "bg-white hover:bg-slate-50"}`}
              onClick={() => setPage("tracker")}
            >
              <Briefcase size={14} /> Tracker
            </button>
            <button
              className={`px-4 py-2 text-sm flex items-center gap-1.5 ${page === "inbox" ? "bg-accent text-white" : "bg-white hover:bg-slate-50"}`}
              onClick={() => { setPage("inbox"); refreshEmailStatus(); }}
            >
              <Inbox size={14} /> Inbox
              {!!emailStatus?.pending && (
                <span className={`badge ml-0.5 ${page === "inbox" ? "bg-white text-accent" : "bg-accent text-white"}`}
                  aria-label={`${emailStatus.pending} emails to review`}>
                  {emailStatus.pending}
                </span>
              )}
            </button>
            <button
              className={`px-4 py-2 text-sm flex items-center gap-1.5 ${page === "goals" ? "bg-accent text-white" : "bg-white hover:bg-slate-50"}`}
              onClick={() => setPage("goals")}
            >
              <BarChart2 size={14} /> Goals
            </button>
            <button
              className={`px-4 py-2 text-sm flex items-center gap-1.5 ${page === "outreach" ? "bg-accent text-white" : "bg-white hover:bg-slate-50"}`}
              onClick={() => setPage("outreach")}
            >
              <MessageSquare size={14} /> Outreach
            </button>
          </nav>
          <div className="flex gap-2">
            <button className="btn-secondary relative" onClick={() => { setUpcomingOpen(true); refreshUpcoming(); }}
              title="Upcoming deadlines and interviews">
              <CalendarClock size={16} /> Upcoming
              {upcomingCount > 0 && (
                <span className={`badge ml-0.5 ${dueSoon(upcoming, 0).length ? "bg-rose-500 text-white" : "bg-accent text-white"}`}
                  aria-label={`${upcomingCount} due within a week or with no date`} data-testid="upcoming-count">
                  {upcomingCount}
                </span>
              )}
            </button>
            <button className="btn-secondary" onClick={() => setImportOpen(true)} title="Add jobs from a CSV file"><Upload size={16} /> Import CSV</button>
            {DEMO
              ? <button className="btn-secondary" onClick={api.exportDemoCsv}><Download size={16} /> Export CSV</button>
              : <a href={api.exportCsvUrl()} className="btn-secondary"><Download size={16} /> Export CSV</a>}
            <button className="btn-secondary" onClick={() => setSettingsOpen(true)} title="Settings"><SettingsIcon size={16} /></button>
            {!DEMO && <button className="btn-secondary" onClick={onLogout} title="Log out"><LogOut size={16} /></button>}
          </div>
        </div>
      </header>

      <main className="max-w-[1400px] mx-auto px-6 py-6 space-y-4">
        {page === "inbox" && (
          <InboxView jobs={jobs} status={emailStatus} onChanged={() => { refresh(); refreshEmailStatus(); }} />
        )}

        {page === "goals" && <GoalsView />}

        {page === "outreach" && <OutreachView jobs={jobs} />}

        {page === "tracker" && <>
          <ScrapeBar onScraped={handleScraped} onManual={() => setOpenJob({})} />

          <StatsBar stats={stats} />

          <UpcomingBanner items={upcoming} onOpen={() => setUpcomingOpen(true)} />

          {staleCount > 0 && (
            <button
              onClick={() => setFilterStaleOnly((v) => !v)}
              className={`card p-3 w-full text-left flex items-center gap-2 hover:bg-amber-50 transition-colors ${
                filterStaleOnly ? "border-amber-400 bg-amber-50" : ""
              }`}
            >
              <AlertCircle size={18} className="text-amber-500" />
              <span className="font-medium">{staleCount} application{staleCount !== 1 ? "s" : ""} need follow-up</span>
              <span className="text-xs text-muted">(no update in {followUpDays}+ days)</span>
              <span className="ml-auto text-xs text-accent">{filterStaleOnly ? "Showing stale only — clear" : "Show only"}</span>
            </button>
          )}

          <div className="card p-3 flex flex-wrap gap-2 items-center">
            <div className="flex items-center gap-2 flex-1 min-w-[200px]">
              <Search size={16} className="text-muted" />
              <input className="input" placeholder="Search title, company, notes..." value={search} onChange={(e) => setSearch(e.target.value)} />
            </div>
            <select className="input w-auto" value={filterStatus} onChange={(e) => setFilterStatus(e.target.value)}>
              <option>All</option>
              {STATUSES.map((s) => <option key={s}>{s}</option>)}
            </select>
            <input className="input w-auto" placeholder="Company filter" value={filterCompany} onChange={(e) => setFilterCompany(e.target.value)} />
            <select className="input w-auto" value={filterPriority} onChange={(e) => setFilterPriority(Number(e.target.value))}>
              <option value={0}>Any priority</option>
              {[1,2,3,4,5].map((n) => <option key={n} value={n}>{n} stars</option>)}
            </select>
            <div className="flex rounded-md border border-border overflow-hidden">
              <button
                className={`px-3 py-2 text-sm flex items-center gap-1 ${view === "table" ? "bg-accent text-white" : "bg-white"}`}
                onClick={() => setView("table")}
              >
                <TableIcon size={14} /> Table
              </button>
              <button
                className={`px-3 py-2 text-sm flex items-center gap-1 ${view === "kanban" ? "bg-accent text-white" : "bg-white"}`}
                onClick={() => setView("kanban")}
              >
                <LayoutGrid size={14} /> Kanban
              </button>
              <button
                className={`px-3 py-2 text-sm flex items-center gap-1 ${view === "flow" ? "bg-accent text-white" : "bg-white"}`}
                onClick={() => setView("flow")}
                title="Where applications went: applied, heard back, interview, offer"
              >
                <Workflow size={14} /> Flow
              </button>
            </div>
          </div>

          {selected.size > 0 && view === "table" && (
            <div className="card p-3 flex items-center gap-2 bg-accent/5 border-accent/30">
              <span className="text-sm font-medium">{selected.size} selected</span>
              <select className="input w-auto" value={bulkStatus} onChange={(e) => setBulkStatus(e.target.value as Status)}>
                {STATUSES.map((s) => <option key={s}>{s}</option>)}
              </select>
              <button className="btn-primary" onClick={applyBulkStatus}>Update status</button>
              <button className={confirmBulkDelete ? "btn-danger" : "btn-secondary"} onClick={applyBulkDelete}>
                <Trash2 size={14} /> {confirmBulkDelete ? "Confirm delete" : "Delete"}
              </button>
              <button className="btn-ghost ml-auto" onClick={() => setSelected(new Set())}>Clear</button>
            </div>
          )}

          {view === "table" ? (
            <TableView
              jobs={filtered}
              selected={selected}
              setSelected={setSelected}
              onOpen={(j) => setOpenJob(j)}
              onStatusChange={handleStatusChange}
              followUpDays={followUpDays}
              filterStaleOnly={filterStaleOnly}
            />
          ) : view === "flow" ? (
            <FlowView jobs={filtered} onOpen={(j) => setOpenJob(j)} />
          ) : (
            <KanbanView
              jobs={filterStaleOnly ? filtered.filter((j) => isStale(j, followUpDays)) : filtered}
              onStatusChange={handleStatusChange}
              followUpDays={followUpDays}
              onOpen={(j) => setOpenJob(j)}
            />
          )}
        </>}
      </main>

      <UpcomingDrawer
        open={upcomingOpen}
        onClose={() => setUpcomingOpen(false)}
        items={upcoming}
        jobs={jobs}
        pendingEmails={datedPending}
        onChanged={() => { refreshUpcoming(); refresh(); }}
        onOpenJob={openJobById}
        onGoInbox={() => { setUpcomingOpen(false); setPage("inbox"); refreshEmailStatus(); }}
      />
      <JobPanel
        job={openJob}
        onClose={() => setOpenJob(null)}
        onSaved={handleSaved}
        onDeleted={handleDeleted}
        onChanged={refresh}
        onOpenJob={(j) => { setOpenJob(j); refresh(); }}
      />
      {matchPrompt && (
        <MatchPrompt
          scraped={matchPrompt}
          onFill={fillFromScrape}
          onOpen={openMatch}
          onCreateNew={() => {
            // Already chosen in the prompt: don't ask again on Create.
            setOpenJob({ ...panelFromScrape(matchPrompt), skipDuplicateCheck: true } as Partial<Job>);
            setMatchPrompt(null);
          }}
          onClose={() => setMatchPrompt(null)}
        />
      )}
      <ImportModal open={importOpen} jobs={jobs} onClose={() => setImportOpen(false)} onDone={refresh} />
      <SettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        followUpDays={followUpDays}
        onChange={setFollowUpDays}
      />
    </div>
  );
}

type AuthState = "checking" | "signed-in" | "signed-out" | "unreachable";

function AuthGate() {
  const [state, setState] = useState<AuthState>("checking");

  async function check() {
    setState("checking");
    try {
      await auth.me();
      setState("signed-in");
    } catch (e) {
      setState(e instanceof ApiError && e.status === 401 ? "signed-out" : "unreachable");
    }
  }

  async function logout() {
    try {
      await auth.logout();
    } finally {
      setState("signed-out");
    }
  }

  useEffect(() => {
    check();
    const onAuthRequired = () => setState("signed-out");
    window.addEventListener(AUTH_REQUIRED_EVENT, onAuthRequired);
    return () => window.removeEventListener(AUTH_REQUIRED_EVENT, onAuthRequired);
  }, []);

  if (state === "checking") return null;
  if (state === "unreachable") {
    return (
      <div className="min-h-full flex flex-col items-center justify-center gap-3 px-4 text-center">
        <p className="text-sm text-muted">Can't reach the server.</p>
        <button className="btn-secondary" onClick={check}>Retry</button>
      </div>
    );
  }
  if (state === "signed-out") return <LoginScreen onLoggedIn={() => setState("signed-in")} />;
  return <Inner onLogout={logout} />;
}

export default function App() {
  return (
    <ToastProvider>
      <AuthGate />
    </ToastProvider>
  );
}
