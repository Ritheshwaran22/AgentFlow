"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  CheckCircle2,
  Database,
  GitBranch,
  Lock,
  ShieldAlert,
  ShieldCheck,
  UserCheck,
  Workflow,
  XCircle,
} from "lucide-react";
import { checkHealth } from "@/lib/api";
import { AppFooter } from "./AppFooter";
import { AppHeader } from "./AppHeader";

const WORKFLOW_STEPS = [
  {
    step: "01",
    name: "triage",
    detail:
      "Structured LLM or deterministic parser extracts refund/cancellation intent with strict schema validation (extra fields forbidden).",
  },
  {
    step: "02",
    name: "fetch_context",
    detail:
      "Controlled MCP read tools load verified customer orders, subscriptions, and prior refund history from PostgreSQL.",
  },
  {
    step: "03",
    name: "evaluate_policy",
    detail:
      "Deterministic Python PolicyEngine enforces ₹1,500 cap, 7-day return window, customer ownership, and velocity rules.",
  },
  {
    step: "04",
    name: "human_approval",
    detail:
      "High-value or velocity-flagged operations pause durably at a side-effect-free LangGraph interrupt() checkpoint.",
  },
  {
    step: "05",
    name: "execute_action",
    detail:
      "Protected MCP write tools re-check server time & policy, verify single-use jti proof, and record idempotent DB outcomes.",
  },
  {
    step: "06",
    name: "respond",
    detail:
      "Generates transparent customer explanation and persists correlation IDs, transitions, latency, and audit traces.",
  },
];

const DECISION_RULES = [
  {
    outcome: "ALLOW — Automated",
    tone: "border-emerald-200 bg-emerald-50 text-emerald-900",
    icon: CheckCircle2,
    criteria:
      "Refund ≤ ₹1,500 (or eligible active subscription cancellation), delivered within 7 days, verified customer ownership, normal refund history.",
    behavior:
      "Proceeds immediately through protected MCP write tools without waiting for human review.",
  },
  {
    outcome: "REQUIRE_APPROVAL — Human Review",
    tone: "border-amber-200 bg-amber-50 text-amber-900",
    icon: ShieldAlert,
    criteria:
      "Refund > ₹1,500, immediate cancellation with refund risk, or repeated refund pattern detected in database history.",
    behavior:
      "Pauses at durable LangGraph interrupt() until an authenticated reviewer approves or rejects in Operations Dashboard.",
  },
  {
    outcome: "REJECT — Deterministic Block",
    tone: "border-rose-200 bg-rose-50 text-rose-900",
    icon: XCircle,
    criteria:
      "Order outside 7-day return window, cross-customer ownership mismatch, missing record, invalid amount, or already refunded/cancelled.",
    behavior:
      "Never triggers approval or execution. Returns clear reason codes and plain-language explanation.",
  },
];

const STACK_GROUPS = [
  {
    label: "Backend & Agent Runtime",
    items: [
      "Python 3.10 + FastAPI",
      "LangGraph durable state + PostgresSaver",
      "FastMCP Streamable HTTP & strict Pydantic schemas",
      "Deterministic Python PolicyEngine",
    ],
  },
  {
    label: "Data, Concurrency & Migrations",
    items: [
      "PostgreSQL 18 + SQLAlchemy 2",
      "Alembic versioned migrations (0001–0003)",
      "DB-unique idempotency keys & advisory locks",
      "SQLite fallback preserved for local dev",
    ],
  },
  {
    label: "Frontend & Verification",
    items: [
      "Next.js 15 (App Router) + TypeScript",
      "Tailwind CSS + Lucide icons",
      "Same-origin proxy + HttpOnly CSRF cookies",
      "Pytest (unit/security/PG) + Ruff + Playwright E2E",
    ],
  },
];

