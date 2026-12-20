"use client";

import { useEffect, useState } from "react";
import Image from "next/image";
import Link from "next/link";
import {
  ArrowRight,
  CheckCircle2,
  ClipboardList,
  Clock,
  FileText,
  Info,
  SlidersHorizontal,
  UserCheck,
  XCircle,
} from "lucide-react";
import { checkHealth } from "@/lib/api";
import { AppFooter } from "./AppFooter";
import { AppHeader } from "./AppHeader";

type PreviewTab = "workspace" | "operations";

const PREVIEW_TABS: Record<
  PreviewTab,
  {
    label: string;
    caption: string;
    src: string;
    alt: string;
  }
> = {
  workspace: {
    label: "Customer Workspace",
    caption: "Sample customer orders, subscriptions, and request controls",
    src: "/images/workspace-preview.png",
    alt: "AgentCore Customer Workspace displaying sample customer account details, delivered orders, and active subscriptions",
  },
  operations: {
    label: "Operations Dashboard",
    caption: "Protected reviewer queue, request inspector, and operational records",
    src: "/images/operations-preview.png",
    alt: "AgentCore Operations Dashboard showing pending review counts, request inspection, and policy outcomes",
  },
};

const FEATURES = [
  {
    title: "Customer Request Management",
    description:
      "Capture refund and subscription cancellation requests in one organized workspace, confirm customer account ownership, and show clear live status updates.",
    icon: FileText,
  },
  {
    title: "Refund and Cancellation Processing",
    description:
      "Check refund amounts, delivery status, return windows, and active subscription plans against consistent business rules before any update takes effect.",
    icon: SlidersHorizontal,
  },
  {
    title: "Approval and Review Management",
    description:
      "Send high-value or repeat refund requests to an authorized review queue with complete customer context, policy notes, and approve or decline controls.",
    icon: UserCheck,
  },
  {
    title: "Operational History and Audit Records",
    description:
      "Maintain a complete record of every request, policy evaluation, reviewer decision, and completed action so teams can verify outcomes accurately.",
    icon: ClipboardList,
  },
];

const WORKFLOW_STEPS = [
  {
    number: "01",
    title: "Customer submits a request.",
    description:
      "A customer requests a refund or subscription cancellation from their workspace using an order or subscription number.",
  },
  {
    number: "02",
    title: "System checks customer details and eligibility.",
    description:
      "Account ownership, order delivery timing, refund amount, and recent refund history are verified against company policy.",
  },
  {
    number: "03",
    title: "Requests requiring additional review are sent for approval.",
    description:
      "High-value or flagged requests wait safely in the operations queue until an authorized reviewer approves or declines them.",
  },
  {
    number: "04",
    title: "Approved operations are recorded and the customer receives an outcome.",
    description:
      "Every completed action and review decision is saved in operational history, and the customer receives a clear status update.",
  },
];

const POLICY_OUTCOMES = [
  {
    title: "Automatically Processed",
    accentBorder: "border-l-emerald-600",
    badgeTone: "border-emerald-200 bg-emerald-50 text-emerald-800",
    badgeText: "Immediate completion",
    icon: CheckCircle2,
    iconColor: "text-emerald-700",
    description:
      "Eligible refunds up to ₹1,500 within the 7-day return window, along with standard active subscription cancellations, complete immediately and notify the customer.",
  },
  {
    title: "Requires Review",
    accentBorder: "border-l-amber-500",
    badgeTone: "border-amber-200 bg-amber-50 text-amber-800",
    badgeText: "Reviewer sign-off",
    icon: Clock,
    iconColor: "text-amber-700",
    description:
      "Refund requests over ₹1,500, immediate cancellations needing confirmation, or accounts with repeated recent refunds pause until an authorized reviewer decides.",
  },
  {
    title: "Not Eligible",
    accentBorder: "border-l-rose-600",
    badgeTone: "border-rose-200 bg-rose-50 text-rose-800",
    badgeText: "Closed with reason",
    icon: XCircle,
    iconColor: "text-rose-700",
    description:
      "Requests outside the 7-day return window, mismatched customer accounts, invalid amounts, or already completed items do not proceed and return a clear explanation.",
  },
];

