"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { signOut, useMe } from "@/components/auth-gate";

const NAV = [
  { href: "/dashboard", label: "Dashboard" },
  { href: "/projects", label: "Projects" },
  { href: "/opportunities", label: "Opportunities" },
  { href: "/reports", label: "Reports" },
  { href: "/settings", label: "Settings" },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const me = useMe();

  return (
    <div className="min-h-screen md:grid md:grid-cols-[15rem_1fr]">
      <aside className="flex flex-wrap items-center gap-3 bg-foreground p-4 text-white md:sticky md:top-0 md:h-screen md:flex-col md:flex-nowrap md:items-stretch">
        <p className="text-sm font-semibold tracking-wide">FRICTION ATLAS</p>
        <nav aria-label="Main" className="flex flex-wrap gap-1 md:mt-4 md:flex-col md:flex-nowrap">
          {NAV.map(({ href, label }) => {
            const active = pathname.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                aria-current={active ? "page" : undefined}
                className={`rounded-md px-3 py-2 text-sm ${active ? "bg-white/15 font-medium" : "text-white/80 hover:bg-white/10"}`}
              >
                {label}
              </Link>
            );
          })}
        </nav>
        <div className="ml-auto text-right text-xs text-white/70 md:mt-auto md:ml-0 md:text-left">
          <p className="truncate">{me.organization.name}</p>
          <p className="truncate">
            {me.name} · {me.role}
          </p>
          <button type="button" onClick={signOut} className="mt-1 underline hover:text-white">
            Sign out
          </button>
        </div>
      </aside>
      <main className="min-w-0 p-4 md:p-8">
        <div className="mx-auto grid max-w-5xl gap-6">{children}</div>
      </main>
    </div>
  );
}
