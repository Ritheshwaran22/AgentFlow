import type { Metadata } from "next";
import Link from "next/link";
import { InfoPageShell } from "@/components/InfoPageShell";
import { siteConfig } from "@/lib/siteConfig";

export const metadata: Metadata = {
  title: "About AgentCore",
  description:
    "Engineering purpose, policy architecture, LangGraph + FastMCP workflow design, and intended portfolio demonstration scope of AgentCore.",
};

export default function AboutPage() {
  return (
    <InfoPageShell
      badge="Project Overview"
      title="About AgentCore"
      subtitle="Architectural background, policy design principles, and reliability goals behind the AgentCore customer operations platform."
    >
      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          1. Purpose &amp; Engineering Motivation
        </h2>
        <p>
          AgentCore was engineered to show how autonomous language-model workflows can be
          safely integrated into customer support and back-office financial operations
          without surrendering business rules, security boundaries, or database
          consistency to probabilistic text generation.
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          2. Core Capabilities
        </h2>
        <ul className="list-disc space-y-1.5 pl-5">
          <li>
            <strong>Deterministic Policy Engine:</strong> Evaluates automatic refund limits
            (₹1,500), 7-day post-delivery return windows, customer resource ownership, and
            repeated-refund velocity entirely in typed Python rules.
          </li>
          <li>
            <strong>Stateful LangGraph Orchestration:</strong> Executes six distinct nodes
            (<code className="font-mono text-xs">triage → fetch_context → evaluate_policy → human_approval → execute_action → respond</code>)
            with PostgreSQL-backed durable <code className="font-mono text-xs">interrupt()</code> /{" "}
            <code className="font-mono text-xs">Command(resume=...)</code> checkpoints.
          </li>
          <li>
            <strong>Controlled FastMCP Tool Layer:</strong> Separates read-only lookup tools
            from protected operational tools gated by MCP token authentication, fresh
            server-clock policy re-evaluation, and signed single-use (<code className="font-mono text-xs">jti</code>)
            approval proofs.
          </li>
          <li>
            <strong>Concurrency &amp; Auditability:</strong> Enforces PostgreSQL unique
            constraints, non-blocking checkpointer startup advisory locks, per-thread approval
            serialization locks, and structured workflow traces inspectable in the Operations Dashboard.
          </li>
        </ul>
      </section>

      <section className="space-y-2">
        <h2 className="text-base font-semibold text-slate-900">
          3. Intended Demonstration Use
        </h2>
        <p>
          AgentCore is designed for technical interviews, architecture walkthroughs, and
          public portfolio review. Visitors can submit simulated requests in the{" "}
          <Link href="/workspace" className="font-medium text-slate-900 underline">
            Customer Workspace
          </Link>
          , while the{" "}
          <Link href="/operations" className="font-medium text-slate-900 underline">
            Operations Dashboard
          </Link>{" "}
          enforces authenticated reviewer permissions for approval queues and audit traces.
        </p>
        <p>
          Source repository:{" "}
          <a
            href={siteConfig.githubUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="font-medium text-slate-900 underline"
          >
            {siteConfig.githubUrl}
          </a>
          .
        </p>
      </section>
    </InfoPageShell>
  );
}
