"use client";

import { Banknote, FileText, PackageCheck, RotateCcw, ShoppingCart, Truck } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import {
  Card,
  Empty,
  ErrorNote,
  Loading,
  PageHeader,
  SeverityBadge,
  StatusBadge,
} from "@/components/ui";
import { date, dateTime, moneyExact, useApi, useDebounced } from "@/lib/api";

const LIST_SIZE = 40;

const ICONS = {
  "Sales order": ShoppingCart,
  Delivery: Truck,
  Invoice: FileText,
  Payment: Banknote,
  Return: RotateCcw,
  "Credit memo": PackageCheck,
};

export default function OrdersPage() {
  return (
    <Suspense fallback={<Loading />}>
      <DocumentFlow />
    </Suspense>
  );
}

function DocumentFlow() {
  const params = useSearchParams();
  const router = useRouter();
  const [search, setSearch] = useState("");
  const q = useDebounced(search.trim());
  const id = params.get("id");
  const query = new URLSearchParams({ limit: String(LIST_SIZE) });
  if (q) query.set("q", q);
  const { data: orders, error, reload } = useApi(`/api/orders?${query}`);

  return (
    <>
      <PageHeader
        title="Document flow"
        subtitle="Every ERP document behind one sales order, in the order it happened."
      />
      <div className="grid gap-4 lg:grid-cols-[300px_minmax(0,1fr)]">
        <Card className="!p-3">
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            maxLength={64}
            placeholder="Order number or customer"
            aria-label="Search orders"
            className="mb-2 w-full rounded-md border border-line bg-surface px-3 py-1.5 text-sm outline-none focus:border-ink"
          />
          {error && <ErrorNote error={error} onRetry={reload} />}
          {orders?.length === 0 && <Empty>No orders match “{q}”.</Empty>}
          <ul className="max-h-[70vh] overflow-y-auto">
            {orders?.map((o) => (
              <li key={o.id}>
                <button
                  onClick={() =>
                    router.replace(`/orders?id=${encodeURIComponent(o.id)}`, { scroll: false })
                  }
                  aria-current={o.id === id ? "true" : undefined}
                  className={`flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-sm hover:bg-canvas ${o.id === id ? "bg-canvas font-medium" : ""}`}
                >
                  <span>
                    {o.id}
                    <span className="block text-xs font-normal text-muted">{o.customer}</span>
                  </span>
                  {o.open_cases > 0 && (
                    <span
                      title={`${o.open_cases} open ${o.open_cases === 1 ? "exception" : "exceptions"}`}
                      className="rounded-full bg-accent px-2 font-mono text-xs font-medium text-ink"
                    >
                      {o.open_cases}
                    </span>
                  )}
                </button>
              </li>
            ))}
          </ul>
        </Card>
        {id ? (
          <OrderDetail id={id} />
        ) : (
          <Card>
            <p className="py-10 text-center text-sm text-muted">
              Pick an order to trace its documents.
            </p>
          </Card>
        )}
      </div>
    </>
  );
}

function OrderDetail({ id }) {
  const { data, error, reload } = useApi(`/api/orders/${encodeURIComponent(id)}`);
  if (error)
    return (
      <div className="self-start">
        <ErrorNote error={error} onRetry={reload} />
      </div>
    );
  if (!data)
    return (
      <Card className="self-start">
        <Loading />
      </Card>
    );
  const { order, documents, cases } = data;

  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h2 className="text-lg font-semibold">{order.id}</h2>
            <p className="text-sm text-muted">
              {order.customer} · {order.channel} · created {date(order.created_at)} · requested{" "}
              {date(order.requested_date)}
            </p>
          </div>
          <div className="text-right">
            <div className="text-xs text-muted">Net value</div>
            <div className="text-xl font-semibold tabular-nums">{moneyExact(order.net_value)}</div>
          </div>
        </div>
        <table className="mt-4 w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-muted">
              <th className="pb-2 font-medium">Line</th>
              <th className="pb-2 font-medium">SKU</th>
              <th className="pb-2 text-right font-medium">Qty</th>
              <th className="pb-2 text-right font-medium">Unit price</th>
            </tr>
          </thead>
          <tbody>
            {order.lines.map((l) => (
              <tr key={l.line} className="border-t border-line">
                <td className="py-1.5 text-muted">{l.line}</td>
                <td className="py-1.5 font-mono text-xs">{l.sku}</td>
                <td className="py-1.5 text-right tabular-nums">{l.qty}</td>
                <td className="py-1.5 text-right tabular-nums">{moneyExact(l.unit_price)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <Card title="Documents">
        <ol className="relative space-y-4 border-l border-line pl-6">
          {documents.map((d) => {
            const Icon = ICONS[d.type] ?? FileText;
            return (
              <li key={d.id + d.type} className="relative">
                <span className="absolute -left-[37px] grid h-6 w-6 place-items-center rounded-full border border-line bg-surface">
                  <Icon size={13} className="text-ink" />
                </span>
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <div className="text-sm">
                    <span className="font-medium">{d.type}</span>{" "}
                    <span className="font-mono text-xs text-muted">{d.id}</span>
                    <div className="text-xs text-muted">
                      {d.status}
                      {d.detail ? ` · ${d.detail}` : ""}
                    </div>
                  </div>
                  <div className="text-right text-xs">
                    {d.amount && <div className="text-sm tabular-nums">{moneyExact(d.amount)}</div>}
                    <div className="text-muted">{dateTime(d.at)}</div>
                  </div>
                </div>
              </li>
            );
          })}
        </ol>
      </Card>

      {cases.length > 0 && (
        <Card title="Exceptions on this order">
          <ul className="divide-y divide-line">
            {cases.map((c) => (
              <li key={c.id} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                <Link href={`/cases?id=${c.id}`} className="hover:underline">
                  {c.title}
                </Link>
                <span className="flex shrink-0 gap-1.5">
                  <SeverityBadge severity={c.severity} />
                  <StatusBadge status={c.status} />
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
