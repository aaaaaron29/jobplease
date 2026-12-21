import { DndContext, DragEndEvent, DragOverlay, PointerSensor, useDraggable, useDroppable, useSensor, useSensors } from "@dnd-kit/core";
import { useState } from "react";
import { AlertCircle } from "lucide-react";
import type { Job, Status } from "../types";
import { STATUSES, statusClass } from "../types";
import { Stars } from "./Stars";
import { TrackingIcons } from "./TrackingBadges";
import { H1BChip } from "./H1B";
import { age } from "../lib/time";
import { isStale, STATUS_COLORS } from "../lib/utils";

function Card({ job, followUpDays, onOpen }: { job: Job; followUpDays: number; onOpen: (j: Job) => void }) {
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id: job.id });
  const stale = isStale(job, followUpDays);
  return (
    <div
      ref={setNodeRef}
      {...attributes}
      {...listeners}
      onClick={() => onOpen(job)}
      className={`card p-3 cursor-grab active:cursor-grabbing ${isDragging ? "opacity-30" : ""}`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="font-medium text-sm line-clamp-2">{job.title || "(untitled)"}</div>
        {stale && <AlertCircle size={14} className="text-amber-500 shrink-0 mt-0.5" />}
      </div>
      <div className="text-xs text-muted mt-1 flex items-center gap-1.5">{job.company} <TrackingIcons job={job} /></div>
      {job.h1b && <div className="mt-1.5"><H1BChip job={job} /></div>}
      <div className="flex items-center justify-between mt-2">
        <Stars value={job.priority} size={12} />
        <span className="text-[10px] text-muted">
          {age(job.status_changed_at) === "just now" ? "just now" : `${age(job.status_changed_at)} ago`}
        </span>
      </div>
    </div>
  );
}

function Column({ status, jobs, followUpDays, onOpen }: {
  status: Status;
  jobs: Job[];
  followUpDays: number;
  onOpen: (j: Job) => void;
}) {
  const { setNodeRef, isOver } = useDroppable({ id: status });
  return (
    <div className="flex flex-col w-72 shrink-0 min-h-0">
      <div className="flex items-center gap-2 mb-2 px-1">
        <span className={`w-2 h-2 rounded-full ${STATUS_COLORS[status]}`} />
        <span className="font-medium text-sm">{status}</span>
        <span className="text-xs text-muted">({jobs.length})</span>
      </div>
      <div
        ref={setNodeRef}
        className={`flex flex-col gap-2 p-2 rounded-lg min-h-[200px] flex-1 overflow-y-auto transition-colors ${
          isOver ? "bg-accent/5 ring-2 ring-accent/30" : "bg-slate-100/50"
        }`}
      >
        {jobs.map((j) => (
          <Card key={j.id} job={j} followUpDays={followUpDays} onOpen={onOpen} />
        ))}
      </div>
    </div>
  );
}

export function KanbanView({
  jobs,
  onStatusChange,
  followUpDays,
  onOpen,
}: {
  jobs: Job[];
  onStatusChange: (id: number, status: Status) => void;
  followUpDays: number;
  onOpen: (j: Job) => void;
}) {
  const [activeId, setActiveId] = useState<number | null>(null);
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 4 } }));

  const grouped = STATUSES.reduce((acc, s) => {
    acc[s] = jobs.filter((j) => j.status === s);
    return acc;
  }, {} as Record<Status, Job[]>);

  const activeJob = activeId ? jobs.find((j) => j.id === activeId) : null;

  return (
    <DndContext
      sensors={sensors}
      onDragStart={(e) => setActiveId(e.active.id as number)}
      onDragEnd={(e: DragEndEvent) => {
        setActiveId(null);
        if (e.over && e.active) {
          const newStatus = e.over.id as Status;
          const job = jobs.find((j) => j.id === e.active.id);
          if (job && job.status !== newStatus) onStatusChange(job.id, newStatus);
        }
      }}
    >
      {/* Capped at the viewport so the horizontal scrollbar stays on screen; long columns scroll on their own. */}
      <div className="flex gap-4 overflow-x-auto pb-2 h-[calc(100vh-7rem)] min-h-[400px]">
        {STATUSES.map((s) => (
          <Column key={s} status={s} jobs={grouped[s]} followUpDays={followUpDays} onOpen={onOpen} />
        ))}
      </div>
      <DragOverlay>
        {activeJob && (
          <div className="card p-3 w-72 shadow-card rotate-2">
            <div className="font-medium text-sm">{activeJob.title}</div>
            <div className="text-xs text-muted mt-1">{activeJob.company}</div>
          </div>
        )}
      </DragOverlay>
    </DndContext>
  );
}
