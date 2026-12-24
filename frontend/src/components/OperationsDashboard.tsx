"use client";

import { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  LogOut,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import {
  ApiError,
  checkHealth,
  getLatestEvaluationReport,
  getSessionStatus,
  getWorkflowTrace,
  listAllThreads,
  listExecutionAudit,
  loginReviewerSession,
  logoutReviewerSession,
  restoreOperationsDemoData,
  submitApprovalDecision,
} from "@/lib/api";
import { formatMoney, formatTimestamp } from "@/lib/format";
import type {
  AgentRunResponse,
  EvaluationReportResponse,
  ExecutionAuditRead,
  ReviewerIdentityRead,
  WorkflowTraceRead,
} from "@/lib/types";
import { AppFooter } from "./AppFooter";
import { AppHeader } from "./AppHeader";
import { StatusBadge } from "./StatusBadge";
import { WorkflowTimeline } from "./WorkflowTimeline";

type OpsTab = "queue" | "threads" | "audit" | "evaluation";

export function OperationsDashboard() {
  const [apiHealthy, setApiHealthy] = useState<boolean | null>(null);
  const [tokenInput, setTokenInput] = useState<string>("");
  const [showToken, setShowToken] = useState<boolean>(false);
  const [reviewer, setReviewer] = useState<ReviewerIdentityRead | null>(null);
  const [publicDemoMode, setPublicDemoMode] = useState<boolean>(false);
  const [restoringDemo, setRestoringDemo] = useState<boolean>(false);
  const [authLoading, setAuthLoading] = useState<boolean>(false);

  const [activeTab, setActiveTab] = useState<OpsTab>("queue");
  const [pendingThreads, setPendingThreads] = useState<AgentRunResponse[]>([]);
  const [allThreads, setAllThreads] = useState<AgentRunResponse[]>([]);
  const [auditRows, setAuditRows] = useState<ExecutionAuditRead[]>([]);
  const [selectedThread, setSelectedThread] = useState<AgentRunResponse | null>(
    null
  );
  const [selectedTrace, setSelectedTrace] = useState<WorkflowTraceRead | null>(
    null
  );
  const [loadingTrace, setLoadingTrace] = useState<boolean>(false);
  const [evalReport, setEvalReport] = useState<EvaluationReportResponse | null>(
    null
  );

  const [reviewNotes, setReviewNotes] = useState<string>("");
  const [loadingData, setLoadingData] = useState<boolean>(false);
  const [submittingDecision, setSubmittingDecision] = useState<boolean>(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [statusBanner, setStatusBanner] = useState<string | null>(null);

  const loadDashboardData = useCallback(async () => {
    setLoadingData(true);
    setErrorBanner(null);
    try {
      const [pending, all, executions, latestEval] = await Promise.all([
        listAllThreads("awaiting_approval"),
        listAllThreads(),
        listExecutionAudit(),
        getLatestEvaluationReport(),
      ]);
      setPendingThreads(pending);
      setAllThreads(all);
      setAuditRows(executions);
      setEvalReport(latestEval);

      setSelectedThread((prev) => {
        if (prev) {
          return (
            pending.find((t) => t.thread_id === prev.thread_id) ??
            all.find((t) => t.thread_id === prev.thread_id) ??
            pending[0] ??
            all[0] ??
            null
          );
        }
        return pending[0] ?? all[0] ?? null;
      });
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        setReviewer(null);
        setSelectedTrace(null);
        setErrorBanner(
          `Reviewer session expired or unauthorized (HTTP ${err.status}). Please sign in again.`
        );
        return;
      }
      setErrorBanner(
        err instanceof ApiError
          ? err.detail
          : "Failed to load operations queue and audit trail."
      );
    } finally {
      setLoadingData(false);
    }
  }, []);

  useEffect(() => {
    void checkHealth()
      .then(() => setApiHealthy(true))
      .catch(() => setApiHealthy(false));

    void getSessionStatus()
      .then((session) => {
        setPublicDemoMode(Boolean(session.public_demo_mode));
        if (session.reviewer?.authenticated) {
          setReviewer({
            reviewer_id: session.reviewer.reviewer_id,
            role: session.reviewer.role,
          });
          void loadDashboardData();
        }
      })
      .catch(() => {
        // Unauthenticated until signed in
      });
  }, [loadDashboardData]);

  useEffect(() => {
    if (!reviewer || !selectedThread?.thread_id) {
      setSelectedTrace(null);
      return;
    }
    let cancelled = false;
    setLoadingTrace(true);
    void getWorkflowTrace(selectedThread.thread_id)
      .then((trace) => {
        if (!cancelled) setSelectedTrace(trace);
      })
      .catch(() => {
        if (!cancelled) setSelectedTrace(null);
      })
      .finally(() => {
        if (!cancelled) setLoadingTrace(false);
      });
    return () => {
      cancelled = true;
    };
  }, [reviewer, selectedThread?.thread_id]);

  const handleLoginSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = tokenInput.trim();
    if (!cleaned) {
      setErrorBanner("Enter your backend-configured reviewer token.");
      return;
    }
    setAuthLoading(true);
    setErrorBanner(null);
    try {
      const res = await loginReviewerSession(cleaned);
      setTokenInput("");
      if (res.reviewer_id && (res.role === "reviewer" || res.role === "admin")) {
        setReviewer({ reviewer_id: res.reviewer_id, role: res.role });
        await loadDashboardData();
      }
    } catch (err) {
      setReviewer(null);
      setErrorBanner(
        err instanceof ApiError
          ? err.detail
          : "Failed to verify reviewer credentials."
      );
    } finally {
      setAuthLoading(false);
    }
  };

  const handleSignOut = async () => {
    try {
      await logoutReviewerSession();
    } catch {
      // Clear local UI state regardless of server cookie expiry
    }
    setReviewer(null);
    setPendingThreads([]);
    setAllThreads([]);
    setAuditRows([]);
    setSelectedThread(null);
    setSelectedTrace(null);
    setStatusBanner(null);
    setErrorBanner(null);
  };

  const handleDecision = async (approved: boolean) => {
    if (!selectedThread || !reviewer) return;
    setErrorBanner(null);
    setStatusBanner(null);
    setSubmittingDecision(true);
    try {
      const updated = await submitApprovalDecision(selectedThread.thread_id, {
        approved,
        notes: reviewNotes.trim() || undefined,
      });
      setReviewNotes("");
      setSelectedThread(updated);
      setStatusBanner(
        approved
          ? `Approved thread ${updated.thread_id}; execution status: ${updated.execution_result?.overall_status ?? "completed"}.`
          : `Rejected thread ${updated.thread_id}; no operation was executed.`
      );
      await loadDashboardData();
      setSelectedThread(updated);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setReviewer(null);
      }
      setErrorBanner(
        err instanceof ApiError
          ? err.detail
          : "Failed to submit reviewer decision."
      );
    } finally {
      setSubmittingDecision(false);
    }
  };

  const handleRestoreDemo = async () => {
    if (!reviewer) return;
    setErrorBanner(null);
    setStatusBanner(null);
    setRestoringDemo(true);
    try {
      await restoreOperationsDemoData();
      await loadDashboardData();
      setStatusBanner("Sample approval queue and operational audit records restored.");
    } catch (err) {
      setErrorBanner(
        err instanceof ApiError
          ? err.detail
          : "Failed to restore baseline sample records."
      );
    } finally {
      setRestoringDemo(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900">
      <AppHeader apiHealthy={apiHealthy} />

      <main id="main-content" className="w-full flex-1 px-4 py-6 sm:px-6 lg:px-8 xl:px-10">
        {errorBanner && (
          <div
            role="alert"
            className="mb-5 flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900"
          >
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{errorBanner}</span>
          </div>
        )}

        {statusBanner && (
          <div
            role="status"
            className="mb-5 flex items-start gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900"
          >
            <CheckCircle2
              className="mt-0.5 h-4 w-4 shrink-0"
              aria-hidden="true"
            />
            <span>{statusBanner}</span>
          </div>
        )}

        {!reviewer ? (
          <section className="mx-auto max-w-md rounded-xl border border-slate-200 bg-white p-6">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-slate-200 bg-slate-100 text-slate-800">
                <KeyRound className="h-5 w-5" aria-hidden="true" />
              </div>
              <div>
                <h1 className="text-lg font-semibold text-slate-900">
                  Reviewer Sign-In
                </h1>
                <p className="text-xs text-slate-500">
                  Sign in to review pending approvals and operational audit records
                </p>
              </div>
            </div>

            <form
              onSubmit={(e) => void handleLoginSubmit(e)}
              className="mt-5 space-y-4"
            >
              <div>
                <label
                  htmlFor="reviewer-token-input"
                  className="block text-xs font-medium text-slate-700"
                >
                  Reviewer access token
                </label>
                <div className="mt-1 flex gap-2">
                  <input
                    id="reviewer-token-input"
                    name="reviewer_token"
                    type={showToken ? "text" : "password"}
                    required
                    autoComplete="current-password"
                    value={tokenInput}
                    onChange={(e) => setTokenInput(e.target.value)}
                    placeholder="Enter reviewer access token"
                    className="block w-full min-h-[42px] flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900"
                  />
                  <button
                    type="button"
                    aria-pressed={showToken}
                    aria-label={showToken ? "Hide token" : "Show token"}
                    onClick={() => setShowToken((v) => !v)}
                    className="inline-flex min-h-[42px] items-center justify-center rounded-lg border border-slate-300 bg-white px-3 text-slate-600 hover:bg-slate-50"
                  >
                    {showToken ? (
                      <EyeOff className="h-4 w-4" aria-hidden="true" />
                    ) : (
                      <Eye className="h-4 w-4" aria-hidden="true" />
                    )}
                  </button>
                </div>
              </div>

              <button
                type="submit"
                disabled={authLoading}
                className="inline-flex min-h-[42px] w-full items-center justify-center rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
              >
                {authLoading ? "Signing In..." : "Sign In"}
              </button>
            </form>

            <p className="mt-4 text-xs text-slate-500">
              Protected by server-verified reviewer credentials. Sample records and approvals are simulated.
            </p>
          </section>
        ) : (
          <div className="space-y-6">
            {/* Reviewer Header Bar */}
            <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-200 bg-white p-4 sm:p-5">
              <div>
                <h1 className="text-xl font-semibold tracking-tight text-slate-900">
                  Operations Dashboard
                </h1>
                <p className="mt-0.5 text-sm text-slate-600">
                  Review pending requests, record approval decisions, and inspect operational history (all actions are simulated).
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <div className="inline-flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-medium text-emerald-900">
                  <ShieldCheck className="h-4 w-4" aria-hidden="true" />
                  <span>
                    Reviewer: <strong>{reviewer.reviewer_id}</strong> ({reviewer.role})
                  </span>
                </div>
                {publicDemoMode && (
                  <button
                    type="button"
                    onClick={() => void handleRestoreDemo()}
                    disabled={restoringDemo || loadingData}
                    className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                  >
                    <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>{restoringDemo ? "Restoring..." : "Restore Sample Data"}</span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => void loadDashboardData()}
                  disabled={loadingData}
                  className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Refresh</span>
                </button>
                <button
                  type="button"
                  onClick={() => void handleSignOut()}
                  className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Sign Out</span>
                </button>
              </div>
            </div>

            {/* Summary Metrics */}
            <div className="grid gap-4 sm:grid-cols-3">
              <div className="rounded-xl border border-slate-200 bg-white p-4">
                <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
                  Pending Approval Queue
                </p>
                <p className="mt-1 font-mono text-2xl font-semibold tabular-nums text-slate-900">
                  {pendingThreads.length}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-4">
                <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
                  Total Requests
                </p>
                <p className="mt-1 font-mono text-2xl font-semibold tabular-nums text-slate-900">
                  {allThreads.length}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-4">
                <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
                  Audit Records
                </p>
                <p className="mt-1 font-mono text-2xl font-semibold tabular-nums text-slate-900">
                  {auditRows.length}
                </p>
              </div>
            </div>

            {/* Workspace Tabs */}
            <div className="flex flex-wrap gap-2" role="tablist" aria-label="Operations views">
              {(
                [
                  ["queue", `Pending Approvals (${pendingThreads.length})`],
                  ["threads", `All Requests (${allThreads.length})`],
                  ["audit", `Audit Trail (${auditRows.length})`],
                  ["evaluation", "Evaluation Report"],
                ] as const
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={activeTab === id}
                  onClick={() => setActiveTab(id)}
                  className={`min-h-[38px] rounded-lg px-3.5 py-1.5 text-sm font-medium ${
                    activeTab === id
                      ? "bg-slate-900 text-white"
                      : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            {activeTab === "queue" || activeTab === "threads" ? (
              <div className="grid gap-6 lg:grid-cols-12">
                {/* Queue / Threads List */}
                <section className="min-w-0 rounded-xl border border-slate-200 bg-white p-4 sm:p-5 lg:col-span-5">
                  <h2 className="text-base font-semibold text-slate-900">
                    {activeTab === "queue"
                      ? "Awaiting Human Review"
                      : "All Customer Requests"}
                  </h2>
                  <p className="mt-0.5 text-xs text-slate-500">
                    Select a request to inspect customer details, policy
                    outcome, and processing stages.
                  </p>

                  {(() => {
                    const items =
                      activeTab === "queue" ? pendingThreads : allThreads;
                    if (loadingData) {
                      return (
                        <p className="mt-4 text-sm text-slate-500">
                          Loading queue...
                        </p>
                      );
                    }
                    if (items.length === 0) {
                      return (
                        <div className="mt-4 rounded-lg border border-dashed border-slate-200 bg-slate-50 p-6 text-center text-sm text-slate-600">
                          {activeTab === "queue"
                            ? "No requests are currently awaiting human approval."
                            : "No requests recorded yet."}
                        </div>
                      );
                    }
                    return (
                      <ul className="mt-4 space-y-2.5">
                        {items.map((item) => {
                          const selected =
                            selectedThread?.thread_id === item.thread_id;
                          const intent = item.extracted_intent;
                          return (
                            <li key={item.thread_id}>
                              <button
                                type="button"
                                onClick={() => setSelectedThread(item)}
                                className={`w-full rounded-lg border p-3.5 text-left transition-colors ${
                                  selected
                                    ? "border-slate-900 bg-slate-50"
                                    : "border-slate-200 bg-white hover:bg-slate-50"
                                }`}
                              >
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <span className="font-mono text-xs font-semibold text-slate-900">
                                    {item.thread_id}
                                  </span>
                                  <div className="flex flex-wrap gap-1.5">
                                    <StatusBadge value={item.status} />
                                    {item.policy_decision && (
                                      <StatusBadge
                                        value={item.policy_decision.outcome}
                                      />
                                    )}
                                  </div>
                                </div>
                                <p className="mt-1.5 text-xs font-medium text-slate-800">
                                  {intent
                                    ? `${intent.intent_type.replace(/_/g, " ")}${intent.order_number ? ` · ${intent.order_number}` : ""}${intent.subscription_number ? ` · ${intent.subscription_number}` : ""}${intent.refund_amount ? ` · ₹${intent.refund_amount}` : ""}`
                                    : "Unparsed request"}
                                </p>
                                <p className="mt-1 line-clamp-2 text-xs text-slate-600">
                                  {item.customer_request ?? "—"}
                                </p>
                              </button>
                            </li>
                          );
                        })}
                      </ul>
                    );
                  })()}
                </section>

                {/* Inspector + Approval Controls */}
                <section className="min-w-0 space-y-6 rounded-xl border border-slate-200 bg-white p-4 sm:p-5 lg:col-span-7">
                  {!selectedThread ? (
                    <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-8 text-center text-sm text-slate-600">
                      Select a request from the list to inspect details and
                      submit an authorization decision.
                    </div>
                  ) : (
                    <>
                      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-200 pb-4">
                        <div>
                          <h2 className="text-base font-semibold text-slate-900">
                            Request Inspector
                          </h2>
                          <p className="mt-0.5 font-mono text-xs text-slate-500">
                            Thread: {selectedThread.thread_id} · Customer:{" "}
                            {selectedThread.customer_id}
                          </p>
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          <StatusBadge value={selectedThread.status} size="md" />
                          {selectedThread.approval_status !== "not_required" && (
                            <StatusBadge
                              value={selectedThread.approval_status}
                              size="md"
                            />
                          )}
                        </div>
                      </div>

                      <div className="grid gap-4 sm:grid-cols-2">
                        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-xs">
                          <p className="font-semibold uppercase tracking-wide text-slate-500">
                            Customer Message &amp; Intent
                          </p>
                          <p className="mt-1.5 text-sm text-slate-900">
                            &ldquo;{selectedThread.customer_request ?? "—"}&rdquo;
                          </p>
                          {selectedThread.extracted_intent && (
                            <dl className="mt-2.5 grid grid-cols-2 gap-2 border-t border-slate-200 pt-2">
                              <div>
                                <dt className="text-slate-500">Action</dt>
                                <dd className="font-medium capitalize text-slate-800">
                                  {selectedThread.extracted_intent.intent_type.replace(
                                    /_/g,
                                    " "
                                  )}
                                </dd>
                              </div>
                              <div>
                                <dt className="text-slate-500">Amount</dt>
                                <dd className="font-mono font-semibold text-slate-900">
                                  {selectedThread.extracted_intent.refund_amount
                                    ? formatMoney(
                                        selectedThread.extracted_intent
                                          .refund_amount,
                                        selectedThread.extracted_intent
                                          .currency ?? "INR"
                                      )
                                    : "—"}
                                </dd>
                              </div>
                            </dl>
                          )}
                        </div>

                        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-xs">
                          <p className="font-semibold uppercase tracking-wide text-slate-500">
                            Policy Decision
                          </p>
                          {selectedThread.policy_decision ? (
                            <div className="mt-1.5 space-y-1.5">
                              <StatusBadge
                                value={selectedThread.policy_decision.outcome}
                              />
                              <p className="text-slate-800">
                                {selectedThread.policy_decision.explanation}
                              </p>
                              <p className="font-mono text-[11px] text-slate-500">
                                Reason codes:{" "}
                                {selectedThread.policy_decision.reason_codes.join(
                                  ", "
                                )}
                              </p>
                            </div>
                          ) : (
                            <p className="mt-1.5 text-slate-600">
                              No policy verdict recorded.
                            </p>
                          )}
                        </div>
                      </div>

                      {selectedThread.retrieved_context && (
                        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-xs">
                          <p className="font-semibold uppercase tracking-wide text-slate-500">
                            Customer &amp; Order Context
                          </p>
                          <pre className="mt-2 overflow-x-auto font-mono text-[11px] text-slate-700">
                            {JSON.stringify(
                              selectedThread.retrieved_context,
                              null,
                              2
                            )}
                          </pre>
                        </div>
                      )}

                      {selectedThread.status === "awaiting_approval" && (
                        <div className="rounded-xl border border-amber-200 bg-amber-50/60 p-4">
                          <h3 className="text-sm font-semibold text-slate-900">
                            Reviewer Decision
                          </h3>
                          <p className="mt-0.5 text-xs text-slate-600">
                            Signed in as <strong>{reviewer.reviewer_id}</strong>.
                            Approving authorizes and completes the simulated operation.
                          </p>

                          <div className="mt-3">
                            <label
                              htmlFor="reviewer-notes-input"
                              className="block text-xs font-medium text-slate-700"
                            >
                              Reviewer notes (optional)
                            </label>
                            <textarea
                              id="reviewer-notes-input"
                              rows={2}
                              value={reviewNotes}
                              onChange={(e) => setReviewNotes(e.target.value)}
                              placeholder="Document verification findings (e.g. damage photos confirmed)..."
                              className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900"
                            />
                          </div>

                          <div className="mt-3 flex flex-wrap gap-2.5">
                            <button
                              type="button"
                              disabled={submittingDecision}
                              onClick={() => void handleDecision(true)}
                              className="inline-flex min-h-[40px] items-center gap-2 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-60"
                            >
                              <ThumbsUp
                                className="h-4 w-4"
                                aria-hidden="true"
                              />
                              <span>
                                {submittingDecision
                                  ? "Submitting..."
                                  : "Approve & Execute"}
                              </span>
                            </button>
                            <button
                              type="button"
                              disabled={submittingDecision}
                              onClick={() => void handleDecision(false)}
                              className="inline-flex min-h-[40px] items-center gap-2 rounded-lg border border-rose-300 bg-white px-4 py-2 text-sm font-medium text-rose-700 hover:bg-rose-50 disabled:opacity-60"
                            >
                              <ThumbsDown
                                className="h-4 w-4"
                                aria-hidden="true"
                              />
                              <span>Reject Request</span>
                            </button>
                          </div>
                        </div>
                      )}

                      <div>
                        <h3 className="mb-3 text-sm font-semibold text-slate-900">
                          Request Processing Timeline
                        </h3>
                        <WorkflowTimeline run={selectedThread} technicalDetails />
                      </div>

                      <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-xs">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="font-semibold uppercase tracking-wide text-slate-600">
                            Processing Log
                          </p>
                          {selectedTrace && (
                            <span className="font-mono text-[11px] text-slate-600">
                              correlation: {selectedTrace.correlation_id} ·
                              attempts: {selectedTrace.attempt_count} · latency:{" "}
                              {selectedTrace.total_latency_ms ?? 0}ms
                            </span>
                          )}
                        </div>
                        {loadingTrace ? (
                          <p className="mt-2 text-slate-500">
                            Loading workflow trace...
                          </p>
                        ) : !selectedTrace ? (
                          <p className="mt-2 text-slate-500">
                            No processing trace recorded for this request yet.
                          </p>
                        ) : (
                          <div className="mt-2.5 space-y-2.5">
                            <div>
                              <span className="font-medium text-slate-700">
                                Stages:
                              </span>
                              <div className="mt-1 flex flex-wrap gap-1.5">
                                {selectedTrace.node_transitions.map(
                                  (step, idx) => (
                                    <span
                                      key={`${step.node}-${idx}`}
                                      className="rounded border border-slate-200 bg-white px-2 py-0.5 font-mono text-[11px] text-slate-800"
                                    >
                                      {step.node} ({step.outcome},{" "}
                                      {step.duration_ms}ms)
                                    </span>
                                  )
                                )}
                              </div>
                            </div>
                            {selectedTrace.mcp_tool_calls.length > 0 && (
                              <div>
                                <span className="font-medium text-slate-700">
                                  Operations run:
                                </span>
                                <div className="mt-1 flex flex-wrap gap-1.5">
                                  {selectedTrace.mcp_tool_calls.map(
                                    (call, idx) => (
                                      <span
                                        key={`${call.tool}-${idx}`}
                                        className="rounded border border-slate-200 bg-white px-2 py-0.5 font-mono text-[11px] text-slate-700"
                                      >
                                        {call.tool} → {call.status} (
                                        {call.duration_ms}ms)
                                      </span>
                                    )
                                  )}
                                </div>
                              </div>
                            )}
                            {selectedTrace.failure_info && (
                              <p className="rounded border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-rose-800">
                                Failure detail: {selectedTrace.failure_info}
                              </p>
                            )}
                          </div>
                        )}
                      </div>
                    </>
                  )}
                </section>
              </div>
            ) : activeTab === "audit" ? (
              /* Execution & Audit Trail Table */
              <section className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5">
                <h2 className="text-base font-semibold text-slate-900">
                  Operational Audit History
                </h2>
                <p className="mt-0.5 text-xs text-slate-500">
                  Immutable simulated operation logs with duplicate-protection references.
                </p>

                {auditRows.length === 0 ? (
                  <div className="mt-4 rounded-lg border border-dashed border-slate-200 bg-slate-50 p-6 text-center text-sm text-slate-600">
                    No executions recorded yet.
                  </div>
                ) : (
                  <div
                    tabIndex={0}
                    role="region"
                    aria-label="Execution audit table"
                    className="mt-4 overflow-x-auto rounded-lg border border-slate-200"
                  >
                    <table className="min-w-full border-separate border-spacing-0 text-left text-sm">
                      <caption className="sr-only">
                        Simulated execution audit records
                      </caption>
                      <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-600">
                        <tr>
                          <th scope="col" className="border-b border-slate-200 px-3 py-2.5">
                            Timestamp
                          </th>
                          <th scope="col" className="border-b border-slate-200 px-3 py-2.5">
                            Action
                          </th>
                          <th scope="col" className="border-b border-slate-200 px-3 py-2.5">
                            Target
                          </th>
                          <th scope="col" className="border-b border-slate-200 px-3 py-2.5">
                            Amount
                          </th>
                          <th scope="col" className="border-b border-slate-200 px-3 py-2.5">
                            Status
                          </th>
                          <th scope="col" className="border-b border-slate-200 px-3 py-2.5">
                            Thread / Keys
                          </th>
                          <th scope="col" className="border-b border-slate-200 px-3 py-2.5">
                            Outcome Message
                          </th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100 bg-white">
                        {auditRows.map((row) => (
                          <tr key={row.id} className="hover:bg-slate-50/70">
                            <td className="whitespace-nowrap px-3 py-2.5 text-xs text-slate-600">
                              {formatTimestamp(row.created_at)}
                            </td>
                            <td className="whitespace-nowrap px-3 py-2.5 text-xs font-medium capitalize text-slate-800">
                              {row.action_type.replace(/_/g, " ")}
                            </td>
                            <th
                              scope="row"
                              className="whitespace-nowrap px-3 py-2.5 font-mono text-xs font-semibold text-slate-900"
                            >
                              {row.target_identifier}
                            </th>
                            <td className="whitespace-nowrap px-3 py-2.5 font-mono text-xs tabular-nums text-slate-900">
                              {formatMoney(row.amount, row.currency ?? "INR")}
                            </td>
                            <td className="whitespace-nowrap px-3 py-2.5">
                              <StatusBadge value={row.status} />
                            </td>
                            <td className="px-3 py-2.5 font-mono text-[11px] text-slate-600">
                              <div>thread: {row.thread_id}</div>
                              <div>op: {row.operation_key ?? "—"}</div>
                            </td>
                            <td className="max-w-xs px-3 py-2.5 text-xs text-slate-700">
                              {row.message}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            ) : (
              /* Evaluation Report Panel */
              <section className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5">
                <h2 className="text-base font-semibold text-slate-900">
                  AgentCore Benchmark Evaluation Report
                </h2>
                <p className="mt-0.5 text-xs text-slate-500">
                  Displays the latest persisted JSON report produced by{" "}
                  <code className="font-mono">python -m app.evaluation.runner</code>
                  . Metrics reflect executed scenarios only.
                </p>

                {!evalReport?.available || !evalReport.report ? (
                  <div className="mt-4 rounded-lg border border-dashed border-slate-200 bg-slate-50 p-6 text-center text-sm text-slate-600">
                    No executed evaluation report has been generated yet.
                  </div>
                ) : (
                  <div className="mt-4 space-y-4">
                    <div className="grid gap-3 sm:grid-cols-4">
                      <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                        <p className="text-[11px] font-medium uppercase text-slate-500">
                          Executed Scenarios
                        </p>
                        <p className="mt-0.5 font-mono text-lg font-semibold text-slate-900">
                          {evalReport.report.passed_count}/
                          {evalReport.report.executed_count} passed
                        </p>
                      </div>
                      <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                        <p className="text-[11px] font-medium uppercase text-slate-500">
                          Pass Rate (Executed)
                        </p>
                        <p className="mt-0.5 font-mono text-lg font-semibold text-slate-900">
                          {evalReport.report.pass_rate}%
                        </p>
                      </div>
                      <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                        <p className="text-[11px] font-medium uppercase text-slate-500">
                          LLM Optional Status
                        </p>
                        <p className="mt-0.5 font-mono text-xs font-semibold text-slate-900">
                          {evalReport.report.llm_evaluation_status} (
                          {evalReport.report.skipped_count} skipped)
                        </p>
                      </div>
                      <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                        <p className="text-[11px] font-medium uppercase text-slate-500">
                          Generated At
                        </p>
                        <p className="mt-0.5 font-mono text-xs text-slate-700">
                          {formatTimestamp(evalReport.report.generated_at)}
                        </p>
                      </div>
                    </div>

                    <div className="overflow-x-auto rounded-lg border border-slate-200">
                      <table className="min-w-full border-separate border-spacing-0 text-left text-xs">
                        <thead className="bg-slate-50 font-semibold uppercase tracking-wide text-slate-600">
                          <tr>
                            <th className="border-b border-slate-200 px-3 py-2">
                              ID
                            </th>
                            <th className="border-b border-slate-200 px-3 py-2">
                              Category
                            </th>
                            <th className="border-b border-slate-200 px-3 py-2">
                              Scenario
                            </th>
                            <th className="border-b border-slate-200 px-3 py-2">
                              Mode
                            </th>
                            <th className="border-b border-slate-200 px-3 py-2">
                              Status
                            </th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100 bg-white">
                          {evalReport.report.results.map((row) => (
                            <tr key={row.scenario_id}>
                              <td className="whitespace-nowrap px-3 py-2 font-mono font-semibold text-slate-900">
                                {row.scenario_id}
                              </td>
                              <td className="whitespace-nowrap px-3 py-2 font-mono text-slate-600">
                                {row.category}
                              </td>
                              <td className="px-3 py-2 text-slate-800">
                                {row.title}
                              </td>
                              <td className="whitespace-nowrap px-3 py-2 font-mono text-slate-600">
                                {row.mode}
                              </td>
                              <td className="whitespace-nowrap px-3 py-2">
                                <StatusBadge value={row.status} />
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </section>
            )}
          </div>
        )}
      </main>

      <AppFooter />
    </div>
  );
}
