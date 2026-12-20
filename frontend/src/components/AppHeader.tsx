"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Briefcase, Home, ShieldCheck, UserCheck } from "lucide-react";

interface AppHeaderProps {
  apiHealthy?: boolean | null;
}

export function AppHeader({ apiHealthy }: AppHeaderProps) {
  const pathname = usePathname();

  const navItems = [
    {
      href: "/",
      label: "Overview",
      icon: Home,
      active: pathname === "/",
    },
    {
      href: "/workspace",
      label: "Customer Workspace",
      icon: UserCheck,
      active: pathname.startsWith("/workspace"),
    },
    {
      href: "/operations",
      label: "Operations Dashboard",
      icon: Briefcase,
      active: pathname.startsWith("/operations"),
    },
  ];

  return (
    <header className="border-b border-slate-200 bg-white">
      <div className="flex w-full flex-wrap items-center justify-between gap-4 px-4 py-4 sm:px-6 lg:px-8 xl:px-10">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 bg-slate-900 text-white">
            <ShieldCheck className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <Link
              href="/"
              className="text-base font-semibold tracking-tight text-slate-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900"
            >
              AgentCore
            </Link>
            <p className="text-xs text-slate-500">
              Customer Operations
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <nav aria-label="Primary" className="flex items-center gap-1.5">
            {navItems.map((item) => {
              const Icon = item.icon;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  aria-current={item.active ? "page" : undefined}
                  className={`inline-flex min-h-[40px] items-center gap-2 rounded-lg border px-3 py-1.5 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900 ${
                    item.active
                      ? "border-slate-900 bg-slate-900 text-white"
                      : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                  }`}
                >
                  <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>{item.label}</span>
                </Link>
              );
            })}
          </nav>

          {apiHealthy !== undefined ? (
            <div
              className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700"
              aria-live="polite"
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  apiHealthy === true
                    ? "bg-emerald-600"
                    : apiHealthy === false
                      ? "bg-rose-600"
                      : "bg-slate-400"
                }`}
                aria-hidden="true"
              />
              <span>
                {apiHealthy === true
                  ? "API Online"
                  : apiHealthy === false
                    ? "API Offline"
                    : "Checking API"}
              </span>
            </div>
          ) : (
            <span className="inline-flex items-center rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-600">
              Portfolio Demo
            </span>
          )}
        </div>
      </div>
    </header>
  );
}
