"use client";

import { Bot, Check, RefreshCw, ShieldAlert, ShieldCheck, Sparkles, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import {
  Button,
  Card,
  Empty,
  ErrorNote,
  Loading,
  PageHeader,
  SeverityBadge,
  StatusBadge,
} from "@/components/ui";

import {
  api,
  dateTime,
  evidenceValue,
  fieldLabel,
  humanize,
  money,
  useApi,
  useDebounced,
  useStored,
} from "@/lib/api";

const PAGE = 50;

// How the proposed action reads in each kind of audit entry.
const AUDIT_ACTION_LABEL = {
  triaged: "Proposed",
  approved: "Approved",
  dismissed: "Rejected proposal",
};

export default function CasesPage() {
  return (
    <Suspense fallback={<Loading />}>
      <CaseWorkbench />
    </Suspense>
  );
}

// Every filter lives in the URL, so a filtered view can be refreshed, shared or bookmarked.
function useUrlState() {
  const params = useSearchParams();
  const router = useRouter();
  const path = usePathname();
  const set = (changes) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      if (v === "" || v === null || v === undefined) next.delete(k);
      else next.set(k, String(v));
    }
    const qs = next.toString();
    router.replace(qs ? `${path}?${qs}` : path, { scroll: false });
  };
  return [params, set];
}

