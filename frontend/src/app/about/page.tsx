import type { Metadata } from "next";
import Link from "next/link";
import { InfoPageShell } from "@/components/InfoPageShell";
import { siteConfig } from "@/lib/siteConfig";

export const metadata: Metadata = {
  title: "About AgentCore | Customer Operations Management System",
  description:
    "Overview of AgentCore capabilities, operational controls, approval workflows, and live demonstration scope.",
};

export default function AboutPage() {
  return (
    <InfoPageShell
      badge="Product Overview"
      title="About AgentCore"
      subtitle="A structured Customer Operations Management System for handling refunds, subscription cancellations, reviewer approvals, and operational audit records."
    >
      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          1. Purpose
        </h2>
        <p>
          AgentCore is built to help operations and support teams manage high-volume
          post-purchase requests consistently. Every refund and subscription cancellation
          follows defined business rules, verifies customer ownership before processing,
          and routes exceptions through human review with a complete operational trail.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          2. Core Capabilities
        </h2>
        <ul className="list-disc space-y-2 pl-5">
          <li>
            <strong>Customer Request Management:</strong> Collects refund and
            cancellation requests against verified customer orders and subscriptions,
            keeping live status visible from submission through completion.
          </li>
          <li>
            <strong>Refund and Cancellation Processing:</strong> Checks automatic refund
            limits (up to ₹1,500), 7-day return windows, order delivery status, and
            account ownership rules before any record is updated.
          </li>
          <li>
            <strong>Approval and Review Management:</strong> Routes high-value or repeat
            requests to an authorized Operations Dashboard queue where reviewers inspect
            full context and approve or decline before execution.
          </li>
          <li>
            <strong>Operational History and Audit Records:</strong> Preserves request
            timelines, approval notes, reviewer identities, and action logs so every
            customer outcome can be verified at any time.
          </li>
        </ul>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          3. Demonstration Scope
        </h2>
        <p>
          You can submit requests and track live outcomes in the{" "}
          <Link href="/workspace" className="font-medium text-blue-700 underline">
            Customer Workspace
          </Link>
          , or review approval controls and operational history in the{" "}
          <Link href="/operations" className="font-medium text-blue-700 underline">
            Operations Dashboard
          </Link>
          . All records and transactions in this environment are simulated for evaluation;
          see the{" "}
          <Link href="/demo-disclaimer" className="font-medium text-blue-700 underline">
            Demo Disclaimer
          </Link>{" "}
          for complete details.
        </p>
        <p>
          Source repository:{" "}
          <a
            href={siteConfig.githubUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="font-medium text-blue-700 underline"
          >
            {siteConfig.githubUrl}
          </a>
          .
        </p>
      </section>
    </InfoPageShell>
  );
}
