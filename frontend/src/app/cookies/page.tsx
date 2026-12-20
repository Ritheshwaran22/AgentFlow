import type { Metadata } from "next";
import { InfoPageShell } from "@/components/InfoPageShell";
import { siteConfig } from "@/lib/siteConfig";

export const metadata: Metadata = {
  title: "Cookie Policy | AgentCore",
  description:
    "Exact inventory of strictly necessary session and CSRF cookies used by AgentCore—with zero analytics or advertising cookies.",
};

const COOKIE_ROWS = [
  {
    name: "agentcore_customer_session",
    purpose:
      "HMAC-SHA256 signed session token binding Customer Workspace requests to your sandbox or OIDC customer ID and CSRF hash.",
    attributes: "HttpOnly, SameSite=Lax, Path=/, Secure in HTTPS/production",
    duration: "Configurable via SESSION_TTL_SECONDS (default 3,600s)",
  },
  {
    name: "agentcore_reviewer_session",
    purpose:
      "HMAC-SHA256 signed session token issued after Operations Dashboard sign-in to authorize queue, trace, evaluation, and approval APIs.",
    attributes: "HttpOnly, SameSite=Lax, Path=/, Secure in HTTPS/production",
    duration: "Configurable via SESSION_TTL_SECONDS or OIDC JWT expiry",
  },
  {
    name: "agentcore_csrf",
    purpose:
      "Non-HttpOnly cryptographic token matched by the frontend as X-CSRF-Token on mutating POST requests to prevent cross-site request forgery.",
    attributes: "SameSite=Lax, Path=/, Secure in HTTPS/production",
    duration: "Matches active session lifetime",
  },
];

export default function CookiePolicyPage() {
  return (
    <InfoPageShell
      badge="Legal"
      title="Cookie Policy"
      subtitle={`Effective date: ${siteConfig.effectiveDate}. Accurate technical inventory of cookies and browser storage actually used by AgentCore.`}
    >
      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          1. Strictly Necessary Cookies Only
        </h2>
        <p>
          AgentCore sets cookies solely to authenticate active workspace sessions and
          protect state-changing requests against Cross-Site Request Forgery (CSRF).{" "}
          <strong>
            The application does not use analytics cookies, advertising cookies, behavioral
            fingerprinting, or third-party marketing pixels.
          </strong>
        </p>
      </section>

      <section className="space-y-3">
        <h2 className="text-base font-semibold text-slate-900">
          2. Active Cookie Inventory
        </h2>
        <div className="overflow-x-auto rounded-lg border border-slate-200">
          <table className="w-full text-left text-xs sm:text-sm">
            <caption className="sr-only">
              Cookies set by the AgentCore backend API
            </caption>
            <thead className="bg-slate-50 text-slate-700">
              <tr>
                <th scope="col" className="px-4 py-2.5 font-semibold">
                  Cookie Name
                </th>
                <th scope="col" className="px-4 py-2.5 font-semibold">
                  Purpose
                </th>
                <th scope="col" className="px-4 py-2.5 font-semibold">
                  Security Attributes
                </th>
                <th scope="col" className="px-4 py-2.5 font-semibold">
                  Expiration
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 bg-white">
              {COOKIE_ROWS.map((row) => (
                <tr key={row.name} className="align-top">
                  <td className="px-4 py-3 font-mono text-xs font-medium text-slate-900">
                    {row.name}
                  </td>
                  <td className="px-4 py-3 text-slate-700">{row.purpose}</td>
                  <td className="px-4 py-3 text-slate-600">{row.attributes}</td>
                  <td className="px-4 py-3 text-slate-600">{row.duration}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          3. Browser Storage Usage
        </h2>
        <p>
          In local development mode (<code className="font-mono text-xs">PUBLIC_DEMO_MODE=false</code>),
          the Customer Workspace may store the key{" "}
          <code className="font-mono text-xs">agentcore_customer_id</code> in{" "}
          <code className="font-mono text-xs">window.localStorage</code> to remember which
          local sample customer you picked across page refreshes. In isolated public demo
          mode (<code className="font-mono text-xs">PUBLIC_DEMO_MODE=true</code>), visitor
          identity relies solely on the signed <code className="font-mono text-xs">HttpOnly</code>{" "}
          session cookie. Access tokens and reviewer secrets are never stored in{" "}
          <code className="font-mono text-xs">localStorage</code> or{" "}
          <code className="font-mono text-xs">sessionStorage</code>.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          4. Managing or Revoking Cookies
        </h2>
        <p>
          Clicking <strong>Sign Out</strong> (or ending your sandbox session) clears the
          session cookie and records its session ID (<code className="font-mono text-xs">sid</code>)
          in the server-side <code className="font-mono text-xs">revoked_sessions</code>{" "}
          table so captured cookies cannot be replayed. You can also clear site cookies at
          any time in browser settings; blocking session cookies will prevent submitting
          CSRF-protected demo requests.
        </p>
      </section>
    </InfoPageShell>
  );
}