function CaseWorkbench() {
  const [params, setParams] = useUrlState();
  const { data: meta } = useApi("/api/meta");
  const status = params.get("status") ?? "open";
  const severity = params.get("severity") ?? "";
  const stage = params.get("stage") ?? "";
  const rule = params.get("rule") ?? "";
  const rawId = params.get("id");
  const selected = rawId && /^\d+$/.test(rawId) ? Number(rawId) : null;

  const [search, setSearch] = useState(params.get("q") ?? "");
  const q = useDebounced(search.trim());
  const [limit, setLimit] = useState(PAGE);
  useEffect(() => {
    if (q !== (params.get("q") ?? "")) setParams({ q });
    setLimit(PAGE);
  }, [q, status, severity, stage, rule]);

  const query = new URLSearchParams({ status, limit: String(limit) });
  if (severity) query.set("severity", severity);
  if (stage) query.set("stage", stage);
  if (rule) query.set("rule", rule);
  if (q) query.set("q", q);
  const { data, error, loading, reload } = useApi(`/api/cases?${query}`);

  const [detecting, setDetecting] = useState(false);
  const [detectResult, setDetectResult] = useState(null);
  const detect = async () => {
    setDetecting(true);
    try {
      setDetectResult(await api("/api/detect", { method: "POST" }));
      await reload();
    } catch (e) {
      setDetectResult({ error: e.message });
    } finally {
      setDetecting(false);
    }
  };

  const filtered = severity || stage || rule || q || status !== "open";
  const rows = data?.items ?? [];

  return (
    <>
      <PageHeader
        title="Exceptions"
        subtitle="Breaks in the Order-to-Cash flow, ranked by money at risk."
        actions={
          <div className="flex items-center gap-3">
            {detectResult && !detectResult.error && (
              <span className="text-xs text-muted">
                {detectResult.created} new · {detectResult.updated} changed ·{" "}
                {detectResult.auto_closed} auto-closed
              </span>
            )}
            {detectResult?.error && <span className="text-xs text-bad">{detectResult.error}</span>}
            <Button variant="secondary" onClick={detect} disabled={detecting}>
              <RefreshCw size={14} className={detecting ? "animate-spin" : ""} />
              {detecting ? "Checking…" : "Re-run controls"}
            </Button>
          </div>
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          maxLength={64}
          placeholder="Search order, invoice or customer"
          aria-label="Search exceptions"
          className="w-72 rounded-md border border-line bg-surface px-3 py-1.5 text-sm outline-none focus:border-ink"
        />
        <Select
          label="Status"
          value={status}
          onChange={(v) => setParams({ status: v === "open" ? "" : v })}
          options={["open", "closed", "all"].map((s) => [s, s])}
        />
        <Select
          label="Severity"
          value={severity}
          onChange={(v) => setParams({ severity: v })}
          options={(meta?.severities ?? []).map((s) => [s, s])}
          all="All severities"
        />
        <Select
          label="Stage"
          value={stage}
          onChange={(v) => setParams({ stage: v })}
          options={(meta?.stages ?? []).map((s) => [s, s])}
          all="All stages"
        />
        <Select
          label="Control"
          value={rule}
          onChange={(v) => setParams({ rule: v })}
          options={(meta?.rules ?? []).map((r) => [r.code, r.name])}
          all="All controls"
        />
        {filtered && (
          <button
            onClick={() => {
              setSearch("");
              setParams({ status: "", severity: "", stage: "", rule: "", q: "" });
            }}
            className="text-sm text-muted underline-offset-2 hover:text-ink hover:underline"
          >
            Clear filters
          </button>
        )}
        {data && (
          <span className="ml-auto text-sm tabular-nums text-muted">
            {data.total} {data.total === 1 ? "case" : "cases"}
          </span>
        )}
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_440px]">
        <Card className="!p-0 overflow-hidden">
          {error && <ErrorNote error={error} onRetry={reload} />}
          {!data && !error && <Loading />}
          {data && (
            <div className={`overflow-x-auto transition-opacity ${loading ? "opacity-60" : ""}`}>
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
                  {rows.map((c) => (
                    <tr
                      key={c.id}
                      tabIndex={0}
                      aria-selected={c.id === selected}
                      onClick={() => setParams({ id: c.id })}
                      onKeyDown={(e) => e.key === "Enter" && setParams({ id: c.id })}
                      className={`cursor-pointer border-t border-line outline-none transition hover:bg-canvas focus-visible:bg-canvas ${c.id === selected ? "bg-marker/40" : ""}`}
                    >
                      <td className="px-4 py-3">
                        <div className="font-medium text-ink">{c.title}</div>
                        <div className="mt-0.5 text-xs text-muted">
                          {c.customer} · <span className="whitespace-nowrap">{c.order_id}</span> ·{" "}
                          {c.rule_name}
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
                </tbody>
              </table>
              {rows.length === 0 && (
                <Empty>
                  {filtered ? "No exceptions match these filters." : "No open exceptions. Nice."}
                </Empty>
              )}
              {rows.length < data.total && (
                <div className="border-t border-line p-3 text-center">
                  <Button variant="secondary" onClick={() => setLimit((l) => l + PAGE)}>
                    Show more ({data.total - rows.length} left)
                  </Button>
                </div>
              )}
            </div>
          )}
        </Card>

        <div className="xl:sticky xl:top-6 xl:max-h-[calc(100vh-3rem)] xl:self-start xl:overflow-y-auto xl:rounded-md">
          {selected ? (
            <CaseDetail
              key={selected}
              id={selected}
              meta={meta}
              onClose={() => setParams({ id: "" })}
              onChange={reload}
            />
          ) : (
            <Card>
              <div className="py-10 text-center text-sm text-muted">
                <Bot className="mx-auto mb-3 text-sand" size={32} />
                Select an exception to see the evidence and run AI triage.
                {meta && (
                  <p className="mt-3 text-xs">
                    AI engine: <span className="font-mono text-ink">{meta.reasoner}</span> ·
                    approval needed from {money(meta.approval_threshold)}
                  </p>
                )}
              </div>
            </Card>
          )}
        </div>
      </div>
    </>
  );
}

function Select({ label, value, onChange, options, all }) {
  return (
    <select
      aria-label={label}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="max-w-56 rounded-md border border-line bg-surface px-2.5 py-1.5 text-sm outline-none focus:border-ink"
    >
      {all && <option value="">{all}</option>}
      {options.map(([v, text]) => (
        <option key={v} value={v}>
          {text.charAt(0).toUpperCase() + text.slice(1)}
        </option>
      ))}
    </select>
  );
}

function CaseDetail({ id, meta, onClose, onChange }) {
  const { data: c, error, reload } = useApi(`/api/cases/${id}`);
  const [busy, setBusy] = useState(null);
  const [actor, setActor] = useStored("cashloop.actor", "");
  const [note, setNote] = useState("");
  const [actionError, setActionError] = useState(null);
  const run = async (what, fn) => {
    setBusy(what);
    setActionError(null);
    try {
      await fn();
      await reload();
      onChange();
    } catch (e) {
      setActionError(e.message);
    } finally {
      setBusy(null);
    }
  };
  const triage = () => run("triage", () => api(`/api/cases/${id}/triage`, { method: "POST" }));
  const resolve = (decision) =>
    run(decision, () =>
      api(`/api/cases/${id}/resolve`, {
        method: "POST",
        body: JSON.stringify({ decision, actor: actor.trim(), note: note.trim() || null }),
      }),
    );

  if (error)
    return (
      <div className="space-y-2">
        <ErrorNote error={error} onRetry={reload} />
        <button onClick={onClose} className="text-sm text-muted hover:text-ink">
          Close
        </button>
      </div>
    );
  if (!c)
    return (
      <Card>
        <Loading />
      </Card>
    );
  const t = c.triage;
  const open = c.status === "open" || c.status === "triaged";
  const named = actor.trim().length >= 2;
  const reasoned = note.trim().length > 0;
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

      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2 rounded-md bg-canvas p-3 text-xs">
        <dt className="text-muted">Customer</dt>
        <dd className="font-medium">{c.customer}</dd>
        <dt className="text-muted">Order</dt>
        <dd>
          <Link
            href={`/orders?id=${c.order_id}`}
            className="font-medium underline-offset-2 hover:underline"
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
            <dt className="text-muted first-letter:uppercase">{fieldLabel(k)}</dt>
            <dd className="break-words font-mono tabular-nums">{evidenceValue(v)}</dd>
          </div>
        ))}
      </dl>

      {open && (
        <Button onClick={triage} disabled={busy !== null} variant={t ? "secondary" : "primary"}>
          <Sparkles size={14} />
          {busy === "triage" ? "Analysing…" : t ? "Re-run AI triage" : "Run AI triage"}
        </Button>
      )}

      {t && (
        <div className="space-y-4">
          <div className="rounded-md border border-ink/15 bg-canvas p-4">
            <div className="mb-2 flex items-center justify-between gap-2 text-xs">
              <span className="flex items-center gap-1.5 font-semibold text-ink">
                <Sparkles size={13} className="text-accent" /> AI triage
              </span>
              <span className="text-right text-muted">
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
            <Section label="How it was decided">
              <ol className="list-decimal pl-4">
                {t.steps.map((s) => (
                  <li key={s}>{s}</li>
                ))}
              </ol>
            </Section>
          </div>

          <div
            className={`flex gap-2.5 rounded-md p-3 text-sm ${t.decision.requires_approval ? "bg-marker text-ink" : "bg-mint text-good"}`}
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

          <details className="rounded-md border border-line p-3 text-sm">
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
            maxLength={64}
            placeholder="Your name (recorded in the audit trail)"
            aria-label="Your name"
            className="w-full rounded-md border border-line bg-surface px-3 py-1.5 text-sm outline-none focus:border-ink"
          />
          <textarea
            value={note}
            onChange={(e) => setNote(e.target.value)}
            maxLength={1000}
            placeholder="Decision note (required to dismiss)"
            aria-label="Decision note"
            rows={2}
            className="w-full rounded-md border border-line bg-surface px-3 py-1.5 text-sm outline-none focus:border-ink"
          />
          <div className="flex gap-2">
            <Button onClick={() => resolve("approve")} disabled={busy !== null || !t || !named}>
              <Check size={14} /> {busy === "approve" ? "Saving…" : "Approve action"}
            </Button>
            <Button
              variant="danger"
              onClick={() => resolve("dismiss")}
              disabled={busy !== null || !named || !reasoned}
            >
              {busy === "dismiss" ? "Saving…" : "Dismiss"}
            </Button>
          </div>
          <p className="text-xs text-muted">
            {!named
              ? "Enter your name to approve or dismiss."
              : !t
                ? "Run triage before approving. Dismissing needs a note."
                : !reasoned
                  ? "Add a note if you want to dismiss instead."
                  : "Decisions are logged with your name and time."}
          </p>
        </div>
      )}

      {!open && c.resolution_note && (
        <p className="rounded-md bg-canvas p-3 text-sm">
          <span className="font-medium capitalize">{humanize(c.status)}:</span>{" "}
          <span className="text-muted">{c.resolution_note}</span>
        </p>
      )}

      {actionError && <p className="text-sm text-bad">{actionError}</p>}

      {c.audit?.length > 0 && (
        <div>
          <h3 className="mb-2 font-mono text-[11px] uppercase tracking-[0.12em] text-muted">
            Audit trail
          </h3>
          <ol className="space-y-2 border-l border-line pl-4 text-xs">
            {c.audit.map((a, i) => (
              <li key={i} className="relative">
                <span className="absolute -left-[21px] top-1 h-2 w-2 rounded-full bg-sand" />
                <span className="font-medium first-letter:uppercase">
                  {humanize(a.action)}
                </span>{" "}
                <span className="text-muted">
                  by {a.actor} · {dateTime(a.at)}
                </span>
                {a.payload?.action && (
                  <div className="text-muted">
                    {AUDIT_ACTION_LABEL[a.action] ?? "Action"}: {humanize(a.payload.action)}
                  </div>
                )}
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
      <div className="font-mono text-[10.5px] uppercase tracking-[0.12em] text-muted">{label}</div>
      <div className="mt-0.5 text-sm leading-relaxed text-ink/80">{children}</div>
    </div>
  );
}
