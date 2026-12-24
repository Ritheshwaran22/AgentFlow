"use client";

import { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  FileText,
  Plus,
  RefreshCw,
  RotateCcw,
  Send,
  ShieldAlert,
  UserPlus,
} from "lucide-react";
import {
  ApiError,
  checkHealth,
  createCustomer,
  createOrder,
  createSubscription,
  getSessionStatus,
  getThreadStatus,
  listCustomers,
  listCustomerThreads,
  listOrders,
  listSubscriptions,
  loginCustomerSession,
  logoutCustomerSession,
  resetPublicDemoSession,
  startPublicDemoSession,
  submitAgentRequest,
} from "@/lib/api";
import {
  explainPolicyInPlainLanguage,
  formatMoney,
  formatTimestamp,
} from "@/lib/format";
import type {
  AgentRunResponse,
  CustomerRead,
  DemoPersona,
  OrderRead,
  OrderStatus,
  SubscriptionRead,
} from "@/lib/types";
import { AppFooter } from "./AppFooter";
import { AppHeader } from "./AppHeader";
import { StatusBadge } from "./StatusBadge";
import { WorkflowTimeline } from "./WorkflowTimeline";

type RequestTab = "chat" | "refund" | "cancel";

interface ChatTurn {
  id: string;
  userMessage: string;
  run: AgentRunResponse;
}

