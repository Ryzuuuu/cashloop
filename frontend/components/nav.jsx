"use client";

import { FileText, GitBranch, LayoutDashboard, ListChecks, Workflow } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

const LINKS = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/cases", label: "Exceptions", icon: ListChecks },
  { href: "/process", label: "Process mining", icon: Workflow },
  { href: "/orders", label: "Document flow", icon: GitBranch },
  { href: "/docs", label: "Requirements", icon: FileText },
];

export function Nav() {
  const path = usePathname();
  return (
    <aside className="sticky top-0 flex h-screen w-60 shrink-0 flex-col border-r border-line bg-surface px-4 py-6">
      <Link href="/" className="mb-8 flex items-center gap-2.5 px-2">
        <span className="grid h-8 w-8 place-items-center rounded-lg bg-ink text-sm font-bold text-white">
          C
        </span>
        <span>
          <span className="block text-sm font-semibold leading-tight">Cashloop</span>
          <span className="block text-xs text-muted">Order-to-Cash intelligence</span>
        </span>
      </Link>
      <nav className="space-y-0.5">
        {LINKS.map(({ href, label, icon: Icon }) => {
          const active = href === "/" ? path === "/" : path.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              className={`flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm transition ${active ? "bg-canvas font-medium text-ink" : "text-muted hover:bg-canvas hover:text-ink"}`}
            >
              <Icon size={16} strokeWidth={1.75} />
              {label}
            </Link>
          );
        })}
      </nav>
      <div className="mt-auto rounded-lg bg-canvas p-3 text-xs leading-relaxed text-muted">
        Synthetic ERP data. Every figure is computed live from sales orders, deliveries, invoices
        and payments.
      </div>
    </aside>
  );
}
