"use client";

// Everything the UI knows about the backend: fetch helpers and number/date formatters.
//
// Endpoints used by the pages (all JSON, served by backend/app/api.py):
//   GET  /api/overview            KPIs, case summary, monthly trend, credit exposure
//   GET  /api/cases               exception list with filters (status, severity, stage, rule, q)
//   GET  /api/cases/:id           one case with evidence, AI triage and audit trail
//   POST /api/cases/:id/triage    run the AI triage graph
//   POST /api/cases/:id/resolve   { decision: "approve" | "dismiss", actor, note }
//   GET  /api/process             process mining: variants, edges, bottleneck, hotspot
//   GET  /api/orders/:id          document flow for one sales order
//   GET  /api/docs/brd            generated requirements document (markdown + mermaid)

import { useCallback, useEffect, useState } from "react";

export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export async function api(path, init) {
  const res = await fetch(`${API}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
    cache: "no-store",
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `${res.status} ${res.statusText}`);
  }
  return res.json();
}

/** Fetch on mount and whenever `path` changes; `reload` refetches. */
export function useApi(path) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const load = useCallback(async () => {
    if (!path) return;
    setLoading(true);
    try {
      setData(await api(path));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [path]);
  useEffect(() => {
    load();
  }, [load]);
  return { data, error, loading, reload: load };
}

const usd = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});

const usdCompact = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  notation: "compact",
  maximumFractionDigits: 1,
});

export const money = (v) => usd.format(Number(v));

export const moneyShort = (v) => usdCompact.format(Number(v));

export const date = (iso) =>
  new Date(iso).toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });

export const duration = (hours) =>
  hours >= 24 ? `${(hours / 24).toFixed(1)}d` : `${Math.round(hours)}h`;

export const humanize = (s) => s.replaceAll("_", " ").toLowerCase();
