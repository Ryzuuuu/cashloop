"use client";

import { Bot, Check, ShieldAlert, ShieldCheck, Sparkles, X } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import {
  Button,
  Card,
  ErrorNote,
  Loading,
  PageHeader,
  SeverityBadge,
  StatusBadge,
} from "@/components/ui";

import { api, date, humanize, money, useApi } from "@/lib/api";

const STAGES = ["Order", "Fulfilment", "Billing", "Collections", "Returns"];

const SEVERITIES = ["critical", "high", "medium", "low"];

export default function CasesPage() {
  return (
    <Suspense fallback={<Loading />}>
      <CaseWorkbench />
    </Suspense>
  );
}

function CaseWorkbench() {
  const params = useSearchParams();
  const router = useRouter();
  const [status, setStatus] = useState("open");
  const [severity, setSeverity] = useState("");
  const [stage, setStage] = useState("");
  const [q, setQ] = useState("");
  const rule = params.get("rule") ?? "";
  const selected = params.get("id");
  const query = new URLSearchParams({ status, limit: "200" });
  if (severity) query.set("severity", severity);
  if (stage) query.set("stage", stage);
  if (rule) query.set("rule", rule);
  if (q) query.set("q", q);
  const { data, error, reload } = useApi(`/api/cases?${query}`);
  const select = (id) => {
    const next = new URLSearchParams(params);
    if (id === null) next.delete("id");
    else next.set("id", String(id));
    router.replace(`/cases?${next}`, { scroll: false });
  };
  return (
    <>
      <PageHeader
        title="Exceptions"
        subtitle="Breaks in the Order-to-Cash flow, ranked by money at risk."
        actions={
          rule && (
            <Link href="/cases" className="text-sm text-accent hover:underline">
              Clear filter: {humanize(rule)} ×
            </Link>
          )
        }
      />

      <div className="mb-4 flex flex-wrap gap-2">
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search order, invoice or customer"
          className="w-72 rounded-lg border border-line bg-surface px-3 py-1.5 text-sm outline-none focus:border-accent"
        />
        <Select value={status} onChange={setStatus} options={["open", "closed", "all"]} />
        <Select value={severity} onChange={setSeverity} options={SEVERITIES} all="All severities" />
        <Select value={stage} onChange={setStage} options={STAGES} all="All stages" />
        {data && <span className="self-center text-sm text-muted">{data.total} cases</span>}
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_440px]">
        <Card className="!p-0 overflow-hidden">
          {error && <ErrorNote message={error} />}
          {!data && !error && <Loading />}
          {data && (
            <table className="w-full text-sm">
              <thead className="bg-canvas text-left text-xs text-muted">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Exception</th>
                  <th className="px-3 py-2.5 font-medium">Stage</th>
                  <th className="px-3 py-2.5 font-medium">Severity</th>
                  <th className="px-3 py-2.5 text-right font-medium">At risk</th>
                  <th className="px-4 py-2.5 font-medium">Status</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((c) => (
                  <tr
                    key={c.id}
                    onClick={() => select(c.id)}
                    className={`cursor-pointer border-t border-line transition hover:bg-canvas ${String(c.id) === selected ? "bg-indigo-50/60" : ""}`}
                  >
                    <td className="px-4 py-3">
                      <div className="font-medium text-ink">{c.title}</div>
                      <div className="mt-0.5 text-xs text-muted">
                        {c.customer} · {c.order_id} · {c.rule_name}
                      </div>
                    </td>
                    <td className="px-3 py-3 text-muted">{c.stage}</td>
                    <td className="px-3 py-3">
                      <SeverityBadge severity={c.severity} />
                    </td>
                    <td className="px-3 py-3 text-right tabular-nums">
                      {money(c.financial_impact)}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={c.status} />
                    </td>
                  </tr>
                ))}
                {data.items.length === 0 && (
                  <tr>
                    <td colSpan={5} className="px-4 py-12 text-center text-muted">
                      No exceptions match these filters.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          )}
        </Card>

        <div className="xl:sticky xl:top-8 xl:self-start">
          {selected ? (
            <CaseDetail
              key={selected}
              id={Number(selected)}
              onClose={() => select(null)}
              onChange={reload}
            />
          ) : (
            <Card>
              <div className="py-10 text-center text-sm text-muted">
                <Bot className="mx-auto mb-3 text-slate-300" size={32} />
                Select an exception to see the evidence and run AI triage.
              </div>
            </Card>
          )}
        </div>
      </div>
    </>
  );
}

function Select({ value, onChange, options, all }) {
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="rounded-lg border border-line bg-surface px-2.5 py-1.5 text-sm capitalize outline-none focus:border-accent"
    >
      {all && <option value="">{all}</option>}
      {options.map((o) => (
        <option key={o} value={o}>
          {o}
        </option>
      ))}
    </select>
  );
}

