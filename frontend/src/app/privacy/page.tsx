import type { Metadata } from "next";
import { InfoPageShell } from "@/components/InfoPageShell";
import { siteConfig } from "@/lib/siteConfig";

export const metadata: Metadata = {
  title: "Privacy Policy | AgentCore",
  description:
    "Accurate data handling, session storage, security controls, retention, and privacy disclosure for the AgentCore portfolio demo.",
};

export default function PrivacyPolicyPage() {
  const privacyEmail = siteConfig.privacyContactEmail;
  const owner = siteConfig.projectOwner;
  const hosting = siteConfig.hostingPlatform;
  const dbHosting = siteConfig.databaseHosting;

  return (
    <InfoPageShell
      badge="Legal"
      title="Privacy Policy"
      subtitle={`Effective date: ${siteConfig.effectiveDate}. This policy describes how the AgentCore portfolio demonstration collects, processes, and protects information.`}
    >
      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          1. Demonstration Context &amp; Operator Identity
        </h2>
        <p>
          AgentCore is a software engineering portfolio demonstration illustrating
          policy-enforced customer operations workflows. Do not enter real personal,
          payment, government ID, or confidential customer data into the demo.
        </p>
        <p>
          <strong>Project Owner / Operator:</strong>{" "}
          {owner
            ? owner
            : "Not specified in runtime configuration (configurable via NEXT_PUBLIC_PROJECT_OWNER)."}
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          2. Information Collected and Submitted
        </h2>
        <ul className="list-disc space-y-1.5 pl-5">
          <li>
            <strong>Sandbox &amp; Demo Inputs:</strong> Request text you submit in the
            Customer Workspace (such as sample refund amounts, order identifiers, or
            cancellation reasons), plus any sample customer, order, or subscription records
            created in local development mode.
          </li>
          <li>
            <strong>Technical Request Telemetry:</strong> Standard HTTP request metadata
            handled in server logs and database traces, including correlation IDs (
            <code className="font-mono text-xs">X-Correlation-ID</code>), endpoint path,
            status code, latency, and client IP address used strictly for sliding-window
            rate limiting.
          </li>
          <li>
            <strong>Reviewer Credentials:</strong> If an authorized reviewer signs in on
            the Operations Dashboard, credentials are verified server-side and exchanged for
            an HttpOnly cookie; raw tokens are never logged or stored in client browser storage.
          </li>
        </ul>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          3. How Information Is Used
        </h2>
        <p>Submitted data is used exclusively to:</p>
        <ul className="list-disc space-y-1.5 pl-5">
          <li>Extract structured request intent and run deterministic policy checks.</li>
          <li>Maintain isolated per-visitor sandbox state, approval queues, and audit traces.</li>
          <li>Protect the demo against abuse, CSRF attacks, and excessive burst traffic.</li>
        </ul>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          4. Storage, Database, and Hosting Arrangements
        </h2>
        <p>
          Demo workflow state, LangGraph checkpoints, simulated execution logs, session
          revocations, and workflow traces are persisted in the configured SQL database
          (PostgreSQL in hosted environments, or SQLite in local development fallback).
        </p>
        <ul className="list-disc space-y-1.5 pl-5">
          <li>
            <strong>Application Hosting:</strong>{" "}
            {hosting
              ? hosting
              : "Operator-configured runtime (set NEXT_PUBLIC_HOSTING_PROVIDER in environment configuration)."}
          </li>
          <li>
            <strong>Database Hosting:</strong>{" "}
            {dbHosting
              ? dbHosting
              : "Operator-configured PostgreSQL instance (set NEXT_PUBLIC_DATABASE_PROVIDER in environment configuration)."}
          </li>
        </ul>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          5. Authentication, Cookies &amp; Browser Storage
        </h2>
        <p>
          Authentication sessions use HMAC-SHA256 signed <strong>HttpOnly</strong>{" "}
          cookies (<code className="font-mono text-xs">agentcore_customer_session</code>{" "}
          and <code className="font-mono text-xs">agentcore_reviewer_session</code>) with{" "}
          <code className="font-mono text-xs">SameSite=Lax</code> and a CSRF token cookie (
          <code className="font-mono text-xs">agentcore_csrf</code>). Logged-out session IDs
          are persisted in the <code className="font-mono text-xs">revoked_sessions</code>{" "}
          table until natural token expiration. See the{" "}
          <a href="/cookies" className="font-medium text-slate-900 underline">
            Cookie Policy
          </a>{" "}
          for complete details. AgentCore uses no analytics or advertising cookies.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          6. Security Measures &amp; Limitations
        </h2>
        <p>
          Implemented technical safeguards include server-side ownership checks, HttpOnly
          cookies, double-submit CSRF + Origin validation, HTTPS/HSTS enforcement in
          production mode, security response headers, log redaction for tokens/emails, and
          HTTP rate limiting. Because this is a demonstration application, no formal security
          compliance certification (such as SOC 2, ISO 27001, or PCI-DSS) is claimed, and
          visitors must not submit sensitive personal or financial information.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          7. Data Retention &amp; Deletion
        </h2>
        <p>
          Session cookies expire according to <code className="font-mono text-xs">SESSION_TTL_SECONDS</code>{" "}
          (default 3,600 seconds), and expired <code className="font-mono text-xs">revoked_sessions</code>{" "}
          entries are automatically pruned on subsequent revocations. Sandbox customer
          records, workflow checkpoints, and audit logs remain in the demo database until
          cleared or rotated by the environment operator.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          8. Third-Party Services
        </h2>
        <p>
          No payment gateways, CRM systems, or advertising networks are integrated. By
          default (<code className="font-mono text-xs">LLM_PROVIDER=none</code>), request
          intent extraction runs locally without calling an external AI provider. If the
          operator optionally enables an external LLM provider or OIDC identity provider via
          backend environment variables, requests submitted during triage or login will be
          sent only to that configured provider.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          9. Privacy Contact Details
        </h2>
        {privacyEmail ? (
          <p>
            For privacy or data-deletion requests regarding this deployment, contact{" "}
            <a
              href={`mailto:${privacyEmail}`}
              className="font-medium text-slate-900 underline"
            >
              {privacyEmail}
            </a>
            .
          </p>
        ) : (
          <p>
            No dedicated privacy email address has been configured for this environment
            (set <code className="font-mono text-xs">NEXT_PUBLIC_PRIVACY_CONTACT_EMAIL</code>{" "}
            or <code className="font-mono text-xs">NEXT_PUBLIC_CONTACT_EMAIL</code>). You
            may also reach the project repository via the{" "}
            <a href="/contact" className="font-medium text-slate-900 underline">
              Contact page
            </a>
            .
          </p>
        )}
      </section>
    </InfoPageShell>
  );
}
