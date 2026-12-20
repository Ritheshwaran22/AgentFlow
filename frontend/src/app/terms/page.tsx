import type { Metadata } from "next";
import { InfoPageShell } from "@/components/InfoPageShell";
import { siteConfig } from "@/lib/siteConfig";

export const metadata: Metadata = {
  title: "Terms & Conditions | AgentCore",
  description:
    "Terms governing permitted use, simulated operations, demo limitations, and liability for the AgentCore portfolio application.",
};

export default function TermsPage() {
  const owner = siteConfig.projectOwner;
  const email = siteConfig.contactEmail;

  return (
    <InfoPageShell
      badge="Legal"
      title="Terms & Conditions"
      subtitle={`Effective date: ${siteConfig.effectiveDate}. Please review these terms before using the AgentCore demonstration environment.`}
    >
      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          1. Acceptance of Terms
        </h2>
        <p>
          By accessing or interacting with this AgentCore web application, you agree to
          use the site strictly as a non-commercial software demonstration subject to these
          Terms &amp; Conditions.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          2. Permitted Use &amp; Demo Account Restrictions
        </h2>
        <p>
          You may explore the Overview, Customer Workspace, legal pages, and—when
          explicitly authorized—the Operations Dashboard to evaluate AgentCore&apos;s
          policy enforcement and workflow orchestration architecture. Demo sessions are
          isolated sandboxes provided strictly for evaluation. Do not submit real customer
          PII, real payment details, or production business data.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          3. Prohibited Activities
        </h2>
        <ul className="list-disc space-y-1.5 pl-5">
          <li>
            Automated scraping, credential stuffing, denial-of-service attempts, or traffic
            designed to circumvent HTTP rate limits or session isolation.
          </li>
          <li>
            Attempting unauthorized access to Operations Dashboard endpoints, CSRF bypasses,
            or cross-customer record tampering.
          </li>
          <li>Uploading unlawful, abusive, malicious, or confidential third-party data.</li>
        </ul>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          4. Simulated Operations &amp; No Financial Guarantee
        </h2>
        <p>
          All orders, subscriptions, refund records, approvals, and cancellations in
          AgentCore are <strong>simulated</strong> in an internal application database.
          No real funds are debited or refunded, no payment processor is connected, and no
          real external subscription or billing service is cancelled or modified.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          5. User Responsibilities
        </h2>
        <p>
          You remain responsible for any text entered into the demo and for honoring rate
          limits and session boundaries. Authorized reviewers accessing protected operations
          must protect configured tokens or OIDC credentials.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          6. Availability &amp; Service Limitations
        </h2>
        <p>
          This demonstration is provided &ldquo;as is&rdquo; and &ldquo;as available&rdquo;
          without uptime SLAs, durability guarantees, or support obligations. Sandbox data
          may be reset, cleared, or taken offline at any time.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          7. Intellectual Property
        </h2>
        <p>
          Source code for AgentCore is published via{" "}
          <a
            href={siteConfig.githubUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="font-medium text-slate-900 underline"
          >
            {siteConfig.githubUrl}
          </a>{" "}
          by{" "}
          {owner
            ? owner
            : "the project author (configurable via NEXT_PUBLIC_PROJECT_OWNER)"}
          . All rights remain subject to the terms of that repository.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          8. Limitation of Liability
        </h2>
        <p>
          To the maximum extent permitted by applicable law, the project author and host
          operators shall not be liable for any direct, indirect, incidental, or
          consequential damages arising from reliance on, inability to use, or data reset
          within this portfolio demonstration.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          9. Changes &amp; Contact Information
        </h2>
        <p>
          These terms may be updated as the project evolves. For questions regarding these
          terms,{" "}
          {email ? (
            <>
              contact{" "}
              <a
                href={`mailto:${email}`}
                className="font-medium text-slate-900 underline"
              >
                {email}
              </a>
              .
            </>
          ) : (
            <>
              visit the{" "}
              <a href="/contact" className="font-medium text-slate-900 underline">
                Contact page
              </a>{" "}
              (or configure{" "}
              <code className="font-mono text-xs">NEXT_PUBLIC_CONTACT_EMAIL</code>).
            </>
          )}
        </p>
      </section>
    </InfoPageShell>
  );
}
