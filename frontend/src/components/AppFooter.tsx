import Link from "next/link";
import { siteConfig } from "@/lib/siteConfig";

const FOOTER_LINKS = [
  { href: "/privacy", label: "Privacy Policy" },
  { href: "/terms", label: "Terms and Conditions" },
  { href: "/cookies", label: "Cookie Policy" },
  { href: "/demo-disclaimer", label: "Demo Disclaimer" },
];

export function AppFooter() {
  return (
    <footer className="mt-auto border-t border-slate-200 bg-white">
      <div className="mx-auto flex w-full max-w-[1600px] flex-col gap-4 px-4 py-6 sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8 xl:px-10">
        <p className="text-xs text-slate-600">
          <span className="font-semibold text-slate-900">{siteConfig.appName}</span>{" "}
          | Customer Operations Management (Simulated Demo)
        </p>

        <nav aria-label="Footer">
          <ul className="flex flex-wrap items-center gap-x-5 gap-y-2">
            {FOOTER_LINKS.map((item) => (
              <li key={item.href}>
                <Link
                  href={item.href}
                  className="inline-flex min-h-[36px] items-center text-xs font-medium text-slate-600 transition-colors hover:text-blue-700 hover:underline"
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
                className="inline-flex min-h-[36px] items-center text-xs font-medium text-slate-600 transition-colors hover:text-blue-700 hover:underline"
              >
                GitHub
              </a>
            </li>
          </ul>
        </nav>
      </div>
    </footer>
  );
}