function CaseDetail({ id, onClose, onChange }) {
  const { data: c, error, reload } = useApi(`/api/cases/${id}`);
  const [busy, setBusy] = useState(false);
  const [actor, setActor] = useState("");
  const [note, setNote] = useState("");
  const [actionError, setActionError] = useState(null);
  const run = async (fn) => {
    setBusy(true);
    setActionError(null);
    try {
      await fn();
      await reload();
      onChange();
    } catch (e) {
      setActionError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  const triage = () => run(() => api(`/api/cases/${id}/triage`, { method: "POST" }));
  const resolve = (decision) =>
    run(() =>
      api(`/api/cases/${id}/resolve`, {
        method: "POST",
        body: JSON.stringify({ decision, actor, note: note || null }),
      }),
    );
  if (error) return <ErrorNote message={error} />;
  if (!c)
    return (
      <Card>
        <Loading />
      </Card>
    );
  const t = c.triage;
  const open = c.status === "open" || c.status === "triaged";
  return (
    <Card className="space-y-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="mb-2 flex gap-1.5">
            <SeverityBadge severity={c.severity} />
            <StatusBadge status={c.status} />
          </div>
          <h2 className="font-semibold leading-snug">{c.title}</h2>
          <p className="mt-1 text-sm text-muted">{c.detail}</p>
        </div>
        <button onClick={onClose} className="text-muted hover:text-ink" aria-label="Close">
          <X size={18} />
        </button>
      </div>

      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 rounded-lg bg-canvas p-3 text-xs">
        <dt className="text-muted">Customer</dt>
        <dd className="font-medium">{c.customer}</dd>
        <dt className="text-muted">Order</dt>
        <dd>
          <Link
            href={`/orders?id=${c.order_id}`}
            className="font-medium text-accent hover:underline"
          >
            {c.order_id} →
          </Link>
        </dd>
        <dt className="text-muted">Control</dt>
        <dd className="font-medium">{c.rule_name}</dd>
        <dt className="text-muted">Money at risk</dt>
        <dd className="font-medium tabular-nums">{money(c.financial_impact)}</dd>
        {Object.entries(c.evidence).map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-muted">{humanize(k)}</dt>
            <dd className="font-mono">{String(v ?? "–")}</dd>
          </div>
        ))}
      </dl>

      {!t && open && (
        <Button onClick={triage} disabled={busy}>
          <Sparkles size={14} /> {busy ? "Analysing…" : "Run AI triage"}
        </Button>
      )}

      {t && (
        <div className="space-y-4">
          <div className="rounded-lg border border-indigo-100 bg-indigo-50/50 p-4">
            <div className="mb-2 flex items-center justify-between text-xs">
              <span className="flex items-center gap-1.5 font-semibold text-accent">
                <Sparkles size={13} /> AI triage
              </span>
              <span className="text-muted">
                {t.provider} · {Math.round(t.analysis.confidence * 100)}% confidence
              </span>
            </div>
            <Section label="Root cause">{t.analysis.root_cause}</Section>
            <Section label={`Recommended action · ${t.analysis.owner_team}`}>
              <span className="font-medium">{t.decision.action_label}.</span>{" "}
              {t.analysis.action_detail}
            </Section>
            <Section label="Prevent it next time">{t.analysis.prevention}</Section>
            {t.signals.length > 0 && (
              <Section label="Signals considered">
                <ul className="list-disc pl-4">
                  {t.signals.map((s) => (
                    <li key={s}>{s}</li>
                  ))}
                </ul>
              </Section>
            )}
          </div>

          <div
            className={`flex gap-2.5 rounded-lg p-3 text-sm ${t.decision.requires_approval ? "bg-amber-50 text-amber-900" : "bg-emerald-50 text-emerald-900"}`}
          >
            {t.decision.requires_approval ? (
              <ShieldAlert size={18} className="shrink-0" />
            ) : (
              <ShieldCheck size={18} className="shrink-0" />
            )}
            <div>
              <div className="font-medium">
                {t.decision.requires_approval
                  ? "Human approval required"
                  : "Within policy: safe to auto-execute"}
              </div>
              {t.decision.approval_reasons.map((r) => (
                <div key={r} className="text-xs opacity-80">
                  {r}
                </div>
              ))}
            </div>
          </div>

          <details className="rounded-lg border border-line p-3 text-sm">
            <summary className="cursor-pointer font-medium">Draft note to customer</summary>
            <p className="mt-2 text-muted">{t.analysis.customer_note}</p>
          </details>
        </div>
      )}

      {open && (
        <div className="space-y-2 border-t border-line pt-4">
          <input
            value={actor}
            onChange={(e) => setActor(e.target.value)}
            placeholder="Your name (recorded in the audit trail)"
            className="w-full rounded-lg border border-line px-3 py-1.5 text-sm outline-none focus:border-accent"
          />
          <textarea
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Decision note (optional)"
            rows={2}
            className="w-full rounded-lg border border-line px-3 py-1.5 text-sm outline-none focus:border-accent"
          />
          <div className="flex gap-2">
            <Button onClick={() => resolve("approve")} disabled={busy || !t || actor.length < 2}>
              <Check size={14} /> Approve action
            </Button>
            <Button
              variant="danger"
              onClick={() => resolve("dismiss")}
              disabled={busy || actor.length < 2}
            >
              Dismiss
            </Button>
          </div>
          {!t && <p className="text-xs text-muted">Run triage before approving an action.</p>}
        </div>
      )}

      {actionError && <p className="text-sm text-bad">{actionError}</p>}

      {c.audit && c.audit.length > 0 && (
        <div>
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">
            Audit trail
          </h3>
          <ol className="space-y-2 border-l border-line pl-4 text-xs">
            {c.audit.map((a, i) => (
              <li key={i} className="relative">
                <span className="absolute -left-[21px] top-1 h-2 w-2 rounded-full bg-slate-300" />
                <span className="font-medium capitalize">{a.action.replace("_", " ")}</span>{" "}
                <span className="text-muted">
                  by {a.actor} · {date(a.at)}
                </span>
                {typeof a.payload?.note === "string" && (
                  <div className="text-muted">“{a.payload.note}”</div>
                )}
              </li>
            ))}
          </ol>
        </div>
      )}
    </Card>
  );
}

function Section({ label, children }) {
  return (
    <div className="mt-3 first:mt-0">
      <div className="text-[11px] font-semibold uppercase tracking-wide text-muted">{label}</div>
      <div className="mt-0.5 text-sm leading-relaxed text-slate-700">{children}</div>
    </div>
  );
}
