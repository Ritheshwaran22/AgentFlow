import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { AppFooter } from "./AppFooter";
import { AppHeader } from "./AppHeader";

interface InfoPageShellProps {
  title: string;
  subtitle: string;
  badge?: string;
  children: React.ReactNode;
}

export function InfoPageShell({
  title,
  subtitle,
  badge = "Public Documentation",
  children,
}: InfoPageShellProps) {
  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900">
      <AppHeader />

      <main
        id="main-content"
        className="mx-auto w-full max-w-4xl flex-1 px-4 py-8 sm:px-6 lg:px-8"
      >
        <div className="mb-6">
          <Link
            href="/"
            className="inline-flex min-h-[40px] items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-blue-700"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            <span>Back to Overview</span>
          </Link>
        </div>

        <article className="rounded-lg border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
          <div className="border-b border-slate-200 pb-6">
            <span className="inline-flex items-center rounded-md border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs font-medium text-slate-700">
              {badge}
            </span>
            <h1 className="mt-3 text-2xl font-semibold tracking-tight text-slate-900 sm:text-3xl">
              {title}
            </h1>
            <p className="mt-2 text-sm leading-relaxed text-slate-600 sm:text-base">
              {subtitle}
            </p>
          </div>

          <div className="mt-6 space-y-6 text-sm leading-relaxed text-slate-700">
            {children}
          </div>
        </article>
      </main>

      <AppFooter />
    </div>
  );
}
