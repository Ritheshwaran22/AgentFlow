import Link from "next/link";
import { ShieldCheck } from "lucide-react";
import { siteConfig } from "@/lib/siteConfig";

const PRODUCT_LINKS = [
  { href: "/", label: "Overview" },
  { href: "/#features", label: "Features" },
  { href: "/#how-it-works", label: "How It Works" },
  { href: "/workspace", label: "Customer Workspace" },
  { href: "/operations", label: "Operations Dashboard" },
];

const LEGAL_AND_COMPANY_LINKS = [
  { href: "/about", label: "About" },
  { href: "/privacy", label: "Privacy Policy" },
  { href: "/terms", label: "Terms and Conditions" },
  { href: "/cookies", label: "Cookie Policy" },
  { href: "/demo-disclaimer", label: "Demo Disclaimer" },
  { href: "/contact", label: "Contact" },
];

export function AppFooter() {
  return (
    <footer className="mt-auto border-t border-slate-200 bg-white">
      <div className="mx-auto w-full max-w-[1600px] px-4 py-10 sm:px-6 lg:px-8 xl:px-10">
        <div className="grid gap-8 md:grid-cols-12">
          <div className="space-y-3 md:col-span-5">
            <Link
              href="/"
              className="inline-flex items-center gap-2 text-sm font-semibold text-slate-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-700"
            >
              <span className="flex h-7 w-7 items-center justify-center rounded-md bg-blue-700 text-white">
                <ShieldCheck className="h-4 w-4" aria-hidden="true" />
              </span>
              <span>{siteConfig.appName}</span>
            </Link>
            <p className="max-w-md text-xs leading-relaxed text-slate-600">
              Customer Operations Management System for handling customer requests,
              refunds, subscription cancellations, human approvals, and operational
              records. All sample accounts and transactions run in an isolated
              simulated environment with no real payment processing.
            </p>
            <p className="text-xs text-slate-500">
              Source repository:{" "}
              <a
                href={siteConfig.githubUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="font-medium text-slate-700 underline decoration-slate-300 underline-offset-4 hover:text-blue-700"
              >
                GitHub repository
              </a>
            </p>
          </div>

          <div className="md:col-span-3">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-900">
              Platform
            </h2>
            <nav aria-label="Platform footer" className="mt-3">
              <ul className="space-y-1">
                {PRODUCT_LINKS.map((item) => (
                  <li key={item.label}>
                    <Link
                      href={item.href}
                      className="inline-flex min-h-[36px] items-center text-sm text-slate-600 transition-colors hover:text-blue-700"
                    >
                      {item.label}
                    </Link>
                  </li>
                ))}
              </ul>
            </nav>
          </div>

          <div className="md:col-span-4">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-900">
              Information and Policies
            </h2>
            <nav aria-label="Legal and company footer" className="mt-3">
              <ul className="grid grid-cols-1 gap-x-4 gap-y-1 sm:grid-cols-2">
                {LEGAL_AND_COMPANY_LINKS.map((item) => (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      className="inline-flex min-h-[36px] items-center text-sm text-slate-600 transition-colors hover:text-blue-700"
                    >
                      {item.label}
                    </Link>
                  </li>
                ))}
                <li>
                  <a
                    href={siteConfig.githubUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex min-h-[36px] items-center text-sm text-slate-600 transition-colors hover:text-blue-700"
                  >
                    GitHub Repository
                  </a>
                </li>
              </ul>
            </nav>
          </div>
        </div>

        <div className="mt-8 flex flex-col gap-2 border-t border-slate-200 pt-6 text-xs text-slate-500 sm:flex-row sm:items-center sm:justify-between">
          <p>{siteConfig.appName} | {siteConfig.tagline}</p>
          <p>Effective / Updated: {siteConfig.effectiveDate}</p>
        </div>
      </div>
    </footer>
  );
}
