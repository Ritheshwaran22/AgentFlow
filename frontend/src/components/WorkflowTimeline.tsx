import {
  CheckCircle2,
  Clock,
  MinusCircle,
  XCircle,
} from "lucide-react";
import type { AgentRunResponse } from "@/lib/types";

type StepState = "completed" | "pending" | "failed" | "skipped";

interface TimelineStep {
  number: number;
  title: string;
  state: StepState;
  detail: string;
}

function deriveTimeline(
  run: AgentRunResponse,
  technicalDetails: boolean
): TimelineStep[] {
  const intent = run.extracted_intent;
  const hasContext = run.retrieved_context !== null;
  const decision = run.policy_decision;
  const needsApproval = decision?.outcome === "REQUIRE_APPROVAL";
  const rejectedByPolicy = decision?.outcome === "REJECT";
  const exec = run.execution_result;

  // 1. Request received
  const step1: TimelineStep = {
    number: 1,
    title: "Request received",
    state: "completed",
    detail: run.thread_id
      ? technicalDetails
        ? `Thread ${run.thread_id} recorded for customer ${run.customer_id}.`
        : `Request ${run.thread_id} received.`
      : "Request submitted.",
  };

  // 2. Request categorized / Intent identified
  let step2: TimelineStep;
  if (run.intent_valid && intent) {
    const targets = [
      intent.order_number ? `order ${intent.order_number}` : null,
      intent.subscription_number ? `subscription ${intent.subscription_number}` : null,
      intent.refund_amount ? `amount ₹${intent.refund_amount}` : null,
    ]
      .filter(Boolean)
      .join(", ");
    step2 = {
      number: 2,
      title: technicalDetails ? "Intent identified" : "Request categorized",
      state: "completed",
      detail: technicalDetails
        ? `${intent.intent_type.replace(/_/g, " ")}${targets ? ` (${targets})` : ""} via ${run.extraction_source ?? "triage"}.`
        : `${intent.intent_type.replace(/_/g, " ")}${targets ? ` (${targets})` : ""}.`,
    };
  } else {
    step2 = {
      number: 2,
      title: technicalDetails ? "Intent identified" : "Request categorized",
      state: "failed",
      detail:
        intent?.safety_note ??
        "Request could not be matched to a supported refund or cancellation action.",
    };
  }

  // 3. Account records verified / Customer context retrieved
  let step3: TimelineStep;
  if (!run.intent_valid) {
    step3 = {
      number: 3,
      title: technicalDetails
        ? "Customer context retrieved"
        : "Account records verified",
      state: "skipped",
      detail: technicalDetails
        ? "Skipped after triage rejected or failed to parse the request."
        : "Skipped because the request details were incomplete.",
    };
  } else if (hasContext || decision) {
    const ctx = run.retrieved_context ?? {};
    if (!hasContext) {
      step3 = {
        number: 3,
        title: technicalDetails
          ? "Customer context retrieved"
          : "Account records verified",
        state: "completed",
        detail: technicalDetails
          ? "Retrieved via MCP read tools prior to policy evaluation."
          : "Account, order/subscription, and refund history checked.",
      };
    } else {
      const hasOrder = Boolean(ctx.order);
      const hasSub = Boolean(ctx.subscription);
      const priorCount = Array.isArray(ctx.prior_refund_timestamps)
        ? ctx.prior_refund_timestamps.length
        : 0;
      const summary = [
        ctx.customer ? "customer verified" : "customer missing",
        hasOrder ? "order loaded" : null,
        hasSub ? "subscription loaded" : null,
        `${priorCount} recent refund(s)`,
      ]
        .filter(Boolean)
        .join(" · ");
      step3 = {
        number: 3,
        title: technicalDetails
          ? "Customer context retrieved"
          : "Account records verified",
        state: "completed",
        detail: technicalDetails
          ? `Retrieved via MCP read tools: ${summary}.`
          : `Account records checked: ${summary}.`,
      };
    }
  } else {
    step3 = {
      number: 3,
      title: technicalDetails
        ? "Customer context retrieved"
        : "Account records verified",
      state: "failed",
      detail: "Account records could not be retrieved.",
    };
  }

  // 4. Policy evaluated
  let step4: TimelineStep;
  if (!run.intent_valid || !decision) {
    step4 = {
      number: 4,
      title: "Policy evaluated",
      state: "skipped",
      detail: "Not evaluated because account verification did not complete.",
    };
  } else {
    step4 = {
      number: 4,
      title: "Policy evaluated",
      state: rejectedByPolicy ? "failed" : "completed",
      detail: technicalDetails
        ? `${decision.outcome} (${decision.reason_codes.join(", ")}): ${decision.explanation}`
        : decision.explanation,
    };
  }

  // 5. Approval check
  let step5: TimelineStep;
  if (!decision || !needsApproval) {
    step5 = {
      number: 5,
      title: technicalDetails ? "Human approval" : "Approval check",
      state: "skipped",
      detail: rejectedByPolicy
        ? technicalDetails
          ? "Not applicable — rejected deterministically by policy."
          : "Not required — request did not meet eligibility rules."
        : decision?.outcome === "ALLOW"
          ? technicalDetails
            ? "Not required — satisfied automatic policy thresholds."
            : "Not required — eligible for automatic processing."
          : "Not applicable.",
    };
  } else if (run.approval_status === "pending" || run.status === "awaiting_approval") {
    step5 = {
      number: 5,
      title: technicalDetails ? "Human approval required" : "Approval required",
      state: "pending",
      detail: technicalDetails
        ? "Paused at durable LangGraph interrupt awaiting an authorized reviewer."
        : "Waiting for an authorized reviewer to approve this request.",
    };
  } else if (run.approval_status === "approved") {
    step5 = {
      number: 5,
      title: technicalDetails ? "Human approval granted" : "Approval granted",
      state: "completed",
      detail: `Approved by ${run.approval_reviewer ?? "authorized reviewer"}${run.approval_notes ? ` — "${run.approval_notes}"` : ""}.`,
    };
  } else {
    step5 = {
      number: 5,
      title: technicalDetails ? "Human approval declined" : "Approval declined",
      state: "failed",
      detail: `Declined by ${run.approval_reviewer ?? "reviewer"}${run.approval_notes ? ` — "${run.approval_notes}"` : ""}.`,
    };
  }

  // 6. Action processed / Operation executed
  let step6: TimelineStep;
  if (exec) {
    const ok = exec.overall_status === "succeeded";
    const msgs = exec.outcomes.map((o) => o.message).filter(Boolean).join(" ");
    step6 = {
      number: 6,
      title: technicalDetails ? "Operation executed" : "Action processed",
      state: ok ? "completed" : "failed",
      detail:
        msgs ||
        exec.error ||
        `Processing status: ${exec.overall_status}.`,
    };
  } else if (run.status === "awaiting_approval") {
    step6 = {
      number: 6,
      title: technicalDetails ? "Operation executed" : "Action processed",
      state: "pending",
      detail: technicalDetails
        ? "Blocked until human reviewer approves the request."
        : "Waiting for reviewer approval before processing.",
    };
  } else {
    step6 = {
      number: 6,
      title: technicalDetails ? "Operation executed" : "Action processed",
      state: "skipped",
      detail: technicalDetails
        ? "No mutating operation was executed."
        : "No order or subscription changes were made.",
    };
  }

  // 7. Status updated / Response generated
  const step7: TimelineStep = run.final_response
    ? {
        number: 7,
        title: technicalDetails ? "Response generated" : "Confirmation ready",
        state: "completed",
        detail: run.final_response,
      }
    : {
        number: 7,
        title: technicalDetails ? "Response generated" : "Confirmation ready",
        state: "pending",
        detail: technicalDetails
          ? "Waiting for workflow completion after human review."
          : "Waiting for reviewer decision.",
      };

  return [step1, step2, step3, step4, step5, step6, step7];
}

