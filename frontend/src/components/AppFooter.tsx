import Link from "next/link";
import { ShieldCheck } from "lucide-react";
import { siteConfig } from "@/lib/siteConfig";

const FOOTER_LINKS = [
  { href: "/about", label: "About" },
  { href: "/demo-disclaimer", label: "Demo Disclaimer" },
  { href: "/privacy", label: "Privacy Policy" },
  { href: "/terms", label: "Terms & Conditions" },
  { href: "/cookies", label: "Cookie Policy" },
  { href: "/contact", label: "Contact" },
];

export function AppFooter() {
  return (
    <footer className="mt-auto border-t border-slate-200 bg-white">
      <div className="w-full px-4 py-8 sm:px-6 lg:px-8 xl:px-10">
        <div className="flex flex-col gap-6 lg:flex-row lg:items-start lg:justify-between">
          <div className="max-w-xl space-y-2">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <ShieldCheck className="h-4 w-4 text-slate-700" aria-hidden="true" />
              <span>{siteConfig.appName} — Simulated Customer Operations Demo</span>
            </div>
            <p className="text-xs leading-relaxed text-slate-600">
              Portfolio demonstration environment. Customer records, orders,
              subscriptions, refunds, and cancellations are simulated in-database.
              No real payment processor or external subscription billing system
              is connected.
            </p>
            <p className="text-xs text-slate-500">
              Source repository:{" "}
              <a
                href={siteConfig.githubUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="font-medium text-slate-700 underline decoration-slate-300 underline-offset-4 hover:text-slate-900"
              >
                {siteConfig.githubUrl}
              </a>
            </p>
          </div>

          <div className="space-y-3">
            <nav aria-label="Footer" className="flex flex-wrap gap-x-5 gap-y-2">
              {FOOTER_LINKS.map((item) => (
                <Link
                  key={item.href}
                  href={item.href}
                  className="inline-flex min-h-[40px] items-center text-sm font-medium text-slate-600 underline-offset-4 hover:text-slate-900 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900"
                >
                  {item.label}
                </Link>
              ))}
            </nav>
            <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-500">
              <Link href="/workspace" className="hover:text-slate-800 hover:underline">
                Try Live Demo
              </Link>
              <Link href="/operations" className="hover:text-slate-800 hover:underline">
                Operations Dashboard
              </Link>
              <span>Effective / Updated: {siteConfig.effectiveDate}</span>
            </div>
          </div>
        </div>
      </div>
    </footer>
  );
}
