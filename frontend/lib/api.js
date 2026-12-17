"use client";

// Everything the UI knows about the backend: fetch helpers, hooks and formatters.
//
// Endpoints used by the pages (all JSON, served by backend/app/api.py):
//   GET  /api/meta                stages, severities, rules, AI engine, approval threshold
//   GET  /api/overview            KPIs, case summary, monthly trend, credit exposure
//   GET  /api/cases               exception list with filters (status, severity, stage, rule, q)
//   GET  /api/cases/:id           one case with evidence, AI triage and audit trail
//   POST /api/cases/:id/triage    run the AI triage graph
//   POST /api/cases/:id/resolve   { decision: "approve" | "dismiss", actor, note }
//   POST /api/detect              re-run every control against the ledger
//   GET  /api/process             process mining: variants, edges, bottleneck, hotspot
//   GET  /api/orders              recent orders, searchable
//   GET  /api/orders/:id          document flow for one sales order
//   GET  /api/docs/brd            generated requirements document (markdown + mermaid)

import { useCallback, useEffect, useRef, useState } from "react";

export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

/** An error the API answered with, as opposed to the API being unreachable. */
export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

// FastAPI validation errors arrive as a list; turn them into one readable line.
function detailText(detail) {
  if (Array.isArray(detail))
    return detail.map((d) => d.msg.replace(/^Value error, /, "")).join("; ");
  return detail;
}

export async function api(path, init) {
  let res;
  try {
    res = await fetch(`${API}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
      cache: "no-store",
    });
  } catch {
    throw new Error(`Cannot reach the API at ${API}. Is the backend running?`);
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new ApiError(res.status, detailText(body.detail) ?? `${res.status} ${res.statusText}`);
  }
  return res.json();
}

/**
 * Fetch on mount and whenever `path` changes; `reload` refetches.
 * Only the latest request may update state, so fast typing never shows stale results.
 */
export function useApi(path) {
  const [state, setState] = useState({ data: null, error: null, loading: Boolean(path) });
  const latest = useRef(0);
  const load = useCallback(async () => {
    if (!path) return;
    const ticket = ++latest.current;
    setState((s) => ({ ...s, loading: true }));
    try {
      const data = await api(path);
      if (ticket === latest.current) setState({ data, error: null, loading: false });
    } catch (e) {
      if (ticket === latest.current) setState((s) => ({ ...s, error: e, loading: false }));
    }
  }, [path]);
  useEffect(() => {
    load();
  }, [load]);
  return { ...state, reload: load };
}

/** `value`, but only after it has stopped changing for `ms` milliseconds. */
export function useDebounced(value, ms = 250) {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return settled;
}

/** A piece of state that survives reloads, kept in localStorage. */
export function useStored(key, initial) {
  const [value, setValue] = useState(initial);
  useEffect(() => {
    const saved = window.localStorage.getItem(key);
    if (saved !== null) setValue(saved);
  }, [key]);
  const set = useCallback(
    (v) => {
      setValue(v);
      window.localStorage.setItem(key, v);
    },
    [key],
  );
  return [value, set];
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

// Exact to the cent, for documents where every cent matters.
const usdExact = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
export const moneyExact = (v) => usdExact.format(Number(v));

export const moneyShort = (v) => usdCompact.format(Number(v));

// Dates from the API have no timezone; read them as local so "17 Dec" stays 17 Dec.
const local = (iso) => new Date(iso.length === 10 ? `${iso}T00:00` : iso);

export const date = (iso) =>
  local(iso).toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });

export const dateTime = (iso) =>
  local(iso).toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });

export const monthLabel = (yyyyMm) =>
  local(`${yyyyMm}-01`).toLocaleDateString("en-GB", { month: "short", year: "2-digit" });

export const duration = (hours) =>
  hours >= 24 ? `${(hours / 24).toFixed(1)}d` : `${Math.round(hours)}h`;

export const humanize = (s) => s.replaceAll("_", " ").toLowerCase();

// Field names as labels: "unit_price" -> "unit price", with acronyms kept upper case.
const ACRONYMS = /\b(sku|id|po|ar|dso)\b/g;
export const fieldLabel = (s) => humanize(s).replace(ACRONYMS, (m) => m.toUpperCase());

// Evidence values: amounts get thousands separators, everything else stays as sent.
export const evidenceValue = (v) => {
  if (v === null || v === undefined || v === "") return "–";
  // Money arrives as a string with two decimals; keep the cents.
  if (/^-?\d+\.\d{2}$/.test(String(v)))
    return Number(v).toLocaleString("en-US", { minimumFractionDigits: 2 });
  if (typeof v === "number") return v.toLocaleString("en-US");
  return String(v);
};
