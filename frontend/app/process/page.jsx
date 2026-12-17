"use client";

import { AlertTriangle, MapPin } from "lucide-react";
import { Card, Empty, ErrorNote, Loading, PageHeader, Stat } from "@/components/ui";
import { duration, useApi } from "@/lib/api";

const BOX_W = 150;
const BOX_H = 50;
const COL_GAP = 250; // distance between column centres
const ROW_GAP = 110; // distance between row centres
const PAD = 20;
// Activities whose average positions are closer than this share a column: they
// happen at about the same point in the flow (for example invoicing and delivery).
const SAME_STEP = 0.75;
const RARE_SHARE = 0.05; // paths taken by fewer orders than this are drawn as side flows

export default function ProcessPage() {
  const { data, error, reload } = useApi("/api/process");
  if (error) return <ErrorNote error={error} onRetry={reload} />;
  if (!data) return <Loading label="Mining the event log" />;

  const { bottleneck: b, regional_hotspot: h } = data;

  return (
    <>
      <PageHeader
        title="Process mining"
        subtitle="How orders actually flow, reconstructed from document timestamps in the ERP."
      />

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat
          label="Orders analysed"
          value={data.cases}
          note={`${data.completed_cases} fully paid`}
        />
        <Stat label="Process variants" value={data.variant_count} note="Distinct paths taken" />
        <Stat
          label="Conformance"
          value={`${data.conformance_rate}%`}
          note="Paid orders that followed the designed process"
          tone={data.conformance_rate < 90 ? "bad" : "good"}
        />
        <Stat
          label="Bottleneck"
          value={b ? duration(b.p90_hours) : "–"}
          note={b ? `${b.source} → ${b.target}, slowest 10%` : ""}
          tone="bad"
        />
      </div>

      <Card
        title="As-is process map"
        hint={`line width = volume · label = orders · median wait · dashed = under ${RARE_SHARE * 100}% of orders`}
        className="mt-4"
      >
        <ProcessMap data={data} />
      </Card>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        {b && (
          <Insight icon={AlertTriangle} title="Operational bottleneck">
            <b>
              {b.source} → {b.target}
            </b>{" "}
            takes a median of {duration(b.median_hours)}, but the slowest 10% of orders wait over{" "}
            {duration(b.p90_hours)}. That long tail, not the average, is what delays cash.
          </Insight>
        )}
        {h && (
          <Insight icon={MapPin} title="Regional hotspot">
            <b>{h.region}</b> needs {h.median_days} days for <i>{h.stage.toLowerCase()}</i> against{" "}
            {h.baseline_days} days across the business, <b>{h.ratio}x slower</b>. Worth checking
            warehouse capacity and carrier cut-off times there.
          </Insight>
        )}
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1fr)_380px]">
        <Card title="Top variants" hint="most common paths">
          <ul className="divide-y divide-line">
            {data.variants.map((v) => (
              <li key={v.rank} className="py-3 first:pt-0 last:pb-0">
                <div className="mb-1.5 flex items-center justify-between text-xs">
                  <span className="font-medium">
                    #{v.rank} · {v.cases} orders ({v.share}%)
                  </span>
                  <VariantTag v={v} />
                </div>
                <div className="flex flex-wrap items-center gap-1 text-xs">
                  {v.path.map((step, i) => (
                    <span key={i} className="flex items-center gap-1">
                      {i > 0 && <span className="text-sand">→</span>}
                      <span className="rounded bg-canvas px-1.5 py-0.5">{step}</span>
                    </span>
                  ))}
                </div>
              </li>
            ))}
          </ul>
        </Card>

        <Card title="Median days by region">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs text-muted">
                <th className="pb-2 font-medium">Region</th>
                {data.region_stages.map((k) => (
                  <th key={k} className="pb-2 text-right font-medium">
                    {k}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.stage_days_by_region.map((r) => (
                <tr key={r.region} className="border-t border-line">
                  <td className="py-2 font-medium">{r.region}</td>
                  {data.region_stages.map((k) => (
                    <td
                      key={k}
                      className={`py-2 text-right tabular-nums ${h && h.region === r.region && h.stage === k ? "font-semibold text-bad" : ""}`}
                    >
                      {r[k] === undefined ? "–" : `${r[k]}d`}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </div>
    </>
  );
}

function VariantTag({ v }) {
  if (!v.completed) return <span className="text-muted">Not yet paid</span>;
  return v.conformant ? (
    <span className="text-good">Follows design · {v.avg_cycle_days}d</span>
  ) : (
    <span className="text-bad">Deviates · {v.avg_cycle_days}d</span>
  );
}

function Insight({ icon: Icon, title, children }) {
  return (
    <div className="flex gap-3 rounded-xl border border-line bg-surface p-5">
      <Icon size={18} className="mt-0.5 shrink-0 text-bad" />
      <div>
        <div className="text-sm font-semibold">{title}</div>
        <p className="mt-1 text-sm leading-relaxed text-ink/75">{children}</p>
      </div>
    </div>
  );
}

// Point where the line from box `a` towards `b` leaves box `a`.
function boxEdge([ax, ay], [bx, by]) {
  const dx = bx - ax;
  const dy = by - ay;
  const t = Math.min(BOX_W / 2 / Math.abs(dx || 1e-9), BOX_H / 2 / Math.abs(dy || 1e-9));
  return [ax + dx * t, ay + dy * t];
}

const LABEL_CHAR_W = 6.8; // average width of an 11px label character, with a little air
const LABEL_H = 16;

const overlaps = (a, b) =>
  a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;

// Point at t (0..1) on a quadratic curve.
const along = (c, t) => [
  (1 - t) ** 2 * c.x1 + 2 * (1 - t) * t * c.cx + t ** 2 * c.x2,
  (1 - t) ** 2 * c.y1 + 2 * (1 - t) * t * c.cy + t ** 2 * c.y2,
];

/**
 * Curve and label position for every edge. Curves are drawn first; then each
 * label, busiest edge first, takes the first spot beside its own line that covers
 * no box, no other label and no other line. If every spot touches a line, it takes
 * the one touching the least.
 */
function placeEdges(edges, pos, maxCases) {
  const boxes = Object.values(pos).map(([x, y]) => ({
    left: x - BOX_W / 2,
    right: x + BOX_W / 2,
    top: y - BOX_H / 2,
    bottom: y + BOX_H / 2,
  }));
  const pairs = new Set(edges.map((e) => `${e.source}>${e.target}`));
  const curves = [...edges]
    .sort((p, q) => q.cases - p.cases)
    .filter((e) => pos[e.source] && pos[e.target])
    .map((e) => {
      const a = pos[e.source];
      const b = pos[e.target];
      const [x1, y1] = boxEdge(a, b);
      const [x2, y2] = boxEdge(b, a);
      // Neighbouring steps get a straight line. Curve only when needed: a two-way
      // pair bends apart so the lines don't sit on top of each other, and a long
      // edge arcs over the boxes it skips.
      const len = Math.hypot(x2 - x1, y2 - y1) || 1;
      const nx = (y1 - y2) / len;
      const ny = (x2 - x1) / len;
      const twoWay = pairs.has(`${e.target}>${e.source}`);
      const skips = len > COL_GAP;
      const bend = (twoWay ? 22 : 0) + (skips ? len * 0.12 : 0);
      const cx = (x1 + x2) / 2 + nx * bend;
      const cy = (y1 + y2) / 2 + ny * bend;
      const width = 1 + (e.cases / maxCases) * 7;
      return { e, x1, y1, cx, cy, x2, y2, nx, ny, width };
    });
  const samples = curves.map((c) =>
    Array.from({ length: 41 }, (_, i) => along(c, i / 40)).map(([x, y]) => ({
      x,
      y,
      pad: c.width / 2,
    })),
  );
  const taken = [];
  return curves.map((c, k) => {
    const w = `${c.e.cases} · ${duration(c.e.median_hours)}`.length * LABEL_CHAR_W;
    // Clear the line by half the label's extent across it: its half-width beside a
    // vertical line, its half-height beside a horizontal one.
    const base = c.width / 2 + 3 + Math.abs(c.nx) * (w / 2) + Math.abs(c.ny) * (LABEL_H / 2);
    let best = null;
    for (const lift of [base, -base, base + 14, -base - 14]) {
      for (const t of [0.5, 0.4, 0.6, 0.3, 0.7, 0.22, 0.78]) {
        const [mx, my] = along(c, t);
        const px = mx + c.nx * lift;
        const py = my + c.ny * lift;
        const rect = {
          left: px - w / 2,
          right: px + w / 2,
          top: py - LABEL_H / 2,
          bottom: py + LABEL_H / 2,
        };
        if ([...taken, ...boxes].some((r) => overlaps(r, rect))) continue;
        const crossings = samples
          .filter((_, j) => j !== k)
          .flat()
          .filter(
            (p) =>
              p.x > rect.left - p.pad &&
              p.x < rect.right + p.pad &&
              p.y > rect.top - p.pad &&
              p.y < rect.bottom + p.pad,
          ).length;
        if (!best || crossings < best.crossings) best = { px, py, rect, crossings };
        if (crossings === 0) break;
      }
      if (best?.crossings === 0) break;
    }
    if (!best) {
      const [mx, my] = along(c, 0.5);
      best = { px: mx + c.nx * base, py: my + c.ny * base };
    } else taken.push(best.rect);
    return { ...c, lx: best.px, ly: best.py };
  });
}

/**
 * Lay the map out from the data instead of fixed coordinates.
 * Column: where the activity usually sits in a trace (its average position);
 * activities at nearly the same position are stacked in one column.
 * Row: the row of its strongest predecessor, so the main flow reads as one line
 * and side flows such as returns drop below it.
 */
function layout(nodes, edges) {
  const placed = nodes
    .filter((n) => n.cases > 0 && n.position !== null)
    .sort((a, b) => a.position - b.position);
  const colOf = new Map();
  const columns = [];
  for (const n of placed) {
    const last = columns.at(-1);
    if (last && n.position - last[0].position < SAME_STEP) last.push(n);
    else columns.push([n]);
    colOf.set(n.id, columns.length - 1);
  }
  const strongestIn = (id) =>
    edges.filter((e) => e.target === id).sort((a, b) => b.cases - a.cases)[0]?.source;
  const rows = new Map();
  for (const col of columns) {
    const taken = new Set();
    [...col]
      .sort((a, b) => b.cases - a.cases)
      .forEach((n) => {
        const want = rows.get(strongestIn(n.id)) ?? 0;
        const row = [want, 0, 1, -1, 2, -2, 3].find((r) => !taken.has(r));
        taken.add(row);
        rows.set(n.id, row);
      });
  }
  const used = [...rows.values()];
  const top = Math.min(...used);
  const pos = {};
  for (const n of placed) {
    pos[n.id] = [
      PAD + BOX_W / 2 + colOf.get(n.id) * COL_GAP,
      PAD + 30 + BOX_H / 2 + (rows.get(n.id) - top) * ROW_GAP,
    ];
  }
  return {
    pos,
    width: PAD * 2 + BOX_W + (columns.length - 1) * COL_GAP,
    height: PAD * 2 + 60 + BOX_H + (Math.max(...used) - top) * ROW_GAP,
  };
}

function ProcessMap({ data }) {
  // Hide one-off paths: an edge needs at least 1% of orders (and 3) to be drawn.
  const minCases = Math.max(3, data.cases * 0.01);
  const edges = data.edges.filter((e) => e.source !== e.target && e.cases >= minCases);
  if (edges.length === 0) return <Empty>Not enough orders yet to draw a process map.</Empty>;
  const { pos, width, height } = layout(data.nodes, edges);
  const maxCases = Math.max(...edges.map((e) => e.cases), 1);
  const isBottleneck = (e) =>
    data.bottleneck && e.source === data.bottleneck.source && e.target === data.bottleneck.target;

  // Paths taken by under 5% of orders are side flows: drawn dashed and lighter.
  const isRare = (e) => e.cases < data.cases * RARE_SHARE;
  const geometry = placeEdges(edges, pos, maxCases);

  return (
    <div className="overflow-x-auto">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full min-w-[720px]"
        role="img"
        aria-label="Process map"
      >
        <defs>
          {["#8c8378", "#ff5c35"].map((c) => (
            <marker
              key={c}
              id={`arrow-${c.slice(1)}`}
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerUnits="userSpaceOnUse"
              markerWidth="10"
              markerHeight="10"
              orient="auto-start-reverse"
            >
              <path d="M0,0 L10,5 L0,10 z" fill={c} />
            </marker>
          ))}
        </defs>

        {geometry.map(({ e, x1, y1, cx, cy, x2, y2, width }) => {
          const color = isBottleneck(e) ? "#ff5c35" : "#8c8378";
          return (
            <path
              key={`${e.source}-${e.target}`}
              d={`M${x1},${y1} Q${cx},${cy} ${x2},${y2}`}
              fill="none"
              stroke={color}
              strokeOpacity={isBottleneck(e) ? 0.9 : isRare(e) ? 0.4 : 0.6}
              strokeWidth={width}
              strokeDasharray={isRare(e) ? "4 4" : undefined}
              markerEnd={`url(#arrow-${color.slice(1)})`}
            >
              <title>
                {e.source} → {e.target}: {e.cases} orders, median {duration(e.median_hours)},
                slowest 10% over {duration(e.p90_hours)}
              </title>
            </path>
          );
        })}

        {/* Labels after every line, so no line is ever drawn across a label. */}
        {geometry.map(({ e, lx, ly }) => (
          <text
            key={`${e.source}-${e.target}-label`}
            x={lx}
            y={ly + 4}
            textAnchor="middle"
            className={`text-[11px] ${isRare(e) ? "fill-[#9a9186]" : "fill-[#5c544b]"}`}
            paintOrder="stroke"
            stroke="#fbf8f2"
            strokeWidth={4}
          >
            {e.cases} · {duration(e.median_hours)}
          </text>
        ))}

        {data.nodes
          .filter((n) => pos[n.id])
          .map((n) => {
            const [x, y] = pos[n.id];
            return (
              <g key={n.id}>
                <rect
                  x={x - BOX_W / 2}
                  y={y - BOX_H / 2}
                  width={BOX_W}
                  height={BOX_H}
                  rx={10}
                  className="fill-[#fbf8f2] stroke-[#1f1b16]"
                />
                <text
                  x={x}
                  y={y - 3}
                  textAnchor="middle"
                  className="fill-[#1f1b16] text-[13px] font-medium"
                >
                  {n.id}
                </text>
                <text x={x} y={y + 14} textAnchor="middle" className="fill-[#7a7166] text-[11px]">
                  {n.cases} events
                </text>
              </g>
            );
          })}
      </svg>
    </div>
  );
}
