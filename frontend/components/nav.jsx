"use client";

import { FileText, GitBranch, LayoutDashboard, ListChecks, Workflow } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Logo } from "@/components/ui";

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
    <aside className="sticky top-0 flex h-screen w-60 shrink-0 flex-col border-r border-line bg-surface px-5 py-6">
      <Link href="/" className="mb-10 flex items-center gap-2 px-2">
        <Logo size={38} />
        <span>
          <span className="block font-serif text-[1.65rem] italic leading-none">cashloop</span>
          <span className="mt-1 block font-mono text-[9.5px] uppercase tracking-[0.14em] text-muted">
            order → cash ↺
          </span>
        </span>
      </Link>
      <nav className="space-y-0.5">
        {LINKS.map(({ href, label, icon: Icon }) => {
          const active = href === "/" ? path === "/" : path.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              className={`flex items-center gap-2.5 rounded-md px-3 py-2 text-sm transition ${
                active
                  ? "bg-canvas font-medium text-ink shadow-[inset_3px_0_0_0_var(--color-accent)]"
                  : "text-muted hover:bg-canvas hover:text-ink"
              }`}
            >
              <Icon size={16} strokeWidth={1.75} />
              {label}
            </Link>
          );
        })}
      </nav>
      <div className="mt-auto border-t border-dashed border-line px-2 pt-4 text-xs leading-relaxed text-muted">
        <span className="font-serif text-base italic text-ink">Every number here</span> is worked
        out live from sales orders, deliveries, invoices and payments. Synthetic data.
      </div>
    </aside>
  );
}