export function LandingPage() {
  const [apiHealthy, setApiHealthy] = useState<boolean | null>(null);

  useEffect(() => {
    void checkHealth()
      .then(() => setApiHealthy(true))
      .catch(() => setApiHealthy(false));
  }, []);

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900">
      <AppHeader apiHealthy={apiHealthy} />

      <main id="main-content" className="w-full flex-1">
        {/* Hero */}
        <section className="border-b border-slate-200 bg-white">
          <div className="mx-auto max-w-7xl px-4 py-12 sm:px-6 sm:py-16 lg:px-8 xl:px-10">
            <div className="grid gap-10 lg:grid-cols-12 lg:items-center">
              <div className="space-y-6 lg:col-span-7">
                <div className="inline-flex items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-700">
                  <ShieldCheck className="h-3.5 w-3.5 text-emerald-700" aria-hidden="true" />
                  <span>Portfolio Demo · Simulated Database Execution Only</span>
                </div>

                <h1 className="text-3xl font-semibold tracking-tight text-slate-900 sm:text-4xl lg:text-5xl">
                  Policy-Enforced Customer Operations Agent
                </h1>

                <p className="max-w-2xl text-base leading-relaxed text-slate-600 sm:text-lg">
                  AgentCore separates natural-language support triage from deterministic
                  business policy, durable human approvals, and idempotent tool execution.
                  Language models can interpret a customer request—but never authorize a
                  refund, bypass a return window, or touch another customer&apos;s data.
                </p>

                <div className="flex flex-wrap items-center gap-3 pt-1">
                  <Link
                    href="/workspace"
                    className="inline-flex min-h-[46px] items-center gap-2 rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-slate-800"
                  >
                    <span>Try Live Demo</span>
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </Link>
                  <Link
                    href="/operations"
                    className="inline-flex min-h-[46px] items-center gap-2 rounded-lg border border-slate-300 bg-white px-5 py-2.5 text-sm font-medium text-slate-800 hover:bg-slate-50"
                  >
                    <span>Operations Dashboard</span>
                  </Link>
                  <Link
                    href="/about"
                    className="inline-flex min-h-[46px] items-center px-3 py-2.5 text-sm font-medium text-slate-600 hover:text-slate-900 hover:underline"
                  >
                    Architecture &amp; Scope
                  </Link>
                </div>
              </div>

              <div className="lg:col-span-5">
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-5 sm:p-6">
                  <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
                    Enforcement Guarantees
                  </h2>
                  <ul className="mt-4 space-y-3 text-sm text-slate-700">
                    <li className="flex items-start gap-2.5">
                      <Lock className="mt-0.5 h-4 w-4 shrink-0 text-slate-700" aria-hidden="true" />
                      <span>
                        <strong>Deterministic Authority:</strong> All eligibility limits
                        (₹1,500 auto cap, 7-day window, ownership) run in typed Python.
                      </span>
                    </li>
                    <li className="flex items-start gap-2.5">
                      <GitBranch className="mt-0.5 h-4 w-4 shrink-0 text-slate-700" aria-hidden="true" />
                      <span>
                        <strong>Durable Human Review:</strong> Escalated refunds suspend at{" "}
                        <code className="font-mono text-xs">interrupt()</code> in PostgreSQL
                        until approved by a verified reviewer.
                      </span>
                    </li>
                    <li className="flex items-start gap-2.5">
                      <Database className="mt-0.5 h-4 w-4 shrink-0 text-slate-700" aria-hidden="true" />
                      <span>
                        <strong>SQL-Enforced Idempotency:</strong> Unique operation keys and
                        PostgreSQL advisory locks block duplicate or raced refunds.
                      </span>
                    </li>
                    <li className="flex items-start gap-2.5">
                      <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-slate-700" aria-hidden="true" />
                      <span>
                        <strong>Zero Real Payments:</strong> Operations record simulated
                        database audits only; no real funds are moved.
                      </span>
                    </li>
                  </ul>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Problem vs Solution + Core Features */}
        <section className="mx-auto max-w-7xl px-4 py-12 sm:px-6 lg:px-8 xl:px-10">
          <div className="grid gap-6 lg:grid-cols-3">
            <div className="rounded-xl border border-slate-200 bg-white p-6">
              <h2 className="text-base font-semibold text-slate-900">
                The Problem with Unconstrained AI Support
              </h2>
              <p className="mt-2 text-sm leading-relaxed text-slate-600">
                Direct LLM tool-calling lets prompt injections override refund limits, skip
                return windows, trigger duplicate payouts on network retries, or query another
                customer&apos;s records from untrusted message text.
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-6">
              <h2 className="text-base font-semibold text-slate-900">
                How AgentCore Solves It
              </h2>
              <p className="mt-2 text-sm leading-relaxed text-slate-600">
                Intent extraction produces strictly validated structured JSON only. Server-side
                identities verify ownership, deterministic rules compute the authoritative
                decision, and protected MCP tools verify fresh policy + single-use cryptographic
                approval proofs right before DB writes.
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-6">
              <h2 className="text-base font-semibold text-slate-900">
                Full Audit &amp; Concurrency Safety
              </h2>
              <p className="mt-2 text-sm leading-relaxed text-slate-600">
                Every workflow execution logs node transitions, MCP tool calls, policy reason
                codes, and approval events to PostgreSQL. Concurrent approval races are
                serialized safely across workers without duplicate side effects.
              </p>
            </div>
          </div>
        </section>

        {/* Automated vs Human Approved Operations */}
        <section className="border-y border-slate-200 bg-white">
          <div className="mx-auto max-w-7xl px-4 py-12 sm:px-6 lg:px-8 xl:px-10">
            <div className="max-w-2xl">
              <h2 className="text-2xl font-semibold tracking-tight text-slate-900">
                Automated vs. Human-Approved Operations
              </h2>
              <p className="mt-2 text-sm text-slate-600">
                Every request routes deterministically into one of three non-negotiable policy
                outcomes before any operational tool can execute.
              </p>
            </div>

            <div className="mt-8 grid gap-6 lg:grid-cols-3">
              {DECISION_RULES.map((rule) => {
                const Icon = rule.icon;
                return (
                  <div
                    key={rule.outcome}
                    className="flex flex-col justify-between rounded-xl border border-slate-200 bg-slate-50 p-5"
                  >
                    <div>
                      <div
                        className={`inline-flex items-center gap-2 rounded-lg border px-2.5 py-1 text-xs font-semibold ${rule.tone}`}
                      >
                        <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>{rule.outcome}</span>
                      </div>
                      <h3 className="mt-4 text-sm font-semibold text-slate-900">
                        Policy Criteria
                      </h3>
                      <p className="mt-1 text-sm leading-relaxed text-slate-600">
                        {rule.criteria}
                      </p>
                    </div>
                    <div className="mt-4 border-t border-slate-200 pt-3">
                      <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                        Runtime Behavior
                      </h3>
                      <p className="mt-1 text-sm text-slate-700">{rule.behavior}</p>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        {/* 6-Step LangGraph Workflow */}
        <section className="mx-auto max-w-7xl px-4 py-12 sm:px-6 lg:px-8 xl:px-10">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <h2 className="text-2xl font-semibold tracking-tight text-slate-900">
                Stateful Request Lifecycle
              </h2>
              <p className="mt-1 text-sm text-slate-600">
                Six explicit LangGraph nodes orchestrated with PostgreSQL checkpoint recovery.
              </p>
            </div>
            <div className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600">
              <Workflow className="h-4 w-4" aria-hidden="true" />
              <span>6 nodes · Side-effect-free interrupt gate</span>
            </div>
          </div>

          <ol className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {WORKFLOW_STEPS.map((item) => (
              <li
                key={item.step}
                className="rounded-xl border border-slate-200 bg-white p-5"
              >
                <div className="flex items-center gap-2.5">
                  <span className="inline-flex h-7 w-7 items-center justify-center rounded-md bg-slate-900 font-mono text-xs font-semibold text-white">
                    {item.step}
                  </span>
                  <h3 className="font-mono text-sm font-semibold text-slate-900">
                    {item.name}
                  </h3>
                </div>
                <p className="mt-2.5 text-sm leading-relaxed text-slate-600">
                  {item.detail}
                </p>
              </li>
            ))}
          </ol>
        </section>

        {/* Technology Stack + Demo Guide */}
        <section className="border-t border-slate-200 bg-white">
          <div className="mx-auto max-w-7xl px-4 py-12 sm:px-6 lg:px-8 xl:px-10">
            <h2 className="text-2xl font-semibold tracking-tight text-slate-900">
              Technology Stack &amp; Security Controls
            </h2>

            <div className="mt-6 grid gap-6 lg:grid-cols-3">
              {STACK_GROUPS.map((group) => (
                <div
                  key={group.label}
                  className="rounded-xl border border-slate-200 bg-slate-50 p-5"
                >
                  <h3 className="text-sm font-semibold text-slate-900">{group.label}</h3>
                  <ul className="mt-3 space-y-2 text-sm text-slate-600">
                    {group.items.map((entry) => (
                      <li key={entry} className="flex items-start gap-2">
                        <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-slate-400" />
                        <span>{entry}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>

            {/* Safe Demo Guide */}
            <div className="mt-8 rounded-xl border border-slate-200 bg-slate-50 p-6">
              <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
                <div className="max-w-3xl space-y-2">
                  <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                    <UserCheck className="h-4 w-4 text-slate-700" aria-hidden="true" />
                    <span>How to Test the Demo Safely</span>
                  </div>
                  <p className="text-sm leading-relaxed text-slate-600">
                    Open the <strong>Customer Workspace</strong> to test automated refunds
                    (≤ ₹1,500), approval pauses (&gt; ₹1,500), expired-window rejections
                    (&gt; 7 days), and subscription cancellations using isolated sample records.
                    The <strong>Operations Dashboard</strong> protects approval controls behind
                    server-side reviewer authentication (OIDC/JWT in production, or operator-configured
                    reviewer credentials locally).
                  </p>
                </div>
                <div className="shrink-0">
                  <Link
                    href="/workspace"
                    className="inline-flex min-h-[44px] items-center gap-2 rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-slate-800"
                  >
                    <span>Open Customer Workspace</span>
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </Link>
                </div>
              </div>
            </div>
          </div>
        </section>
      </main>

      <AppFooter />
    </div>
  );
}
