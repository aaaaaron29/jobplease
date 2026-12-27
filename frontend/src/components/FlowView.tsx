import { useEffect, useMemo, useRef, useState } from "react";
import type { Job } from "../types";

/**
 * Where applications went: Applied → Heard back → Interview → Offer, with the jobs that
 * stopped at each stage split into Rejected, Ghosted and Waiting. Each job counts once,
 * by the furthest stage its status history reached and its current status.
 */

const STAGES = ["Applied", "Heard back", "Interview", "Offer"] as const;
const EXITS = ["Rejected", "Ghosted", "Waiting"] as const;
type Exit = typeof EXITS[number];

// Validated with the dataviz palette checks (all pairs, light surface): indigo, green, red.
// Ghosted and Waiting are context grays and always carry a text label.
const COLOR = {
  stage: "#6366f1",
  Offer: "#008a17",
  Rejected: "#ec4647",
  Ghosted: "#94a3b8",
  Waiting: "#cbd5e1",
} as const;

const EXIT_HINT: Record<Exit, string> = {
  Rejected: "rejected",
  Ghosted: "marked ghosted",
  Waiting: "no outcome yet",
};

/** 0 applied, 1 heard back (assessment, screen, interview or offer), 2 interview, 3 offer. */
function stageOf(job: Job): number {
  const seen = new Set([job.status, ...(job.history ?? []).map((h) => h.status)]);
  if (seen.has("Offer")) return 3;
  if (seen.has("Interview")) return 2;
  if (seen.has("Assessment") || seen.has("Phone Screen")) return 1;
  return 0;
}

function exitOf(job: Job): Exit {
  if (job.status === "Rejected") return "Rejected";
  if (job.status === "Ghosted") return "Ghosted";
  return "Waiting";
}

interface Node {
  id: string;
  label: string;
  col: number;
  jobs: Job[];
  color: string;
  kind: "stage" | "exit";
  y: number;
  h: number;
}

interface Link {
  from: Node;
  to: Node;
  y0: number; // top of the band at the source
  y1: number; // top of the band at the target
  h: number;
}

const MIN_W = 640, TOP = 34, PLOT_H = 380, GAP = 22, NODE_W = 14, LEFT = 24, RIGHT = 150;