export function CustomerWorkspace() {
  const [apiHealthy, setApiHealthy] = useState<boolean | null>(null);
  const [customers, setCustomers] = useState<CustomerRead[]>([]);
  const [selectedCustomerId, setSelectedCustomerId] = useState<string>("");
  const [cookieSessionActive, setCookieSessionActive] = useState<boolean>(false);
  const [authMode, setAuthMode] = useState<string>("development");
  const [publicDemoMode, setPublicDemoMode] = useState<boolean>(false);
  const [demoPersona, setDemoPersona] = useState<DemoPersona>("ananya");
  const [tokenDraft, setTokenDraft] = useState<string>("");
  const [showAuthTokenBox, setShowAuthTokenBox] = useState<boolean>(false);
  const [orders, setOrders] = useState<OrderRead[]>([]);
  const [subscriptions, setSubscriptions] = useState<SubscriptionRead[]>([]);
  const [threads, setThreads] = useState<AgentRunResponse[]>([]);

  const [selectedOrder, setSelectedOrder] = useState<OrderRead | null>(null);
  const [selectedSubscription, setSelectedSubscription] =
    useState<SubscriptionRead | null>(null);
  const [selectedThread, setSelectedThread] = useState<AgentRunResponse | null>(
    null
  );

  const [loadingWorkspace, setLoadingWorkspace] = useState<boolean>(true);
  const [loadingCustomerData, setLoadingCustomerData] = useState<boolean>(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [statusBanner, setStatusBanner] = useState<string | null>(null);

  // Create customer inline form
  const [showNewCustomer, setShowNewCustomer] = useState<boolean>(false);
  const [newCustomerName, setNewCustomerName] = useState<string>("");
  const [newCustomerEmail, setNewCustomerEmail] = useState<string>("");
  const [creatingCustomer, setCreatingCustomer] = useState<boolean>(false);

  // Sample order / subscription builder
  const [showSeedTools, setShowSeedTools] = useState<boolean>(false);
  const [seedOrderNum, setSeedOrderNum] = useState<string>("");
  const [seedItemName, setSeedItemName] = useState<string>("Wireless Headphones");
  const [seedAmount, setSeedAmount] = useState<string>("1200.00");
  const [seedOrderStatus, setSeedOrderStatus] =
    useState<OrderStatus>("delivered");
  const [seedDaysAgo, setSeedDaysAgo] = useState<string>("2");
  const [seedSubNum, setSeedSubNum] = useState<string>("");
  const [seedPlanName, setSeedPlanName] = useState<string>("Pro Monthly");
  const [seedSubAmount, setSeedSubAmount] = useState<string>("799.00");
  const [seedingRecord, setSeedingRecord] = useState<boolean>(false);

  // Support interaction tabs
  const [activeTab, setActiveTab] = useState<RequestTab>("chat");
  const [chatInput, setChatInput] = useState<string>("");
  const [chatHistory, setChatHistory] = useState<ChatTurn[]>([]);
  const [refundOrderNumber, setRefundOrderNumber] = useState<string>("");
  const [refundAmount, setRefundAmount] = useState<string>("");
  const [refundReason, setRefundReason] = useState<string>("");
  const [cancelSubNumber, setCancelSubNumber] = useState<string>("");
  const [cancelImmediate, setCancelImmediate] = useState<boolean>(false);
  const [cancelReason, setCancelReason] = useState<string>("");
  const [submittingRequest, setSubmittingRequest] = useState<boolean>(false);

  const handleApiError = useCallback((err: unknown, fallback: string) => {
    if (err instanceof ApiError) {
      if (err.status === 401) {
        setCookieSessionActive(false);
        setErrorBanner(
          `Authentication required or expired (HTTP 401): ${err.detail}`
        );
        return;
      }
      setErrorBanner(err.detail);
      return;
    }
    setErrorBanner(fallback);
  }, []);

  const loadCustomerRecords = useCallback(
    async (customerId: string) => {
      if (!customerId) {
        setOrders([]);
        setSubscriptions([]);
        setThreads([]);
        setSelectedOrder(null);
        setSelectedSubscription(null);
        setSelectedThread(null);
        return;
      }

      const auth = { customerId };
      setLoadingCustomerData(true);
      setErrorBanner(null);
      try {
        const [custOrders, custSubs, custThreads] = await Promise.all([
          listOrders(customerId, auth),
          listSubscriptions(customerId, auth),
          listCustomerThreads(customerId, auth),
        ]);
        setOrders(custOrders);
        setSubscriptions(custSubs);
        setThreads(custThreads);

        setSelectedOrder((prev) =>
          prev
            ? custOrders.find((o) => o.id === prev.id) ?? custOrders[0] ?? null
            : custOrders[0] ?? null
        );
        setSelectedSubscription((prev) =>
          prev
            ? custSubs.find((s) => s.id === prev.id) ?? custSubs[0] ?? null
            : custSubs[0] ?? null
        );
        setSelectedThread((prev) =>
          prev
            ? custThreads.find((t) => t.thread_id === prev.thread_id) ??
              custThreads[0] ??
              null
            : custThreads[0] ?? null
        );
      } catch (err) {
        handleApiError(err, "Failed to load customer orders and subscriptions.");
      } finally {
        setLoadingCustomerData(false);
      }
    },
    [handleApiError]
  );

  const bootstrap = useCallback(async () => {
    setLoadingWorkspace(true);
    setErrorBanner(null);
    try {
      await checkHealth();
      setApiHealthy(true);
    } catch {
      setApiHealthy(false);
    }

    let detectedAuthMode = "development";
    let isPublicDemo = false;
    let cookieCustId: string | null = null;
    try {
      const session = await getSessionStatus();
      detectedAuthMode = session.auth_mode || "development";
      isPublicDemo = Boolean(session.public_demo_mode);
      setAuthMode(detectedAuthMode);
      setPublicDemoMode(isPublicDemo);
      if (session.customer?.authenticated) {
        setCookieSessionActive(true);
        cookieCustId = session.customer.customer_id;
      } else {
        setCookieSessionActive(false);
      }
    } catch {
      setCookieSessionActive(false);
    }

    if (isPublicDemo && !cookieCustId) {
      try {
        const started = await startPublicDemoSession();
        setCookieSessionActive(true);
        cookieCustId = started.customer_id;
      } catch (err) {
        handleApiError(err, "Unable to initialize sample customer session.");
        setLoadingWorkspace(false);
        return;
      }
    }

    if (!isPublicDemo && detectedAuthMode === "oidc_jwt" && !cookieCustId) {
      setCustomers([]);
      setSelectedCustomerId("");
      setOrders([]);
      setSubscriptions([]);
      setThreads([]);
      setSelectedOrder(null);
      setSelectedSubscription(null);
      setSelectedThread(null);
      setShowAuthTokenBox(true);
      setLoadingWorkspace(false);
      return;
    }

    try {
      const allCustomers = await listCustomers();
      setCustomers(allCustomers);
      const savedId =
        !isPublicDemo && typeof window !== "undefined"
          ? window.localStorage.getItem("agentcore_customer_id")
          : null;
      const initialId =
        (cookieCustId && allCustomers.find((c) => c.id === cookieCustId)?.id) ??
        allCustomers.find((c) => c.id === savedId)?.id ??
        allCustomers[0]?.id ??
        "";
      const initialCustomer = allCustomers.find((c) => c.id === initialId);
      if (initialCustomer && isPublicDemo) {
        const lowerName = initialCustomer.full_name.toLowerCase();
        if (lowerName.includes("rohan")) setDemoPersona("rohan");
        else if (lowerName.includes("meera")) setDemoPersona("meera");
        else setDemoPersona("ananya");
      }
      setSelectedCustomerId(initialId);
      if (initialId) {
        if (!cookieCustId && !isPublicDemo) {
          await loginCustomerSession({ customer_id: initialId })
            .then(() => setCookieSessionActive(true))
            .catch(() => setCookieSessionActive(false));
        }
        await loadCustomerRecords(initialId);
      }
    } catch (err) {
      handleApiError(err, "Could not load customers from backend API.");
    } finally {
      setLoadingWorkspace(false);
    }
  }, [handleApiError, loadCustomerRecords]);

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  const handleSelectCustomer = async (customerId: string) => {
    setSelectedCustomerId(customerId);
    setChatHistory([]);
    setStatusBanner(null);
    if (typeof window !== "undefined") {
      window.localStorage.setItem("agentcore_customer_id", customerId);
    }
    if (customerId) {
      await loginCustomerSession({ customer_id: customerId })
        .then(() => setCookieSessionActive(true))
        .catch(() => setCookieSessionActive(false));
    }
    await loadCustomerRecords(customerId);
  };

  const handleCreateCustomer = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorBanner(null);
    setStatusBanner(null);
    setCreatingCustomer(true);
    try {
      const created = await createCustomer({
        full_name: newCustomerName.trim(),
        email: newCustomerEmail.trim(),
      });
      const updated = [created, ...customers];
      setCustomers(updated);
      setNewCustomerName("");
      setNewCustomerEmail("");
      setShowNewCustomer(false);
      setStatusBanner(`Signed in as customer ${created.full_name}.`);
      await handleSelectCustomer(created.id);
    } catch (err) {
      setErrorBanner(
        err instanceof ApiError ? err.detail : "Failed to create customer."
      );
    } finally {
      setCreatingCustomer(false);
    }
  };

  const handleSeedOrder = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedCustomerId) return;
    setErrorBanner(null);
    setStatusBanner(null);
    setSeedingRecord(true);
    try {
      const days = Number(seedDaysAgo || "0");
      const deliveredAt =
        seedOrderStatus === "delivered"
          ? new Date(Date.now() - days * 86400 * 1000).toISOString()
          : null;
      const orderNum =
        seedOrderNum.trim() || `AC-${Math.floor(1000 + Math.random() * 9000)}`;
      const created = await createOrder(
        {
          order_number: orderNum,
          customer_id: selectedCustomerId,
          item_name: seedItemName.trim(),
          amount: seedAmount.trim(),
          currency: "INR",
          status: seedOrderStatus,
          delivered_at: deliveredAt,
        },
        { customerId: selectedCustomerId }
      );
      setSeedOrderNum("");
      setStatusBanner(`Created order ${created.order_number}.`);
      await loadCustomerRecords(selectedCustomerId);
      setSelectedOrder(created);
    } catch (err) {
      setErrorBanner(
        err instanceof ApiError ? err.detail : "Failed to create order."
      );
    } finally {
      setSeedingRecord(false);
    }
  };

  const handleSeedSubscription = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedCustomerId) return;
    setErrorBanner(null);
    setStatusBanner(null);
    setSeedingRecord(true);
    try {
      const subNum =
        seedSubNum.trim() || `SUB-${Math.floor(1000 + Math.random() * 9000)}`;
      const created = await createSubscription(
        {
          subscription_number: subNum,
          customer_id: selectedCustomerId,
          plan_name: seedPlanName.trim(),
          amount: seedSubAmount.trim(),
          currency: "INR",
          status: "active",
        },
        { customerId: selectedCustomerId }
      );
      setSeedSubNum("");
      setStatusBanner(`Created subscription ${created.subscription_number}.`);
      await loadCustomerRecords(selectedCustomerId);
      setSelectedSubscription(created);
    } catch (err) {
      setErrorBanner(
        err instanceof ApiError ? err.detail : "Failed to create subscription."
      );
    } finally {
      setSeedingRecord(false);
    }
  };

  const runAgentWorkflow = async (message: string) => {
    if (!selectedCustomerId) {
      setErrorBanner("Select or create a customer session first.");
      return;
    }
    setErrorBanner(null);
    setStatusBanner(null);
    setSubmittingRequest(true);
    try {
      const result = await submitAgentRequest(
        {
          customer_id: selectedCustomerId,
          message,
        },
        { customerId: selectedCustomerId }
      );
      setChatHistory((prev) => [
        ...prev,
        { id: result.thread_id, userMessage: message, run: result },
      ]);
      setSelectedThread(result);
      await loadCustomerRecords(selectedCustomerId);
      setSelectedThread(result);
    } catch (err) {
      handleApiError(err, "Unable to submit your request.");
    } finally {
      setSubmittingRequest(false);
    }
  };

  const handleChatSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = chatInput.trim();
    if (!trimmed) return;
    setChatInput("");
    await runAgentWorkflow(trimmed);
  };

  const handleRefundFormSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!refundOrderNumber.trim() || !refundAmount.trim()) {
      setErrorBanner("Enter both an order number and refund amount.");
      return;
    }
    const reasonText = refundReason.trim()
      ? ` Reason: ${refundReason.trim()}.`
      : "";
    const msg = `Please refund ₹${refundAmount.trim()} for order ${refundOrderNumber.trim()}.${reasonText}`;
    await runAgentWorkflow(msg);
  };

  const handleCancelFormSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!cancelSubNumber.trim()) {
      setErrorBanner("Enter a subscription number to cancel.");
      return;
    }
    const mode = cancelImmediate ? "immediately" : "at end of period";
    const reasonText = cancelReason.trim()
      ? ` Reason: ${cancelReason.trim()}.`
      : "";
    const msg = `Please cancel subscription ${cancelSubNumber.trim()} ${mode}.${reasonText}`;
    await runAgentWorkflow(msg);
  };

  const handleRefreshSelectedThread = async () => {
    if (!selectedThread) return;
    setErrorBanner(null);
    try {
      const fresh = await getThreadStatus(selectedThread.thread_id, {
        customerId: selectedCustomerId,
      });
      setSelectedThread(fresh);
      setThreads((prev) =>
        prev.map((t) => (t.thread_id === fresh.thread_id ? fresh : t))
      );
      setChatHistory((prev) =>
        prev.map((turn) =>
          turn.run.thread_id === fresh.thread_id
            ? { ...turn, run: fresh }
            : turn
        )
      );
      if (selectedCustomerId) {
        await loadCustomerRecords(selectedCustomerId);
      }
    } catch (err) {
      handleApiError(err, "Failed to refresh request status.");
    }
  };

  const handleRestoreSampleData = async () => {
    setErrorBanner(null);
    setStatusBanner(null);
    setChatHistory([]);
    setLoadingWorkspace(true);
    try {
      if (cookieSessionActive) {
        await resetPublicDemoSession(demoPersona);
      } else {
        await startPublicDemoSession(demoPersona);
      }
      setCookieSessionActive(true);
      await bootstrap();
      setStatusBanner("Sample dataset restored for your current session.");
    } catch (err) {
      handleApiError(err, "Failed to restore sample dataset.");
      setLoadingWorkspace(false);
    }
  };

  const handleSwitchDemoPersona = async (persona: DemoPersona) => {
    setDemoPersona(persona);
    setErrorBanner(null);
    setStatusBanner(null);
    setChatHistory([]);
    setLoadingWorkspace(true);
    try {
      await startPublicDemoSession(persona);
      setCookieSessionActive(true);
      await bootstrap();
      setStatusBanner("Switched to isolated sample customer account.");
    } catch (err) {
      handleApiError(err, "Failed to switch sample customer account.");
      setLoadingWorkspace(false);
    }
  };

  const activeCustomer = customers.find((c) => c.id === selectedCustomerId) ?? null;

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900">
      <AppHeader apiHealthy={apiHealthy} />

      <main
        id="main-content"
        className="w-full flex-1 space-y-6 px-4 py-6 sm:px-6 lg:px-8 xl:px-10"
      >
        <div className="flex flex-col gap-5 rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
                Customer Account
              </h1>
              <p className="mt-1 text-sm text-slate-600">
                Review sample orders, manage subscriptions, and submit refund or cancellation requests (all transactions are simulated).
              </p>
            </div>
            <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
              {loadingWorkspace ? null : publicDemoMode ? (
                <button
                  type="button"
                  onClick={() => void handleRestoreSampleData()}
                  disabled={loadingWorkspace || submittingRequest}
                  className="inline-flex min-h-[42px] flex-1 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900 disabled:opacity-60 sm:flex-initial"
                >
                  <RotateCcw className="h-4 w-4" aria-hidden="true" />
                  <span>Restore Sample Data</span>
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => setShowNewCustomer((v) => !v)}
                  className="inline-flex min-h-[42px] flex-1 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900 sm:flex-initial"
                >
                  <UserPlus className="h-4 w-4" aria-hidden="true" />
                  <span>New Customer</span>
                </button>
              )}
              <button
                type="button"
                onClick={() => void bootstrap()}
                disabled={loadingWorkspace}
                className="inline-flex min-h-[42px] flex-1 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900 disabled:opacity-60 sm:flex-initial"
              >
                <RefreshCw className="h-4 w-4" aria-hidden="true" />
                <span>Refresh</span>
              </button>
            </div>
          </div>

          <div className="grid gap-5 border-t border-slate-100 pt-5 lg:grid-cols-12">
            {loadingWorkspace ? (
              <div className="lg:col-span-12 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-500">
                Loading account session...
              </div>
            ) : !publicDemoMode ? (
              <div className="min-w-0 lg:col-span-5">
                <label
                  htmlFor="customer-session-select"
                  className="block text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Customer Account
                </label>
                <select
                  id="customer-session-select"
                  value={selectedCustomerId}
                  onChange={(e) => void handleSelectCustomer(e.target.value)}
                  disabled={loadingWorkspace || customers.length === 0}
                  className="mt-1.5 block w-full min-h-[44px] rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900 disabled:bg-slate-100"
                >
                  {customers.length === 0 ? (
                    <option value="">No customer accounts available</option>
                  ) : (
                    customers.map((customer) => (
                      <option key={customer.id} value={customer.id}>
                        {customer.full_name} ({customer.email})
                      </option>
                    ))
                  )}
                </select>
              </div>
            ) : (
              <div className="min-w-0 lg:col-span-5">
                <label
                  htmlFor="demo-persona-select"
                  className="block text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Sample Account
                </label>
                <select
                  id="demo-persona-select"
                  value={demoPersona}
                  onChange={(e) =>
                    void handleSwitchDemoPersona(e.target.value as DemoPersona)
                  }
                  disabled={loadingWorkspace || submittingRequest}
                  className="mt-1.5 block w-full min-h-[44px] rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900 disabled:bg-slate-100"
                >
                  <option value="ananya">
                    Ananya Sharma (Balanced Orders &amp; Active Plan)
                  </option>
                  <option value="rohan">
                    Rohan Kulkarni (In-Transit Order &amp; High-Value Review)
                  </option>
                  <option value="meera">
                    Meera Nair (Repeated Refund Risk Scenario)
                  </option>
                </select>
              </div>
            )}

              {!loadingWorkspace && (
                <div className="flex flex-col justify-between gap-2.5 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600 lg:col-span-7">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="font-medium text-slate-800">
                    {cookieSessionActive
                      ? "Active Session"
                      : authMode === "oidc_jwt"
                        ? "Sign In Required"
                        : "Customer Session"}
                  </p>
                  {publicDemoMode && (
                    <span className="rounded border border-slate-200 bg-white px-2 py-0.5 text-[11px] font-medium text-slate-600">
                      Simulated Demo
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-3">
                  {cookieSessionActive && (
                    <button
                      type="button"
                      onClick={() => {
                        void logoutCustomerSession().then(() => {
                          setCookieSessionActive(false);
                          setStatusBanner("Signed out of customer session.");
                          if (authMode === "oidc_jwt" || publicDemoMode) {
                            setCustomers([]);
                            setSelectedCustomerId("");
                            setOrders([]);
                            setSubscriptions([]);
                            setThreads([]);
                            setSelectedOrder(null);
                            setSelectedSubscription(null);
                            setSelectedThread(null);
                            if (authMode === "oidc_jwt" && !publicDemoMode) {
                              setShowAuthTokenBox(true);
                            }
                          }
                        });
                      }}
                      className="text-xs font-medium text-slate-700 underline hover:text-slate-900"
                    >
                      Sign Out
                    </button>
                  )}
                  {!loadingWorkspace && !publicDemoMode && (
                    <button
                      type="button"
                      onClick={() => setShowAuthTokenBox((v) => !v)}
                      className="text-xs font-medium text-slate-700 underline hover:text-slate-900"
                    >
                      {showAuthTokenBox ? "Hide Access Sign-In" : "Access Token"}
                    </button>
                  )}
                </div>
              </div>
              <p>
                {activeCustomer
                  ? publicDemoMode
                    ? `${activeCustomer.full_name} — sample data isolated to this browser session.`
                    : `Signed in as ${activeCustomer.full_name} (${activeCustomer.email}).`
                  : authMode === "oidc_jwt"
                    ? "Sign in with your access token to view orders and submit requests."
                    : publicDemoMode
                      ? "Click Restore Sample Data to start a fresh sample customer session."
                      : "Select or create a customer account to begin."}
              </p>
              {!publicDemoMode && showAuthTokenBox && (
                <div className="mt-1 flex flex-wrap items-center gap-2 border-t border-slate-200 pt-2">
                  <input
                    type="password"
                    aria-label="Customer OIDC Bearer token"
                    value={tokenDraft}
                    onChange={(e) => setTokenDraft(e.target.value)}
                    placeholder="Enter your OIDC access token"
                    className="min-w-[220px] flex-1 rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                  />
                  <button
                    type="button"
                    onClick={() => {
                      const next = tokenDraft.trim();
                      setTokenDraft("");
                      if (!next) return;
                      void loginCustomerSession({ token: next })
                        .then(() => {
                          setCookieSessionActive(true);
                          setShowAuthTokenBox(false);
                          return bootstrap();
                        })
                        .catch((err) => {
                          handleApiError(err, "Customer sign-in failed.");
                        });
                    }}
                    className="rounded-md bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
                  >
                    Sign In
                  </button>
                </div>
              )}
              </div>
              )}
          </div>

          {!publicDemoMode && showNewCustomer && (
            <form
              onSubmit={(e) => void handleCreateCustomer(e)}
              className="grid gap-3 rounded-lg border border-slate-200 bg-slate-50 p-4 sm:grid-cols-3"
              aria-label="Create customer"
            >
              <div>
                <label
                  htmlFor="new-customer-name"
                  className="block text-xs font-medium text-slate-700"
                >
                  Full name
                </label>
                <input
                  id="new-customer-name"
                  name="full_name"
                  type="text"
                  required
                  minLength={2}
                  value={newCustomerName}
                  onChange={(e) => setNewCustomerName(e.target.value)}
                  placeholder="Asha Kumar"
                  className="mt-1 block w-full min-h-[40px] rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900"
                />
              </div>
              <div>
                <label
                  htmlFor="new-customer-email"
                  className="block text-xs font-medium text-slate-700"
                >
                  Email address
                </label>
                <input
                  id="new-customer-email"
                  name="email"
                  type="email"
                  required
                  autoComplete="email"
                  value={newCustomerEmail}
                  onChange={(e) => setNewCustomerEmail(e.target.value)}
                  placeholder="asha@example.com"
                  className="mt-1 block w-full min-h-[40px] rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900"
                />
              </div>
              <div className="flex items-end gap-2">
                <button
                  type="submit"
                  disabled={creatingCustomer}
                  className="inline-flex min-h-[40px] items-center justify-center rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                >
                  {creatingCustomer ? "Creating..." : "Create Customer"}
                </button>
              </div>
            </form>
          )}
        </div>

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

        {/* Row 1: Orders & Subscriptions side by side on wide desktop (>=1280px), stacked cleanly on tablet/mobile */}
        <div className="grid gap-6 xl:grid-cols-2">
          {/* Orders Section */}
          <section className="flex min-w-0 flex-col rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold text-slate-900">
                  Orders
                </h2>
                <p className="text-sm text-slate-600">
                  Select an order to view details or start a refund.
                </p>
              </div>
              {!loadingWorkspace && !publicDemoMode && (
                <button
                  type="button"
                  aria-expanded={showSeedTools}
                  aria-controls="dev-seed-panel"
                  onClick={() => setShowSeedTools((v) => !v)}
                  disabled={!selectedCustomerId}
                  className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50"
                >
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  <span>Add Order / Plan</span>
                  {showSeedTools ? (
                    <ChevronUp className="h-4 w-4" aria-hidden="true" />
                  ) : (
                    <ChevronDown className="h-4 w-4" aria-hidden="true" />
                  )}
                </button>
              )}
            </div>

              {!publicDemoMode && showSeedTools && selectedCustomerId && (
                <div
                  id="dev-seed-panel"
                  className="mt-4 grid gap-4 rounded-lg border border-slate-200 bg-slate-50 p-4 sm:grid-cols-2"
                >
                  <form
                    onSubmit={(e) => void handleSeedOrder(e)}
                    className="space-y-2.5"
                    aria-label="Create sample order"
                  >
                    <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-700">
                      Create Order
                    </h3>
                    <div className="grid grid-cols-2 gap-2">
                      <div>
                        <label
                          htmlFor="seed-order-num"
                          className="block text-xs text-slate-600"
                        >
                          Order # (optional)
                        </label>
                        <input
                          id="seed-order-num"
                          type="text"
                          value={seedOrderNum}
                          onChange={(e) => setSeedOrderNum(e.target.value)}
                          placeholder="AC-1001"
                          className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                        />
                      </div>
                      <div>
                        <label
                          htmlFor="seed-amount"
                          className="block text-xs text-slate-600"
                        >
                          Amount (INR)
                        </label>
                        <input
                          id="seed-amount"
                          type="text"
                          required
                          value={seedAmount}
                          onChange={(e) => setSeedAmount(e.target.value)}
                          className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                        />
                      </div>
                    </div>
                    <div>
                      <label
                        htmlFor="seed-item"
                        className="block text-xs text-slate-600"
                      >
                        Item name
                      </label>
                      <input
                        id="seed-item"
                        type="text"
                        required
                        value={seedItemName}
                        onChange={(e) => setSeedItemName(e.target.value)}
                        className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                      />
                    </div>
                    <div className="grid grid-cols-2 gap-2">
                      <div>
                        <label
                          htmlFor="seed-status"
                          className="block text-xs text-slate-600"
                        >
                          Status
                        </label>
                        <select
                          id="seed-status"
                          value={seedOrderStatus}
                          onChange={(e) =>
                            setSeedOrderStatus(e.target.value as OrderStatus)
                          }
                          className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-xs"
                        >
                          <option value="delivered">delivered</option>
                          <option value="placed">placed</option>
                          <option value="shipped">shipped</option>
                        </select>
                      </div>
                      <div>
                        <label
                          htmlFor="seed-days"
                          className="block text-xs text-slate-600"
                        >
                          Delivered days ago
                        </label>
                        <input
                          id="seed-days"
                          type="number"
                          min={0}
                          max={60}
                          value={seedDaysAgo}
                          onChange={(e) => setSeedDaysAgo(e.target.value)}
                          className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                        />
                      </div>
                    </div>
                    <button
                      type="submit"
                      disabled={seedingRecord}
                      className="inline-flex min-h-[36px] items-center rounded-md bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                    >
                      Create Order
                    </button>
                  </form>

                  <form
                    onSubmit={(e) => void handleSeedSubscription(e)}
                    className="space-y-2.5"
                    aria-label="Create sample subscription"
                  >
                    <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-700">
                      Create Subscription
                    </h3>
                    <div>
                      <label
                        htmlFor="seed-sub-num"
                        className="block text-xs text-slate-600"
                      >
                        Subscription # (optional)
                      </label>
                      <input
                        id="seed-sub-num"
                        type="text"
                        value={seedSubNum}
                        onChange={(e) => setSeedSubNum(e.target.value)}
                        placeholder="SUB-1001"
                        className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                      />
                    </div>
                    <div>
                      <label
                        htmlFor="seed-plan"
                        className="block text-xs text-slate-600"
                      >
                        Plan name
                      </label>
                      <input
                        id="seed-plan"
                        type="text"
                        required
                        value={seedPlanName}
                        onChange={(e) => setSeedPlanName(e.target.value)}
                        className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                      />
                    </div>
                    <div>
                      <label
                        htmlFor="seed-sub-amt"
                        className="block text-xs text-slate-600"
                      >
                        Monthly amount (INR)
                      </label>
                      <input
                        id="seed-sub-amt"
                        type="text"
                        required
                        value={seedSubAmount}
                        onChange={(e) => setSeedSubAmount(e.target.value)}
                        className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                      />
                    </div>
                    <button
                      type="submit"
                      disabled={seedingRecord}
                      className="inline-flex min-h-[36px] items-center rounded-md bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                    >
                      Create Subscription
                    </button>
                  </form>
                </div>
              )}

              {loadingWorkspace || loadingCustomerData ? (
                <p className="mt-4 text-sm text-slate-500">Loading orders...</p>
              ) : orders.length === 0 ? (
                <div className="mt-4 rounded-lg border border-dashed border-slate-200 bg-slate-50 p-6 text-center text-sm text-slate-600">
                  No orders found for this customer account.
                </div>
              ) : (
                <div
                  tabIndex={0}
                  role="region"
                  aria-label="Customer orders table"
                  className="mt-4 overflow-x-auto rounded-lg border border-slate-200"
                >
                  <table className="min-w-full border-separate border-spacing-0 text-left text-sm">
                    <caption className="sr-only">
                      Orders belonging to the active customer
                    </caption>
                    <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-600">
                      <tr>
                        <th scope="col" className="border-b border-slate-200 px-3 py-2.5">
                          Order #
                        </th>
                        <th scope="col" className="border-b border-slate-200 px-3 py-2.5">
                          Item
                        </th>
                        <th scope="col" className="border-b border-slate-200 px-3 py-2.5">
                          Amount
                        </th>
                        <th scope="col" className="border-b border-slate-200 px-3 py-2.5">
                          Status
                        </th>
                        <th scope="col" className="border-b border-slate-200 px-3 py-2.5">
                          Action
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 bg-white">
                      {orders.map((order) => {
                        const isSelected = selectedOrder?.id === order.id;
                        return (
                          <tr
                            key={order.id}
                            className={isSelected ? "bg-slate-50" : "hover:bg-slate-50/70"}
                          >
                            <th
                              scope="row"
                              className="whitespace-nowrap px-3 py-2.5 font-mono text-xs font-semibold text-slate-900"
                            >
                              <button
                                type="button"
                                onClick={() => setSelectedOrder(order)}
                                className="underline decoration-slate-300 underline-offset-2 hover:decoration-slate-700"
                              >
                                {order.order_number}
                              </button>
                            </th>
                            <td className="px-3 py-2.5 text-slate-700">
                              {order.item_name}
                            </td>
                            <td className="whitespace-nowrap px-3 py-2.5 font-mono text-xs tabular-nums text-slate-900">
                              {formatMoney(order.amount, order.currency)}
                            </td>
                            <td className="whitespace-nowrap px-3 py-2.5">
                              <StatusBadge value={order.status} />
                            </td>
                            <td className="whitespace-nowrap px-3 py-2.5">
                              <button
                                type="button"
                                onClick={() => {
                                  setSelectedOrder(order);
                                  setRefundOrderNumber(order.order_number);
                                  setRefundAmount(order.amount);
                                  setActiveTab("refund");
                                }}
                                className="rounded-md border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                              >
                                Request Refund
                              </button>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}

              {selectedOrder && (
                <div className="mt-4 grid gap-4 rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm sm:grid-cols-2 xl:grid-cols-4">
                  <div>
                    <span className="block text-xs font-medium text-slate-500">
                      Order Number
                    </span>
                    <span className="font-mono font-semibold text-slate-900">
                      {selectedOrder.order_number}
                    </span>
                  </div>
                  <div>
                    <span className="block text-xs font-medium text-slate-500">
                      Total Paid
                    </span>
                    <span className="font-mono font-semibold text-slate-900">
                      {formatMoney(selectedOrder.amount, selectedOrder.currency)}
                    </span>
                  </div>
                  <div>
                    <span className="block text-xs font-medium text-slate-500">
                      Delivered At
                    </span>
                    <span className="font-medium text-slate-800">
                      {formatTimestamp(selectedOrder.delivered_at)}
                    </span>
                  </div>
                  <div>
                    <span className="block text-xs font-medium text-slate-500">
                      Created At
                    </span>
                    <span className="font-medium text-slate-800">
                      {formatTimestamp(selectedOrder.created_at)}
                    </span>
                  </div>
                </div>
              )}
            </section>

            {/* Subscriptions Section */}
            <section className="flex min-w-0 flex-col rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
              <h2 className="text-lg font-semibold text-slate-900">
                Subscriptions
              </h2>
              <p className="text-sm text-slate-600">
                View active plans or request a cancellation.
              </p>

              {loadingWorkspace || loadingCustomerData ? (
                <p className="mt-4 text-sm text-slate-500">
                  Loading subscriptions...
                </p>
              ) : subscriptions.length === 0 ? (
                <div className="mt-4 rounded-lg border border-dashed border-slate-200 bg-slate-50 p-5 text-center text-sm text-slate-600">
                  No subscriptions found for this customer.
                </div>
              ) : (
                <div
                  tabIndex={0}
                  role="region"
                  aria-label="Customer subscriptions table"
                  className="mt-4 overflow-x-auto rounded-lg border border-slate-200"
                >
                  <table className="min-w-full border-separate border-spacing-0 text-left text-sm">
                    <caption className="sr-only">
                      Subscriptions belonging to the active customer
                    </caption>
                    <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-600">
                      <tr>
                        <th scope="col" className="border-b border-slate-200 px-3 py-2.5">
                          Subscription #
                        </th>
                        <th scope="col" className="border-b border-slate-200 px-3 py-2.5">
                          Plan
                        </th>
                        <th scope="col" className="border-b border-slate-200 px-3 py-2.5">
                          Amount
                        </th>
                        <th scope="col" className="border-b border-slate-200 px-3 py-2.5">
                          Status
                        </th>
                        <th scope="col" className="border-b border-slate-200 px-3 py-2.5">
                          Action
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 bg-white">
                      {subscriptions.map((sub) => (
                        <tr
                          key={sub.id}
                          className={
                            selectedSubscription?.id === sub.id
                              ? "bg-slate-50"
                              : "hover:bg-slate-50/70"
                          }
                        >
                          <th
                            scope="row"
                            className="whitespace-nowrap px-3 py-2.5 font-mono text-xs font-semibold text-slate-900"
                          >
                            <button
                              type="button"
                              onClick={() => setSelectedSubscription(sub)}
                              className="underline decoration-slate-300 underline-offset-2 hover:decoration-slate-700"
                            >
                              {sub.subscription_number}
                            </button>
                          </th>
                          <td className="px-3 py-2.5 text-slate-700">
                            {sub.plan_name}
                          </td>
                          <td className="whitespace-nowrap px-3 py-2.5 font-mono text-xs tabular-nums text-slate-900">
                            {formatMoney(sub.amount, sub.currency)}
                          </td>
                          <td className="whitespace-nowrap px-3 py-2.5">
                            <StatusBadge value={sub.status} />
                          </td>
                          <td className="whitespace-nowrap px-3 py-2.5">
                            <button
                              type="button"
                              onClick={() => {
                                setSelectedSubscription(sub);
                                setCancelSubNumber(sub.subscription_number);
                                setActiveTab("cancel");
                              }}
                              className="rounded-md border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                            >
                              Cancel Plan
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {selectedSubscription && (
                <div className="mt-4 grid gap-4 rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm sm:grid-cols-2 xl:grid-cols-4">
                  <div>
                    <span className="block text-xs font-medium text-slate-500">
                      Subscription
                    </span>
                    <span className="font-mono font-semibold text-slate-900">
                      {selectedSubscription.subscription_number}
                    </span>
                  </div>
                  <div>
                    <span className="block text-xs font-medium text-slate-500">
                      Plan
                    </span>
                    <span className="font-medium text-slate-800">
                      {selectedSubscription.plan_name}
                    </span>
                  </div>
                  <div>
                    <span className="block text-xs font-medium text-slate-500">
                      Cancel at Period End
                    </span>
                    <span className="font-medium text-slate-800">
                      {selectedSubscription.cancel_at_period_end ? "Yes" : "No"}
                    </span>
                  </div>
                  <div>
                    <span className="block text-xs font-medium text-slate-500">
                      Cancelled At
                    </span>
                    <span className="font-medium text-slate-800">
                      {formatTimestamp(selectedSubscription.cancelled_at)}
                    </span>
                  </div>
                </div>
              )}
            </section>
          </div>

          {/* Row 2: Prominent Requests Submission Section */}
          <section className="min-w-0 rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-4">
              <div className="flex items-center gap-2.5">
                <FileText
                  className="h-5 w-5 text-slate-700"
                  aria-hidden="true"
                />
                <h2 className="text-lg font-semibold text-slate-900">
                  Requests
                </h2>
              </div>
              <div className="flex w-full flex-wrap gap-2 sm:w-auto" role="tablist" aria-label="Request modes">
                {(
                  [
                    ["chat", "Submit a Request"],
                    ["refund", "Refund Request"],
                    ["cancel", "Cancellation Request"],
                  ] as const
                ).map(([id, label]) => (
                  <button
                    key={id}
                    type="button"
                    role="tab"
                    aria-selected={activeTab === id}
                    onClick={() => setActiveTab(id)}
                    className={`min-h-[40px] flex-1 rounded-lg px-4 py-2 text-center text-sm font-medium sm:flex-initial ${
                      activeTab === id
                        ? "bg-slate-900 text-white"
                        : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            {activeTab === "chat" && (
              <div className="mt-5 space-y-4">
                <div className="max-h-[420px] space-y-3 overflow-y-auto rounded-lg border border-slate-200 bg-slate-50 p-4">
                  {chatHistory.length === 0 ? (
                    <div className="text-sm text-slate-700">
                      <p className="font-medium text-slate-800">
                        Submit a Refund or Cancellation Request
                      </p>
                      </div>
                    ) : (
                      chatHistory.map((turn) => (
                        <div key={turn.id} className="space-y-2">
                          <div className="ml-auto max-w-[85%] rounded-lg bg-slate-900 px-3.5 py-2.5 text-sm text-white">
                            {turn.userMessage}
                          </div>
                          <div className="max-w-[92%] space-y-2 rounded-lg border border-slate-200 bg-white p-3.5 text-sm text-slate-800">
                            <div className="flex flex-wrap items-center gap-2">
                              <StatusBadge value={turn.run.status} />
                              {turn.run.policy_decision && (
                                <StatusBadge
                                  value={turn.run.policy_decision.outcome}
                                />
                              )}
                              {turn.run.execution_result && (
                                <StatusBadge
                                  value={turn.run.execution_result.overall_status}
                                />
                              )}
                            </div>
                            <p className="text-sm text-slate-900">
                              {turn.run.final_response ??
                                "Your request is awaiting reviewer approval."}
                            </p>
                            {turn.run.policy_decision && (
                              <div className="rounded-md border border-slate-200 bg-slate-50 p-2.5 text-xs text-slate-600">
                                <p className="font-medium text-slate-800">
                                  Decision details
                                </p>
                                <p className="mt-0.5">
                                  {explainPolicyInPlainLanguage(
                                    turn.run.policy_decision
                                  )}
                                </p>
                                <p className="mt-1 font-mono text-[11px] text-slate-500">
                                  Codes:{" "}
                                  {turn.run.policy_decision.reason_codes.join(", ")}
                                </p>
                              </div>
                            )}
                          </div>
                        </div>
                      ))
                    )}
                  </div>

                  <form
                    onSubmit={(e) => void handleChatSubmit(e)}
                    className="flex flex-col gap-2 sm:flex-row"
                  >
                    <label htmlFor="support-chat-input" className="sr-only">
                      Request Details
                    </label>
                    <input
                      id="support-chat-input"
                      name="message"
                      type="text"
                      value={chatInput}
                      onChange={(e) => setChatInput(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.nativeEvent.isComposing) return;
                      }}
                      placeholder="Describe your request. Include your order or subscription number."
                      className="block w-full min-h-[44px] flex-1 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm text-slate-900"
                    />
                    <button
                      type="submit"
                      disabled={submittingRequest || !selectedCustomerId}
                      className="inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60 sm:w-auto"
                    >
                      <Send className="h-4 w-4" aria-hidden="true" />
                      <span>{submittingRequest ? "Sending..." : "Send"}</span>
                    </button>
                  </form>
                </div>
              )}

              {activeTab === "refund" && (
                <form
                  onSubmit={(e) => void handleRefundFormSubmit(e)}
                  className="mt-5 space-y-4"
                  aria-label="Submit refund request"
                >
                  <div className="grid gap-4 md:grid-cols-3">
                    <div>
                      <label
                        htmlFor="refund-order-number"
                        className="block text-sm font-medium text-slate-700"
                      >
                        Order number
                      </label>
                      <input
                        id="refund-order-number"
                        type="text"
                        required
                        value={refundOrderNumber}
                        onChange={(e) => setRefundOrderNumber(e.target.value)}
                        placeholder="AC-1001"
                        className="mt-1.5 block w-full min-h-[44px] rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-sm"
                      />
                    </div>
                    <div>
                      <label
                        htmlFor="refund-amount"
                        className="block text-sm font-medium text-slate-700"
                      >
                        Refund amount (INR)
                      </label>
                      <input
                        id="refund-amount"
                        type="text"
                        required
                        inputMode="decimal"
                        value={refundAmount}
                        onChange={(e) => setRefundAmount(e.target.value)}
                        placeholder="1200.00"
                        className="mt-1.5 block w-full min-h-[44px] rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-sm"
                      />
                    </div>
                    <div>
                      <label
                        htmlFor="refund-reason"
                        className="block text-sm font-medium text-slate-700"
                      >
                        Reason (optional)
                      </label>
                      <input
                        id="refund-reason"
                        type="text"
                        value={refundReason}
                        onChange={(e) => setRefundReason(e.target.value)}
                        placeholder="Item arrived damaged"
                        className="mt-1.5 block w-full min-h-[44px] rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-sm"
                      />
                    </div>
                  </div>
                  <button
                    type="submit"
                    disabled={submittingRequest || !selectedCustomerId}
                    className="inline-flex min-h-[44px] w-full items-center justify-center rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60 sm:w-auto"
                  >
                    {submittingRequest ? "Submitting..." : "Submit Refund Request"}
                  </button>
                </form>
              )}

              {activeTab === "cancel" && (
                <form
                  onSubmit={(e) => void handleCancelFormSubmit(e)}
                  className="mt-5 space-y-4"
                  aria-label="Submit subscription cancellation request"
                >
                  <div className="grid gap-4 md:grid-cols-2">
                    <div>
                      <label
                        htmlFor="cancel-sub-number"
                        className="block text-sm font-medium text-slate-700"
                      >
                        Subscription number
                      </label>
                      <input
                        id="cancel-sub-number"
                        type="text"
                        required
                        value={cancelSubNumber}
                        onChange={(e) => setCancelSubNumber(e.target.value)}
                        placeholder="SUB-1001"
                        className="mt-1.5 block w-full min-h-[44px] rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-sm"
                      />
                    </div>
                    <div>
                      <label
                        htmlFor="cancel-reason"
                        className="block text-sm font-medium text-slate-700"
                      >
                        Reason (optional)
                      </label>
                      <input
                        id="cancel-reason"
                        type="text"
                        value={cancelReason}
                        onChange={(e) => setCancelReason(e.target.value)}
                        placeholder="No longer needed"
                        className="mt-1.5 block w-full min-h-[44px] rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-sm"
                      />
                    </div>
                  </div>
                  <div className="flex items-center gap-2.5">
                    <input
                      id="cancel-immediate"
                      type="checkbox"
                      checked={cancelImmediate}
                      onChange={(e) => setCancelImmediate(e.target.checked)}
                      className="h-4 w-4 rounded border-slate-300"
                    />
                    <label
                      htmlFor="cancel-immediate"
                      className="text-sm text-slate-700"
                    >
                      Request immediate cancellation (some plans require
                      reviewer approval)
                    </label>
                  </div>
                  <button
                    type="submit"
                    disabled={submittingRequest || !selectedCustomerId}
                    className="inline-flex min-h-[44px] w-full items-center justify-center rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60 sm:w-auto"
                  >
                    {submittingRequest
                      ? "Submitting..."
                      : "Submit Cancellation Request"}
                  </button>
                </form>
              )}
          </section>

          {/* Row 3: Request Status Tracker & Request Processing Timeline side by side */}
          <div className="grid gap-6 lg:grid-cols-12">
            <section className="min-w-0 rounded-xl border border-slate-200 bg-white p-5 sm:p-6 lg:col-span-5">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <h2 className="text-lg font-semibold text-slate-900">
                    Request Status Tracker
                  </h2>
                  <p className="text-sm text-slate-600">
                    Track submitted refund and cancellation requests.
                  </p>
                </div>
                {selectedThread && (
                  <button
                    type="button"
                    onClick={() => void handleRefreshSelectedThread()}
                    className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
                  >
                    <RefreshCw className="h-4 w-4" aria-hidden="true" />
                    <span>Sync</span>
                  </button>
                )}
              </div>

              {loadingWorkspace || loadingCustomerData ? (
                <p className="mt-4 text-sm text-slate-500">Loading requests...</p>
              ) : threads.length === 0 ? (
                <div className="mt-4 rounded-lg border border-dashed border-slate-200 bg-slate-50 p-6 text-center text-sm text-slate-600">
                  No requests submitted yet. Submit a request to get started.
                </div>
              ) : (
                <ul className="mt-4 space-y-2.5">
                  {threads.map((thread) => {
                    const active = selectedThread?.thread_id === thread.thread_id;
                    return (
                      <li key={thread.thread_id}>
                        <button
                          type="button"
                          onClick={() => setSelectedThread(thread)}
                          className={`w-full rounded-lg border p-3.5 text-left transition-colors ${
                            active
                              ? "border-slate-900 bg-slate-50"
                              : "border-slate-200 bg-white hover:bg-slate-50"
                          }`}
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="font-mono text-xs font-semibold text-slate-900 sm:text-sm">
                              {thread.thread_id}
                            </span>
                            <div className="flex flex-wrap gap-1.5">
                              <StatusBadge value={thread.status} />
                              {thread.approval_status !== "not_required" && (
                                <StatusBadge value={thread.approval_status} />
                              )}
                            </div>
                          </div>
                          <p className="mt-2 line-clamp-2 text-sm text-slate-700">
                            {thread.customer_request ?? "Customer request"}
                          </p>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>

            <section className="min-w-0 rounded-xl border border-slate-200 bg-white p-5 sm:p-6 lg:col-span-7">
              <h2 className="text-lg font-semibold text-slate-900">
                Request Processing Timeline
              </h2>
              <p className="mb-4 text-sm text-slate-600">
                Track the processing stages of your request.
              </p>

              {selectedThread ? (
                <div className="space-y-4">
                  <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono font-semibold text-slate-900">
                        {selectedThread.thread_id}
                      </span>
                      <div className="flex flex-wrap gap-1.5">
                        {selectedThread.policy_decision && (
                          <StatusBadge
                            value={selectedThread.policy_decision.outcome}
                          />
                        )}
                        {selectedThread.execution_result && (
                          <StatusBadge
                            value={selectedThread.execution_result.overall_status}
                          />
                        )}
                      </div>
                    </div>
                    {selectedThread.policy_decision && (
                      <p className="mt-2 text-slate-700">
                        {explainPolicyInPlainLanguage(
                          selectedThread.policy_decision
                        )}
                      </p>
                    )}
                  </div>

                  <WorkflowTimeline run={selectedThread} />
                </div>
              ) : (
                <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-6 text-center text-sm text-slate-600">
                  Select or submit a request to track its processing stages.
                </div>
              )}
            </section>
          </div>
      </main>

      <AppFooter />
    </div>
  );
}
