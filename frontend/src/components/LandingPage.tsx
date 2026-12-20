"use client";

import { useEffect, useState } from "react";
import Image from "next/image";
import Link from "next/link";
import {
  AlertTriangle,
  ClipboardList,
  FileText,
  SlidersHorizontal,
  UserCheck,
} from "lucide-react";
import { checkHealth } from "@/lib/api";
import { AppFooter } from "./AppFooter";
import { AppHeader } from "./AppHeader";

type PreviewTab = "workspace" | "operations";

const PREVIEW_TABS: Record<
  PreviewTab,
  {
    label: string;
    src: string;
    alt: string;
  }
> = {
  workspace: {
    label: "Customer Workspace",
    src: "/images/workspace-preview.png",
    alt: "AgentCore Customer Workspace interface showing orders, subscriptions, and request controls",
  },
  operations: {
    label: "Operations Dashboard",
    src: "/images/operations-preview.png",
    alt: "AgentCore Operations Dashboard showing pending review queue, inspector, and audit trail",
  },
};

const FEATURES = [
  {
    title: "Customer Requests",
    description:
      "Submit and track refund or subscription cancellation requests for verified customer accounts.",
    icon: FileText,
  },
  {
    title: "Refund and Cancellation Processing",
    description:
      "Check request amounts, delivery dates, return windows, and active plans against policy rules.",
    icon: SlidersHorizontal,
  },
  {
    title: "Reviewer Approvals",
    description:
      "Hold higher-risk requests in a protected queue until an authorized reviewer approves or declines.",
    icon: UserCheck,
  },
  {
    title: "Operational Audit History",
    description:
      "Record every request outcome, policy check, reviewer decision, and completed action.",
    icon: ClipboardList,
  },
];

const HOW_IT_WORKS_STEPS = [
  {
    step: "01",
    sentence:
      "Customer submits a refund request or subscription cancellation in the workspace.",
  },
  {
    step: "02",
    sentence:
      "The system checks customer ownership, order status, and business policy eligibility.",
  },
  {
    step: "03",
    sentence:
      "Requests requiring manual review pause in the Operations Dashboard for reviewer approval.",
  },
  {
    step: "04",
    sentence:
      "Completed actions and reviewer decisions are recorded in audit history and shown to the customer.",
  },
];

const POLICY_RULES = [
  {
    label: "₹1,500 automatic refund limit",
    detail: "Eligible refund requests up to ₹1,500 are processed automatically.",
  },
  {
    label: "7-day return window",
    detail: "Orders delivered more than 7 days ago are declined by return policy.",
  },
  {
    label: "Higher-risk requests require reviewer approval",
    detail:
      "Refunds above ₹1,500 or repeated recent refund requests require manual approval.",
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

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900">
      <AppHeader apiHealthy={apiHealthy} />

      <main id="main-content" className="w-full flex-1">
        {/* Compact Hero */}
        <section className="border-b border-slate-200 bg-white">
          <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6 lg:px-8 lg:py-12">
            <div className="grid items-center gap-8 lg:grid-cols-12 lg:gap-10">
              <div className="space-y-4 lg:col-span-5">
                <p className="text-sm font-semibold text-blue-700">
                  Customer Operations Management
                </p>

                <h1 className="text-3xl font-semibold tracking-tight text-slate-900 sm:text-4xl">
                  AgentCore
                </h1>

                <p className="text-base leading-relaxed text-slate-600">
                  Process customer refund requests, handle subscription cancellations,
                  and manage reviewer approvals across customer and operations
                  workspaces.
                </p>

                <div className="flex flex-wrap items-center gap-3 pt-2">
                  <Link
                    href="/workspace"
                    className="inline-flex min-h-[44px] items-center justify-center whitespace-nowrap rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-blue-800"
                  >
                    Customer Workspace
                  </Link>
                  <Link
                    href="/operations"
                    className="inline-flex min-h-[44px] items-center justify-center whitespace-nowrap rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-800 transition-colors hover:bg-slate-50"
                  >
                    Operations Dashboard
                  </Link>
                </div>
              </div>

              <div className="lg:col-span-7">
                <div className="overflow-hidden rounded-lg border border-slate-200 bg-slate-50">
                  <div className="flex items-center justify-between border-b border-slate-200 bg-white px-3 py-2">
                    <div
                      role="tablist"
                      aria-label="Product preview"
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
                            className={`min-h-[30px] whitespace-nowrap rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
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
                  </div>

                  <div className="bg-slate-100/70 p-2">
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

        {/* Concise Features (4 items) */}
        <section id="features" className="mx-auto max-w-7xl px-4 py-10 sm:px-6 lg:px-8">
          <h2 className="text-xl font-semibold tracking-tight text-slate-900">
            Features
          </h2>

          <div className="mt-5 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {FEATURES.map((feature) => {
              const Icon = feature.icon;
              return (
                <div
                  key={feature.title}
                  className="rounded-lg border border-slate-200 bg-white p-5"
                >
                  <div className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-slate-200 bg-slate-50 text-blue-700">
                    <Icon className="h-4 w-4" aria-hidden="true" />
                  </div>
                  <h3 className="mt-3.5 text-sm font-semibold text-slate-900">
                    {feature.title}
                  </h3>
                  <p className="mt-1.5 text-sm leading-relaxed text-slate-600">
                    {feature.description}
                  </p>
                </div>
              );
            })}
          </div>
        </section>

        {/* How It Works (4 numbered steps, 1 sentence each) */}
        <section
          id="how-it-works"
          className="border-y border-slate-200 bg-white"
        >
          <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6 lg:px-8">
            <h2 className="text-xl font-semibold tracking-tight text-slate-900">
              How It Works
            </h2>

            <ol className="mt-5 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {HOW_IT_WORKS_STEPS.map((item) => (
                <li
                  key={item.step}
                  className="rounded-lg border border-slate-200 bg-slate-50 p-5"
                >
                  <span className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-blue-200 bg-blue-50 font-mono text-xs font-semibold text-blue-800">
                    {item.step}
                  </span>
                  <p className="mt-3 text-sm leading-relaxed text-slate-700">
                    {item.sentence}
                  </p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* Key Policy Rules + Visible Demo Disclaimer */}
        <section className="mx-auto max-w-7xl space-y-8 px-4 py-10 sm:px-6 lg:px-8">
          <div>
            <h2 className="text-xl font-semibold tracking-tight text-slate-900">
              Policy Rules
            </h2>

            <div className="mt-5 grid grid-cols-1 gap-4 md:grid-cols-3">
              {POLICY_RULES.map((rule) => (
                <div
                  key={rule.label}
                  className="rounded-lg border border-slate-200 bg-white p-5"
                >
                  <h3 className="text-sm font-semibold text-slate-900">
                    {rule.label}
                  </h3>
                  <p className="mt-1.5 text-sm leading-relaxed text-slate-600">
                    {rule.detail}
                  </p>
                </div>
              ))}
            </div>
          </div>

          <div
            role="note"
            aria-label="Demo Disclaimer"
            className="flex items-start gap-3 rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950"
          >
            <AlertTriangle
              className="mt-0.5 h-5 w-5 shrink-0 text-amber-700"
              aria-hidden="true"
            />
            <p className="leading-relaxed">
              <strong className="font-semibold">Demo Disclaimer:</strong> All
              customer records, orders, subscriptions, refunds, and cancellations in
              AgentCore are simulated using isolated sample data. No real payments are
              processed and no real subscriptions are affected.
            </p>
          </div>
        </section>
      </main>

      <AppFooter />
    </div>
  );
}
