"use client";

import { AlertTriangle, MapPin } from "lucide-react";
import { Card, ErrorNote, Loading, PageHeader, Stat } from "@/components/ui";
import { duration, useApi } from "@/lib/api";

// Where each activity sits on the process map (SVG coordinates).
const LAYOUT = {
  "Order Created": [90, 160],
  "Goods Shipped": [340, 160],
  Invoiced: [590, 60],
  Delivered: [590, 260],
  "Payment Received": [850, 160],
  "Return Received": [850, 340],
  "Credit Memo Issued": [1030, 340],
};
const BOX_W = 150;
const BOX_H = 50;

export default function ProcessPage() {
  const { data, error } = useApi("/api/process");
  if (error) return <ErrorNote message={error} />;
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
        hint="line width = volume · label = median wait"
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
                      {i > 0 && <span className="text-slate-300">→</span>}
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
                <th className="pb-2 text-right font-medium">Order → ship</th>
                <th className="pb-2 text-right font-medium">Ship → bill</th>
                <th className="pb-2 text-right font-medium">Bill → cash</th>
              </tr>
            </thead>
            <tbody>
              {data.stage_days_by_region.map((r) => (
                <tr key={r.region} className="border-t border-line">
                  <td className="py-2 font-medium">{r.region}</td>
                  {["Order to ship", "Ship to invoice", "Invoice to cash"].map((k) => (
                    <td
                      key={k}
                      className={`py-2 text-right tabular-nums ${h && h.region === r.region && h.stage === k ? "font-semibold text-bad" : ""}`}
                    >
                      {r[k] ?? "–"}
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
  if (!v.completed) return <span className="text-muted">In progress</span>;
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
        <p className="mt-1 text-sm leading-relaxed text-slate-600">{children}</p>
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

function ProcessMap({ data }) {
  const minCases = Math.max(3, data.cases * 0.01);
  const edges = data.edges.filter((e) => e.source !== e.target && e.cases >= minCases);
  const maxCases = Math.max(...edges.map((e) => e.cases), 1);
  const isBottleneck = (e) =>
    data.bottleneck && e.source === data.bottleneck.source && e.target === data.bottleneck.target;

  return (
    <svg viewBox="0 0 1110 390" className="w-full" role="img" aria-label="Process map">
      <defs>
        {["#94a3b8", "#dc2626"].map((c) => (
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

      {edges.map((e) => {
        const a = LAYOUT[e.source];
        const b = LAYOUT[e.target];
        if (!a || !b) return null;
        const [x1, y1] = boxEdge(a, b);
        const [x2, y2] = boxEdge(b, a);
        // Bend each edge to one side so opposite directions do not overlap.
        const mx = (x1 + x2) / 2;
        const my = (y1 + y2) / 2;
        const len = Math.hypot(x2 - x1, y2 - y1) || 1;
        const cx = mx + ((y1 - y2) / len) * 30;
        const cy = my + ((x2 - x1) / len) * 30;
        const color = isBottleneck(e) ? "#dc2626" : "#94a3b8";
        return (
          <g key={`${e.source}-${e.target}`}>
            <path
              d={`M${x1},${y1} Q${cx},${cy} ${x2},${y2}`}
              fill="none"
              stroke={color}
              strokeOpacity={isBottleneck(e) ? 0.9 : 0.55}
              strokeWidth={1 + (e.cases / maxCases) * 7}
              markerEnd={`url(#arrow-${color.slice(1)})`}
            />
            <text
              x={cx}
              y={cy + 4}
              textAnchor="middle"
              className="fill-slate-600 text-[11px]"
              paintOrder="stroke"
              stroke="white"
              strokeWidth={4}
            >
              {e.cases} · {duration(e.median_hours)}
            </text>
          </g>
        );
      })}

      {data.nodes
        .filter((n) => n.cases > 0 && LAYOUT[n.id])
        .map((n) => {
          const [x, y] = LAYOUT[n.id];
          return (
            <g key={n.id}>
              <rect
                x={x - BOX_W / 2}
                y={y - BOX_H / 2}
                width={BOX_W}
                height={BOX_H}
                rx={10}
                className="fill-white stroke-slate-300"
              />
              <text
                x={x}
                y={y - 3}
                textAnchor="middle"
                className="fill-slate-900 text-[13px] font-medium"
              >
                {n.id}
              </text>
              <text x={x} y={y + 14} textAnchor="middle" className="fill-slate-500 text-[11px]">
                {n.cases} events
              </text>
            </g>
          );
        })}
    </svg>
  );
}
