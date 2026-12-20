import type { Metadata } from "next";
import { ExternalLink, Mail, Settings } from "lucide-react";
import { InfoPageShell } from "@/components/InfoPageShell";
import { siteConfig } from "@/lib/siteConfig";

export const metadata: Metadata = {
  title: "Contact | AgentCore",
  description:
    "Project maintainer contact options and configurable deployment contact settings for AgentCore.",
};

export default function ContactPage() {
  const hasEmail = Boolean(siteConfig.contactEmail);
  const owner = siteConfig.projectOwner;

  return (
    <InfoPageShell
      badge="Contact"
      title="Contact & Maintainer Information"
      subtitle="Verified project repository links and environment-configured maintainer contact channels."
    >
      <section className="space-y-3">
        <h2 className="text-base font-semibold text-slate-900">
          Project Maintainer Channels
        </h2>

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <ExternalLink className="h-4 w-4 text-slate-700" aria-hidden="true" />
              <span>GitHub Repository &amp; Issues</span>
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
              For technical questions, code review feedback, or bug reports regarding
              AgentCore, open an issue or review the source repository:
            </p>
            <a
              href={siteConfig.githubUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="mt-3 inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-100"
            >
              <span>Open {siteConfig.githubUrl.replace(/^https?:\/\//, "")}</span>
              <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
            </a>
          </div>

          <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <Mail className="h-4 w-4 text-slate-700" aria-hidden="true" />
              <span>Direct Email Contact</span>
            </div>
            {hasEmail ? (
              <>
                <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
                  {owner ? `Maintainer: ${owner}. ` : ""}Reach the operator directly for
                  demo access inquiries or security disclosures:
                </p>
                <a
                  href={`mailto:${siteConfig.contactEmail}`}
                  className="mt-3 inline-flex min-h-[40px] items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
                >
                  <Mail className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{siteConfig.contactEmail}</span>
                </a>
              </>
            ) : (
              <div className="mt-1.5 space-y-2 text-xs leading-relaxed text-slate-600">
                <p>
                  No direct email address is configured for this deployment yet. Use the
                  GitHub repository link to contact the project maintainer, or configure the
                  environment variables below to display a direct mail link:
                </p>
                <div className="flex items-start gap-2 rounded-md border border-slate-200 bg-white p-2.5 font-mono text-[11px] text-slate-700">
                  <Settings className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-500" aria-hidden="true" />
                  <div>
                    <div>NEXT_PUBLIC_PROJECT_OWNER=...</div>
                    <div>NEXT_PUBLIC_CONTACT_EMAIL=...</div>
                    <div>NEXT_PUBLIC_PRIVACY_CONTACT_EMAIL=...</div>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          Security &amp; Demo Inquiries
        </h2>
        <p>
          Please do not send sensitive credentials or personal customer information via
          public issue trackers. Reviewer access tokens for the Operations Dashboard are
          managed solely by the server operator and are never published on client pages.
        </p>
      </section>
    </InfoPageShell>
  );
}
