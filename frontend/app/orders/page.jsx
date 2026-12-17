"use client";

import { Banknote, FileText, PackageCheck, RotateCcw, ShoppingCart, Truck } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Card, ErrorNote, Loading, PageHeader, SeverityBadge, StatusBadge } from "@/components/ui";
import { date, money, useApi } from "@/lib/api";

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
  const [q, setQ] = useState("");
  const id = params.get("id");
  const { data: orders } = useApi(`/api/orders?limit=40${q ? `&q=${encodeURIComponent(q)}` : ""}`);

  return (
    <>
      <PageHeader
        title="Document flow"
        subtitle="Every ERP document behind one sales order, in the order it happened."
      />
      <div className="grid gap-4 lg:grid-cols-[300px_minmax(0,1fr)]">
        <Card className="!p-3">
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Order number or customer"
            className="mb-2 w-full rounded-lg border border-line px-3 py-1.5 text-sm outline-none focus:border-accent"
          />
          <ul className="max-h-[70vh] overflow-y-auto">
            {orders?.map((o) => (
              <li key={o.id}>
                <button
                  onClick={() => router.replace(`/orders?id=${o.id}`, { scroll: false })}
                  className={`flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-sm hover:bg-canvas ${o.id === id ? "bg-canvas font-medium" : ""}`}
                >
                  <span>
                    {o.id}
                    <span className="block text-xs font-normal text-muted">{o.customer}</span>
                  </span>
                  {o.open_cases > 0 && (
                    <span className="rounded-full bg-accent px-2 font-mono text-xs font-medium text-ink">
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
  const { data, error } = useApi(`/api/orders/${id}`);
  if (error) return <ErrorNote message={error} />;
  if (!data)
    return (
      <Card>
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
            <div className="text-xl font-semibold tabular-nums">{money(order.net_value)}</div>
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
                <td className="py-1.5 text-right tabular-nums">{money(l.unit_price)}</td>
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
                    {d.amount && <div className="text-sm tabular-nums">{money(d.amount)}</div>}
                    <div className="text-muted">{date(d.at)}</div>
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