function StepIcon({ state }: { state: StepState }) {
  if (state === "completed") {
    return (
      <CheckCircle2
        className="h-4 w-4 shrink-0 text-emerald-700"
        aria-hidden="true"
      />
    );
  }
  if (state === "pending") {
    return (
      <Clock className="h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />
    );
  }
  if (state === "failed") {
    return (
      <XCircle className="h-4 w-4 shrink-0 text-rose-600" aria-hidden="true" />
    );
  }
  return (
    <MinusCircle
      className="h-4 w-4 shrink-0 text-slate-400"
      aria-hidden="true"
    />
  );
}

export function WorkflowTimeline({
  run,
  technicalDetails = false,
}: {
  run: AgentRunResponse;
  technicalDetails?: boolean;
}) {
  const steps = deriveTimeline(run, technicalDetails);

  return (
    <ol
      className="space-y-3"
      aria-label={
        technicalDetails
          ? "Agent execution timeline"
          : "Request processing timeline"
      }
    >
      {steps.map((step) => (
        <li
          key={step.number}
          className="flex items-start gap-3.5 rounded-lg border border-slate-200 bg-slate-50/60 p-3.5"
        >
          <div className="mt-0.5 flex items-center gap-2">
            <span className="inline-flex h-6 w-6 items-center justify-center rounded-full border border-slate-300 bg-white font-mono text-xs font-semibold text-slate-700">
              {step.number}
            </span>
            <StepIcon state={step.state} />
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm font-semibold text-slate-900">{step.title}</p>
              <span className="text-xs font-medium uppercase tracking-wide text-slate-500">
                {step.state}
              </span>
            </div>
            <p className="mt-1 break-words text-sm leading-relaxed text-slate-600">
              {step.detail}
            </p>
          </div>
        </li>
      ))}
    </ol>
  );
}
