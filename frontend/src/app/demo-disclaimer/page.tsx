import type { Metadata } from "next";
import Link from "next/link";
import { AlertTriangle } from "lucide-react";
import { InfoPageShell } from "@/components/InfoPageShell";

export const metadata: Metadata = {
  title: "Demo Disclaimer | AgentCore",
  description:
    "Notice explaining that AgentCore runs with sample demo data and simulated in-database refunds and subscription cancellations.",
};

export default function DemoDisclaimerPage() {
  return (
    <InfoPageShell
      badge="Portfolio Notice"
      title="Demo Disclaimer"
      subtitle="Important notice regarding simulated transactions, synthetic records, and operational boundaries in AgentCore."
    >
      <div className="flex items-start gap-3 rounded-lg border border-amber-200 bg-amber-50 p-4 text-amber-950">
        <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-700" aria-hidden="true" />
        <p className="text-sm leading-relaxed">
          <strong>Simulation Only:</strong> AgentCore is a portfolio demonstration
          application. No real financial transaction, refund, chargeback, or merchant
          subscription cancellation occurs anywhere in this system.
        </p>
      </div>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          1. Sample &amp; Isolated Demo Data
        </h2>
        <p>
          All customers, order numbers, purchase amounts, delivery timestamps, and
          subscription plans displayed in the Customer Workspace are synthetic sample
          records created for demonstrating deterministic business rules. Do not enter real
          customer names, addresses, credit card details, or confidential support inquiries.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          2. Simulated Refunds &amp; Cancellations
        </h2>
        <p>
          When an operation passes the deterministic <code className="font-mono text-xs">PolicyEngine</code>{" "}
          (and reviewer approval where required), <code className="font-mono text-xs">SimulatedExecutionService</code>{" "}
          updates internal PostgreSQL tables (<code className="font-mono text-xs">refund_records</code>,{" "}
          <code className="font-mono text-xs">orders</code>, <code className="font-mono text-xs">subscriptions</code>,
          and <code className="font-mono text-xs">action_executions</code>) marked{" "}
          <code className="font-mono text-xs">simulated: true</code>.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          3. No External Payment Infrastructure
        </h2>
        <p>
          AgentCore is not connected to Stripe, Razorpay, PayPal, bank settlement rails,
          tax ledgers, or live SaaS billing APIs. Outputs from this demo must never be
          interpreted as real financial settlements or legally binding customer-service
          confirmations.
        </p>
      </section>

      <div className="pt-2">
        <Link
          href="/workspace"
          className="inline-flex min-h-[42px] items-center rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
        >
          Proceed to Customer Workspace Demo
        </Link>
      </div>
    </InfoPageShell>
  );
}