export function LandingPage() {
  const [apiHealthy, setApiHealthy] = useState<boolean | null>(null);
  const [activePreview, setActivePreview] = useState<PreviewTab>("workspace");

  useEffect(() => {
    void checkHealth()
      .then(() => setApiHealthy(true))
      .catch(() => setApiHealthy(false));
  }, []);

  const currentPreview = PREVIEW_TABS[activePreview];

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900">
      <AppHeader apiHealthy={apiHealthy} />

      <main id="main-content" className="w-full flex-1">
        {/* Hero Section */}
        <section className="border-b border-slate-200 bg-white">
          <div className="mx-auto max-w-7xl px-4 pb-14 pt-12 sm:px-6 lg:px-8 lg:pb-20 lg:pt-16">
            <div className="grid items-center gap-10 lg:grid-cols-12 lg:gap-10 xl:gap-12">
              <div className="space-y-6 lg:col-span-6">
                <p className="text-xs font-semibold uppercase tracking-wider text-blue-700">
                  Customer Operations Management System
                </p>

                <h1 className="text-3xl font-semibold tracking-tight text-slate-900 sm:text-4xl lg:text-[2.5rem] lg:leading-[1.12]">
                  Customer Operations, Managed with Confidence.
                </h1>

                <p className="max-w-xl text-base leading-relaxed text-slate-600 sm:text-[17px]">
                  Manage customer requests, process eligible refunds, handle subscription
                  cancellations and review important operations through one structured
                  workspace.
                </p>

                <div className="flex flex-wrap items-center gap-3 pt-1">
                  <Link
                    href="/workspace"
                    className="inline-flex min-h-[46px] items-center gap-2 whitespace-nowrap rounded-lg bg-blue-700 px-5 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-blue-800 active:translate-y-px"
                  >
                    <span>Explore Customer Workspace</span>
                    <ArrowRight className="h-4 w-4 shrink-0" aria-hidden="true" />
                  </Link>
                  <Link
                    href="/operations"
                    className="inline-flex min-h-[46px] items-center whitespace-nowrap rounded-lg border border-slate-300 bg-white px-5 py-2.5 text-sm font-semibold text-slate-800 transition-colors hover:bg-slate-50 active:translate-y-px"
                  >
                    <span>View Operations Dashboard</span>
                  </Link>
                </div>
              </div>

              <div className="lg:col-span-6">
                <div className="overflow-hidden rounded-lg border border-slate-200 bg-slate-50 shadow-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-white px-4 py-2.5">
                    <div
                      role="tablist"
                      aria-label="Product interface preview"
                      className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 p-0.5"
                    >
                      {(Object.keys(PREVIEW_TABS) as PreviewTab[]).map((tabKey) => {
                        const selected = activePreview === tabKey;
                        return (
                          <button
                            key={tabKey}
                            type="button"
                            role="tab"
                            aria-selected={selected}
                            onClick={() => setActivePreview(tabKey)}
                            className={`min-h-[32px] whitespace-nowrap rounded-md px-3 py-1 text-xs font-medium transition-colors ${
                              selected
                                ? "bg-blue-700 text-white"
                                : "text-slate-600 hover:text-slate-900"
                            }`}
                          >
                            {PREVIEW_TABS[tabKey].label}
                          </button>
                        );
                      })}
                    </div>
                    <p className="text-xs text-slate-500">
                      {currentPreview.caption}
                    </p>
                  </div>

                  <div className="bg-slate-100/70 p-2 sm:p-3">
                    {(Object.keys(PREVIEW_TABS) as PreviewTab[]).map((tabKey) => {
                      const item = PREVIEW_TABS[tabKey];
                      const selected = activePreview === tabKey;
                      return (
                        <Image
                          key={tabKey}
                          src={item.src}
                          alt={item.alt}
                          width={1440}
                          height={860}
                          priority
                          className={`h-auto w-full rounded-md border border-slate-200 bg-white object-cover ${
                            selected ? "block" : "hidden"
                          }`}
                        />
                      );
                    })}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Features Section */}
        <section id="features" className="bg-slate-50 py-16 lg:py-20">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
            <div className="max-w-2xl">
              <h2 className="text-2xl font-semibold tracking-tight text-slate-900 sm:text-3xl">
                Built for dependable support operations
              </h2>
              <p className="mt-2.5 text-base leading-relaxed text-slate-600">
                Handle customer requests consistently across order refunds, plan
                cancellations, reviewer sign-off, and permanent record keeping.
              </p>
            </div>

            <div className="mt-10 grid grid-cols-1 gap-px overflow-hidden rounded-lg border border-slate-200 bg-slate-200 md:grid-cols-2">
              {FEATURES.map((feature) => {
                const Icon = feature.icon;
                return (
                  <div
                    key={feature.title}
                    className="flex flex-col justify-between bg-white p-6 sm:p-8"
                  >
                    <div>
                      <div className="inline-flex h-10 w-10 items-center justify-center rounded-lg border border-slate-200 bg-blue-50 text-blue-700">
                        <Icon className="h-5 w-5" aria-hidden="true" />
                      </div>
                      <h3 className="mt-4 text-lg font-semibold text-slate-900">
                        {feature.title}
                      </h3>
                      <p className="mt-2 text-sm leading-relaxed text-slate-600">
                        {feature.description}
                      </p>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        {/* How It Works Section */}
        <section
          id="how-it-works"
          className="border-y border-slate-200 bg-white py-16 lg:py-20"
        >
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
            <div className="max-w-2xl">
              <h2 className="text-2xl font-semibold tracking-tight text-slate-900 sm:text-3xl">
                How it works
              </h2>
              <p className="mt-2.5 text-base leading-relaxed text-slate-600">
                Every request moves through four clear stages so customers know what to
                expect and operations teams stay in control.
              </p>
            </div>

            <ol className="mt-10 grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-4">
              {WORKFLOW_STEPS.map((item, index) => (
                <li
                  key={item.number}
                  className="relative flex flex-col rounded-lg border border-slate-200 bg-slate-50/70 p-6"
                >
                  <div className="flex items-center gap-3">
                    <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-blue-200 bg-blue-50 font-mono text-xs font-semibold text-blue-800">
                      {item.number}
                    </span>
                    {index < WORKFLOW_STEPS.length - 1 && (
                      <div
                        className="hidden h-px flex-1 bg-slate-200 lg:block"
                        aria-hidden="true"
                      />
                    )}
                  </div>
                  <h3 className="mt-4 text-base font-semibold leading-snug text-slate-900">
                    {item.title}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-slate-600">
                    {item.description}
                  </p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* Policy and Decision Handling Section */}
        <section className="bg-slate-50 py-16 lg:py-20">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
            <div className="grid grid-cols-1 gap-10 lg:grid-cols-12 lg:items-start lg:gap-12">
              <div className="space-y-6 lg:col-span-5">
                <div>
                  <h2 className="text-2xl font-semibold tracking-tight text-slate-900 sm:text-3xl">
                    Clear rules for every decision
                  </h2>
                  <p className="mt-2.5 text-base leading-relaxed text-slate-600">
                    Requests are checked against straightforward threshold and
                    eligibility rules so routine cases resolve quickly while higher-risk
                    cases receive review.
                  </p>
                </div>

                <dl className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white">
                  <div className="p-5">
                    <dt className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                      Automatic Refund Limit
                    </dt>
                    <dd className="mt-1 font-mono text-lg font-semibold tabular-nums text-slate-900">
                      Up to ₹1,500
                    </dd>
                    <dd className="mt-1 text-sm text-slate-600">
                      Eligible requests up to ₹1,500 proceed automatically. Higher amounts
                      wait for operations reviewer approval.
                    </dd>
                  </div>
                  <div className="p-5">
                    <dt className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                      Return Eligibility Window
                    </dt>
                    <dd className="mt-1 font-mono text-lg font-semibold tabular-nums text-slate-900">
                      7 Days from Delivery
                    </dd>
                    <dd className="mt-1 text-sm text-slate-600">
                      Orders delivered within the past 7 days qualify for return-window
                      consideration. Older orders are marked not eligible.
                    </dd>
                  </div>
                  <div className="p-5">
                    <dt className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                      Account &amp; Frequency Checks
                    </dt>
                    <dd className="mt-1 text-sm text-slate-600">
                      Every submission verifies customer account ownership, active plan
                      or order status, and repeated recent refund patterns.
                    </dd>
                  </div>
                </dl>
              </div>

              <div className="space-y-4 lg:col-span-7">
                {POLICY_OUTCOMES.map((outcome) => {
                  const Icon = outcome.icon;
                  return (
                    <div
                      key={outcome.title}
                      className={`rounded-lg border border-slate-200 border-l-4 bg-white p-6 ${outcome.accentBorder}`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2.5">
                          <Icon
                            className={`h-5 w-5 shrink-0 ${outcome.iconColor}`}
                            aria-hidden="true"
                          />
                          <h3 className="text-base font-semibold text-slate-900">
                            {outcome.title}
                          </h3>
                        </div>
                        <span
                          className={`inline-flex items-center rounded-md border px-2.5 py-0.5 text-xs font-medium ${outcome.badgeTone}`}
                        >
                          {outcome.badgeText}
                        </span>
                      </div>
                      <p className="mt-3 text-sm leading-relaxed text-slate-600">
                        {outcome.description}
                      </p>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        </section>

        {/* Demo Section */}
        <section className="border-t border-slate-200 bg-white py-16 lg:py-20">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-6 sm:p-10">
              <div className="flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
                <div className="max-w-2xl space-y-4">
                  <h2 className="text-2xl font-semibold tracking-tight text-slate-900 sm:text-3xl">
                    Explore the AgentCore Demo
                  </h2>
                  <p className="text-base leading-relaxed text-slate-600">
                    Try customer request submission, refund eligibility checks,
                    cancellation requests and reviewer approvals using isolated sample
                    records.
                  </p>
                  <div className="flex items-start gap-2.5 rounded-lg border border-slate-200 bg-white p-4 text-xs leading-relaxed text-slate-600">
                    <Info
                      className="mt-0.5 h-4 w-4 shrink-0 text-blue-700"
                      aria-hidden="true"
                    />
                    <p>
                      <strong className="font-semibold text-slate-900">
                        Simulated environment:
                      </strong>{" "}
                      All operations are simulated using isolated sample accounts and
                      records. No real money is transferred, no real payments are
                      processed, and no external billing system is affected.
                    </p>
                  </div>
                </div>

                <div className="shrink-0">
                  <Link
                    href="/workspace"
                    className="inline-flex min-h-[46px] items-center gap-2 whitespace-nowrap rounded-lg bg-blue-700 px-6 py-3 text-sm font-semibold text-white transition-colors hover:bg-blue-800 active:translate-y-px"
                  >
                    <span>Try the Live Demo</span>
                    <ArrowRight className="h-4 w-4 shrink-0" aria-hidden="true" />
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
