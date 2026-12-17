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

const isActive = (path, href) => (href === "/" ? path === "/" : path.startsWith(href));

export function Nav() {
  const path = usePathname();
  return (
    <>
      <MobileNav path={path} />
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-line bg-surface px-5 py-6 md:flex">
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
            const active = isActive(path, href);
            return (
              <Link
                key={href}
                href={href}
                aria-current={active ? "page" : undefined}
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
    </>
  );
}

// Below tablet width the sidebar becomes a sticky top bar with scrollable tabs.
function MobileNav({ path }) {
  return (
    <header className="sticky top-0 z-10 border-b border-line bg-surface md:hidden">
      <Link href="/" className="flex items-center gap-2 px-4 pt-3">
        <Logo size={28} />
        <span className="font-serif text-xl italic leading-none">cashloop</span>
      </Link>
      <nav className="flex gap-1 overflow-x-auto px-3 py-2 [scrollbar-width:none]">
        {LINKS.map(({ href, label }) => (
          <Link
            key={href}
            href={href}
            aria-current={isActive(path, href) ? "page" : undefined}
            className={`shrink-0 rounded-md px-3 py-1.5 text-sm ${
              isActive(path, href) ? "bg-canvas font-medium text-ink" : "text-muted"
            }`}
          >
            {label}
          </Link>
        ))}
      </nav>
    </header>
  );
}
