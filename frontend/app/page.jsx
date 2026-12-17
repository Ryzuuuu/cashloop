"use client";

import Link from "next/link";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { Card, Empty, ErrorNote, Loading, PageHeader, Stat } from "@/components/ui";
import { date, money, moneyShort, monthLabel, useApi } from "@/lib/api";

// Past-due share of receivables above which the KPI is flagged.
const OVERDUE_ALERT_SHARE = 15;
// Credit utilisation (%) from which an account is on watch.
const CREDIT_WATCH = 80;

const AGING_COLORS = {
  Current: "#d8ccb6",
  "1-30": "#e9b872",
  "31-60": "#f08a4b",
  "61-90": "#ff5c35",
  "90+": "#a8331a",
};

export default function OverviewPage() {
  const { data, error, reload } = useApi("/api/overview");
  if (error) return <ErrorNote error={error} onRetry={reload} />;
  if (!data) return <Loading label="Computing KPIs" />;
  const { kpis, cases, trend, exposure } = data;
  const trendData = trend.map((t) => ({
    month: monthLabel(t.month),
    Billed: Number(t.billed),
    Collected: Number(t.collected),
  }));
  const maxRule = Math.max(...cases.by_rule.map((r) => Number(r.impact)), 1);
  return (
    <>
      <PageHeader
        title="Order-to-Cash overview"
        subtitle={`${kpis.orders} sales orders · as of ${date(kpis.as_of)}`}
      />

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat
          label="Open receivables"
          value={moneyShort(kpis.open_ar)}
          note={`${kpis.overdue_share}% past due (${moneyShort(kpis.overdue_ar)})`}
          tone={kpis.overdue_share > OVERDUE_ALERT_SHARE ? "bad" : "neutral"}
        />
        <Stat
          label="Days sales outstanding"
          value={`${kpis.dso_days} days`}
          note="Open AR ÷ last 90 days billing × 90"
        />
        <Stat
          label="Order-to-cash cycle"
          value={kpis.avg_cycle_days === null ? "–" : `${kpis.avg_cycle_days} days`}
          note="Order created → final payment"
        />
        <Stat
          label="Value at risk"
          value={moneyShort(cases.value_at_risk)}
          note={
            <Link href="/cases" className="underline-offset-2 hover:underline">
              {cases.open_cases} open exceptions →
            </Link>
          }
          tone="bad"
        />
        <Stat
          label="On-time delivery"
          value={`${kpis.on_time_delivery}%`}
          note="Delivered on or before the requested date"
        />
        <Stat
          label="Perfect order rate"
          value={`${kpis.perfect_order_rate}%`}
          note="On time, error-free and fully paid"
        />
        <Stat
          label="Invoice accuracy"
          value={`${kpis.invoice_accuracy}%`}
          note="No quantity, price or duplicate error"
        />
        <Stat
          label="Collected"
          value={moneyShort(kpis.collected_total)}
          note={`of ${moneyShort(kpis.billed_total)} billed`}
        />
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card title="Billed vs collected" hint="by month" className="lg:col-span-2">
          <div className="h-64">
            <ResponsiveContainer>
              <BarChart data={trendData} barGap={2}>
                <CartesianGrid vertical={false} stroke="#e2d9c8" strokeDasharray="3 4" />
                <XAxis dataKey="month" tickLine={false} axisLine={false} fontSize={12} />
                <YAxis
                  tickFormatter={(v) => moneyShort(v)}
                  tickLine={false}
                  axisLine={false}
                  fontSize={12}
                  width={60}
                />
                <Tooltip formatter={(v) => money(Number(v))} cursor={{ fill: "#f3eee4" }} />
                <Legend
                  iconType="circle"
                  iconSize={8}
                  wrapperStyle={{ fontSize: 12 }}
                  formatter={(value) => <span className="text-ink">{value}</span>}
                />
                <Bar dataKey="Billed" fill="#d8ccb6" radius={[4, 4, 0, 0]} />
                <Bar dataKey="Collected" fill="#1f1b16" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card title="Receivables aging" hint="days past due">
          <div className="space-y-3">
            {kpis.aging.map((a) => {
              const share =
                Number(kpis.open_ar) > 0 ? (Number(a.amount) / Number(kpis.open_ar)) * 100 : 0;
              return (
                <div key={a.bucket}>
                  <div className="mb-1 flex justify-between text-xs">
                    <span className="font-medium">{a.bucket}</span>
                    <span className="tabular-nums text-muted">
                      {moneyShort(a.amount)} · {share.toFixed(1)}%
                    </span>
                  </div>
                  <div className="h-2 rounded-full bg-canvas">
                    <div
                      className="h-2 rounded-full"
                      style={{ width: `${share}%`, background: AGING_COLORS[a.bucket] }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </Card>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card title="Where the money is stuck" hint="open exceptions by control">
          {cases.by_rule.length === 0 && <Empty>No open exceptions.</Empty>}
          <ul className="space-y-3">
            {cases.by_rule.map((r) => (
              <li key={r.rule_code}>
                <Link href={`/cases?rule=${r.rule_code}`} className="group block">
                  <div className="mb-1 flex justify-between gap-4 text-sm">
                    <span className="group-hover:underline">{r.rule_name}</span>
                    <span className="shrink-0 tabular-nums text-muted">
                      {r.cases} · {moneyShort(r.impact)}
                    </span>
                  </div>
                  <div className="h-1.5 rounded-full bg-canvas">
                    <div
                      className="h-1.5 rounded-full bg-accent"
                      style={{ width: `${(Number(r.impact) / maxRule) * 100}%` }}
                    />
                  </div>
                </Link>
              </li>
            ))}
          </ul>
        </Card>

        <Card title="Credit exposure" hint="open AR against approved limit">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs text-muted">
                <th className="pb-2 font-medium">Customer</th>
                <th className="pb-2 text-right font-medium">Open AR</th>
                <th className="w-40 pb-2 pl-4 font-medium">Utilisation</th>
              </tr>
            </thead>
            <tbody>
              {exposure.slice(0, 8).map((c) => (
                <tr key={c.customer_id} className="border-t border-line">
                  <td className="py-2">
                    {c.name}
                    <span className="ml-1.5 text-xs text-muted">{c.region}</span>
                  </td>
                  <td className="py-2 text-right tabular-nums">{moneyShort(c.open_ar)}</td>
                  <td className="py-2 pl-4">
                    <div className="flex items-center gap-2">
                      <div className="h-1.5 flex-1 rounded-full bg-canvas">
                        <div
                          className={`h-1.5 rounded-full ${c.utilisation > 100 ? "bg-accent" : c.utilisation > CREDIT_WATCH ? "bg-[#e9b872]" : "bg-ink"}`}
                          style={{ width: `${Math.min(c.utilisation, 100)}%` }}
                        />
                      </div>
                      <span
                        className={`w-11 text-right text-xs tabular-nums ${c.utilisation > 100 ? "font-semibold text-bad" : "text-muted"}`}
                      >
                        {c.utilisation.toFixed(0)}%
                      </span>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </div>
    </>
  );
}