export function FlowView({ jobs, onOpen }: { jobs: Job[]; onOpen: (j: Job) => void }) {
  const [hover, setHover] = useState<{ text: string; x: number; y: number; id: string } | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const applied = useMemo(() => jobs.filter((j) => j.status !== "Saved"), [jobs]);
  const savedCount = jobs.length - applied.length;
  const hasJobs = applied.length > 0;
  // Drawn at the container's real width so labels stay at their set size; scrolls below MIN_W.
  const wrap = useRef<HTMLDivElement>(null);
  const [W, setW] = useState(1100);
  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(MIN_W, Math.round(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, [hasJobs]);

  const { nodes, links } = useMemo(() => {
    const total = applied.length;
    if (!total) return { nodes: [] as Node[], links: [] as Link[] };
    const byStage = applied.map((j) => ({ j, s: stageOf(j), e: exitOf(j) }));
    const scale = (PLOT_H - GAP * 3) / total;
    const colX = (c: number) => LEFT + (c * (W - LEFT - RIGHT - NODE_W)) / 3;

    // Column c holds stage c on top, then the jobs that stopped at stage c-1.
    const nodes: Node[] = [];
    const stageNodes: Node[] = [];
    for (let c = 0; c < 4; c++) {
      let y = TOP;
      const add = (n: Omit<Node, "y" | "h">) => {
        if (!n.jobs.length) return undefined;
        const node = { ...n, y, h: Math.max(n.jobs.length * scale, 2) };
        y += node.h + GAP;
        nodes.push(node);
        return node;
      };
      const reached = byStage.filter((r) => r.s >= c).map((r) => r.j);
      const st = add({ id: `s${c}`, label: STAGES[c], col: c, jobs: reached, kind: "stage",
        color: c === 3 ? COLOR.Offer : COLOR.stage });
      if (st) stageNodes[c] = st;
      if (c > 0) for (const e of EXITS) {
        add({ id: `e${c - 1}${e}`, label: e, col: c, kind: "exit", color: COLOR[e],
          jobs: byStage.filter((r) => r.s === c - 1 && r.e === e).map((r) => r.j) });
      }
    }

    // Each stage node feeds the next column's nodes in the same top-to-bottom order, so bands never cross.
    const links: Link[] = [];
    for (let c = 0; c < 3; c++) {
      const src = stageNodes[c];
      if (!src) continue;
      let y0 = src.y;
      for (const to of nodes.filter((n) => n.col === c + 1)) {
        const h = to.jobs.length * scale;
        links.push({ from: src, to, y0, y1: to.y, h });
        y0 += h;
      }
    }
    nodes.forEach((n) => ((n as any).x = colX(n.col)));
    return { nodes, links };
  }, [applied, W]);

  if (!applied.length) {
    return <div className="card p-10 text-center text-muted text-sm">No applications to show yet. Saved jobs appear here once they are applied to.</div>;
  }

  const total = applied.length;
  const pct = (n: number, of = total) => (of ? Math.round((n / of) * 100) : 0);
  const x = (n: Node) => (n as any).x as number;
  const pickedNode = nodes.find((n) => n.id === picked);
  const nodeTitle = (n: Node) => n.kind === "stage"
    ? `${n.label}: ${n.jobs.length} (${pct(n.jobs.length)}% of applied)`
    : `${n.label} after ${STAGES[n.col - 1].toLowerCase()}: ${n.jobs.length}`;
  const H = Math.max(...nodes.map((n) => n.y + n.h)) + 16;

  function band(l: Link) {
    const x0 = x(l.from) + NODE_W, x1 = x(l.to), mx = (x0 + x1) / 2;
    return `M${x0},${l.y0} C${mx},${l.y0} ${mx},${l.y1} ${x1},${l.y1}`
      + ` L${x1},${l.y1 + l.h} C${mx},${l.y1 + l.h} ${mx},${l.y0 + l.h} ${x0},${l.y0 + l.h} Z`;
  }

  function showTip(e: React.MouseEvent, text: string, id = "") {
    const box = (e.currentTarget as SVGElement).ownerSVGElement!.parentElement!.getBoundingClientRect();
    setHover({ text, id, x: e.clientX - box.left, y: e.clientY - box.top });
  }

  const rows = STAGES.map((s, c) => {
    const reached = applied.filter((j) => stageOf(j) >= c).length;
    const stopped = (e: Exit) => applied.filter((j) => stageOf(j) === c && exitOf(j) === e).length;
    return { s, reached, rejected: c < 3 ? stopped("Rejected") : 0, ghosted: c < 3 ? stopped("Ghosted") : 0,
      waiting: c < 3 ? stopped("Waiting") : 0, last: c === 3 };
  });

  return (
    <div className="space-y-4">
      <div className="card p-4">
        <div className="flex flex-wrap items-baseline justify-between gap-2 mb-2">
          <h3 className="font-semibold">Where applications went</h3>
          <p className="text-xs text-muted">
            {total} applied{savedCount > 0 && `, ${savedCount} saved not shown`}. Each job counts once, at the furthest stage it reached. Click a block to list its jobs.
          </p>
        </div>
        <div ref={wrap} className="relative overflow-x-auto" onMouseLeave={() => setHover(null)}>
          <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="block" role="img"
            aria-label={`Application flow: ${rows.map((r) => `${r.s} ${r.reached}`).join(", ")}`}>
            {links.map((l) => (
              <path key={`${l.from.id}-${l.to.id}`} d={band(l)} fill={l.to.color}
                fillOpacity={hover?.id === `${l.from.id}-${l.to.id}` ? 0.55 : l.to.color === COLOR.Ghosted || l.to.color === COLOR.Waiting ? 0.5 : 0.3}
                stroke="#fff" strokeWidth={1}
                onMouseMove={(e) => showTip(e, `${l.from.label} → ${l.to.label}: ${l.to.jobs.length} (${pct(l.to.jobs.length, l.from.jobs.length)}% of ${l.from.label.toLowerCase()})`, `${l.from.id}-${l.to.id}`)}
                onClick={() => setPicked(l.to.id)} className="cursor-pointer" />
            ))}
            {nodes.map((n) => (
              <g key={n.id} className="cursor-pointer" onClick={() => setPicked(picked === n.id ? null : n.id)}
                onMouseMove={(e) => showTip(e, nodeTitle(n))}>
                <rect x={x(n) - 4} y={n.y - 4} width={NODE_W + 8} height={n.h + 8} fill="transparent" />
                <rect x={x(n)} y={n.y} width={NODE_W} height={n.h} rx={4} fill={n.color}
                  stroke={picked === n.id ? "#0f172a" : "none"} strokeWidth={2} />
                {n.kind === "stage" ? (
                  <text x={x(n)} y={n.y - 10} fontSize={14} fill="#0f172a">
                    <tspan fontWeight={600}>{n.label}</tspan>
                    <tspan fill="#64748b"> {n.jobs.length}{n.col > 0 && ` · ${pct(n.jobs.length)}%`}</tspan>
                  </text>
                ) : (
                  <text x={x(n) + NODE_W + 6} y={n.y + n.h / 2} dominantBaseline="middle" fontSize={13} fill="#0f172a">
                    {n.label}<tspan fill="#64748b"> {n.jobs.length}</tspan>
                  </text>
                )}
              </g>
            ))}
          </svg>
          {hover && (
            <div className="absolute pointer-events-none z-10 rounded-md bg-ink text-white text-xs px-2 py-1 shadow-card whitespace-nowrap"
              style={{ left: hover.x + 12, top: hover.y + 12 }}>{hover.text}</div>
          )}
        </div>
      </div>

      {pickedNode && (
        <div className="card p-4">
          <div className="flex justify-between items-center mb-2">
            <h3 className="font-semibold text-sm">{nodeTitle(pickedNode)}</h3>
            <button className="btn-ghost text-xs" onClick={() => setPicked(null)}>Close</button>
          </div>
          <ul className="divide-y divide-border text-sm max-h-72 overflow-y-auto">
            {pickedNode.jobs.map((j) => (
              <li key={j.id}>
                <button className="w-full text-left py-1.5 px-1 hover:bg-bg flex justify-between gap-3" onClick={() => onOpen(j)}>
                  <span className="truncate"><b className="font-medium">{j.company}</b> · {j.title}</span>
                  <span className="text-muted shrink-0">{j.status}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="card overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-muted border-b border-border">
            <tr>
              <th className="px-4 py-2 font-medium">Stage</th>
              <th className="px-4 py-2 font-medium text-right">Reached</th>
              <th className="px-4 py-2 font-medium text-right">% of applied</th>
              {EXITS.map((e) => <th key={e} className="px-4 py-2 font-medium text-right" title={`Stopped here, ${EXIT_HINT[e]}`}>Stopped: {e.toLowerCase()}</th>)}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.s} className="border-b border-border last:border-0">
                <td className="px-4 py-2">{r.s}</td>
                <td className="px-4 py-2 text-right tabular-nums">{r.reached}</td>
                <td className="px-4 py-2 text-right tabular-nums">{pct(r.reached)}%</td>
                {[r.rejected, r.ghosted, r.waiting].map((v, i) => (
                  <td key={i} className="px-4 py-2 text-right tabular-nums text-muted">{r.last ? "–" : v}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
