import type {
  AgentRunResponse,
  CustomerRead,
  DemoPersona,
  EvaluationReportResponse,
  ExecutionAuditRead,
  LoginSessionResponse,
  OrderRead,
  OrderStatus,
  SessionStatusResponse,
  SubscriptionRead,
  SubscriptionStatus,
  WorkflowTraceRead,
} from "./types";

export interface CustomerAuthContext {
  customerId?: string;
}

let cachedCsrfToken: string | null = null;

function readCsrfFromDocumentCookie(): string | null {
  if (typeof document === "undefined") return null;
  const pairs = document.cookie.split(";");
  for (const part of pairs) {
    const trimmed = part.trim();
    if (trimmed.startsWith("agentcore_csrf=")) {
      return decodeURIComponent(trimmed.slice("agentcore_csrf=".length));
    }
  }
  return null;
}

function getActiveCsrfToken(): string | null {
  return readCsrfFromDocumentCookie() ?? cachedCsrfToken;
}

function buildCustomerHeaders(auth?: CustomerAuthContext): Record<string, string> {
  const out: Record<string, string> = {};
  if (auth?.customerId?.trim()) {
    out["X-Customer-Id"] = auth.customerId.trim();
  }
  return out;
}

const CONFIGURED_API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000"
).replace(/\/$/, "");

function resolveApiBaseUrl(): string {
  if (typeof window === "undefined" || process.env.NEXT_PUBLIC_DIRECT_API_ACCESS === "true") {
    return CONFIGURED_API_BASE_URL;
  }
  // Use same-origin relative URLs in the browser (proxied via Next.js rewrites or edge proxy)
  // so HttpOnly + SameSite=Lax cookies persist identically on both localhost and 127.0.0.1.
  return "";
}

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const apiBaseUrl = resolveApiBaseUrl();
  const headers = new Headers(init.headers);
  const method = (init.method ?? "GET").toUpperCase();
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = getActiveCsrfToken();
    if (csrf && !headers.has("X-CSRF-Token")) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl}${path}`, {
      ...init,
      headers,
      credentials: "include",
      cache: "no-store",
    });
  } catch {
    throw new ApiError(
      0,
      `Unable to reach AgentCore API${apiBaseUrl ? ` at ${apiBaseUrl}` : ""}. Confirm the FastAPI server is running.`
    );
  }

  if (!response.ok) {
    let detail = `Request failed with HTTP ${response.status}.`;
    let parsedJsonError = false;
    try {
      const payload = (await response.json()) as { detail?: unknown };
      if (typeof payload.detail === "string") {
        detail = payload.detail;
        parsedJsonError = true;
      } else if (Array.isArray(payload.detail) && payload.detail.length > 0) {
        detail = payload.detail
          .map((item) =>
            typeof item === "object" && item && "msg" in item
              ? String((item as { msg: unknown }).msg)
              : JSON.stringify(item)
          )
          .join("; ");
        parsedJsonError = true;
      }
    } catch {
      // Ignore invalid JSON error bodies
    }

    if (!parsedJsonError && response.status >= 500) {
      detail = `AgentCore API returned HTTP ${response.status}. Confirm the FastAPI server is running.`;
    }

    if (response.status === 401) {
      detail =
        detail ||
        "Session expired or authentication required (HTTP 401). Please sign in again.";
    } else if (response.status === 403) {
      detail =
        detail || "Access forbidden: you are not authorized for this resource (HTTP 403).";
    } else if (response.status === 404) {
      detail = detail || "Requested record was not found (HTTP 404).";
    } else if (response.status === 409) {
      detail = detail || "Operation conflicts with current record state (HTTP 409).";
    }
    throw new ApiError(response.status, detail);
  }

  return (await response.json()) as T;
}

export function checkHealth(): Promise<{ status: string; service: string }> {
  return apiRequest("/health");
}

export async function getSessionStatus(): Promise<SessionStatusResponse> {
  const res = await apiRequest<SessionStatusResponse>("/api/v1/auth/session");
  cachedCsrfToken = res.csrf_token;
  return res;
}

export async function loginReviewerSession(token: string): Promise<LoginSessionResponse> {
  const res = await apiRequest<LoginSessionResponse>("/api/v1/auth/reviewer/login", {
    method: "POST",
    body: JSON.stringify({ token }),
  });
  cachedCsrfToken = res.csrf_token;
  return res;
}

export async function logoutReviewerSession(): Promise<void> {
  await apiRequest("/api/v1/auth/reviewer/logout", { method: "POST" });
  const fresh = await getSessionStatus().catch(() => null);
  cachedCsrfToken = fresh?.csrf_token ?? null;
}

export async function loginCustomerSession(payload: {
  token?: string;
  customer_id?: string;
}): Promise<LoginSessionResponse> {
  const res = await apiRequest<LoginSessionResponse>("/api/v1/auth/customer/login", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  cachedCsrfToken = res.csrf_token;
  return res;
}

export async function startPublicDemoSession(
  persona: DemoPersona = "ananya"
): Promise<LoginSessionResponse> {
  const res = await apiRequest<LoginSessionResponse>("/api/v1/auth/demo/session", {
    method: "POST",
    body: JSON.stringify({ persona }),
  });
  cachedCsrfToken = res.csrf_token;
  return res;
}

export async function resetPublicDemoSession(
  persona: DemoPersona = "ananya"
): Promise<LoginSessionResponse> {
  const res = await apiRequest<LoginSessionResponse>("/api/v1/auth/demo/reset", {
    method: "POST",
    body: JSON.stringify({ persona }),
  });
  cachedCsrfToken = res.csrf_token;
  return res;
}

export async function logoutCustomerSession(): Promise<void> {
  await apiRequest("/api/v1/auth/customer/logout", { method: "POST" });
  const fresh = await getSessionStatus().catch(() => null);
  cachedCsrfToken = fresh?.csrf_token ?? null;
}

export function listCustomers(
  auth?: CustomerAuthContext
): Promise<CustomerRead[]> {
  return apiRequest("/api/v1/customers", {
    headers: buildCustomerHeaders(auth),
  });
}

export function createCustomer(
  payload: {
    full_name: string;
    email: string;
  },
  auth?: CustomerAuthContext
): Promise<CustomerRead> {
  return apiRequest("/api/v1/customers", {
    method: "POST",
    headers: buildCustomerHeaders(auth),
    body: JSON.stringify(payload),
  });
}

export function listOrders(
  customerId: string,
  auth?: CustomerAuthContext
): Promise<OrderRead[]> {
  return apiRequest(
    `/api/v1/orders?customer_id=${encodeURIComponent(customerId)}`,
    { headers: buildCustomerHeaders({ ...auth, customerId }) }
  );
}

export function createOrder(
  payload: {
    order_number: string;
    customer_id: string;
    item_name: string;
    amount: string;
    currency?: string;
    status?: OrderStatus;
    delivered_at?: string | null;
  },
  auth?: CustomerAuthContext
): Promise<OrderRead> {
  return apiRequest("/api/v1/orders", {
    method: "POST",
    headers: buildCustomerHeaders({ ...auth, customerId: payload.customer_id }),
    body: JSON.stringify(payload),
  });
}

export function listSubscriptions(
  customerId: string,
  auth?: CustomerAuthContext
): Promise<SubscriptionRead[]> {
  return apiRequest(
    `/api/v1/subscriptions?customer_id=${encodeURIComponent(customerId)}`,
    { headers: buildCustomerHeaders({ ...auth, customerId }) }
  );
}

export function createSubscription(
  payload: {
    subscription_number: string;
    customer_id: string;
    plan_name: string;
    amount: string;
    currency?: string;
    status?: SubscriptionStatus;
  },
  auth?: CustomerAuthContext
): Promise<SubscriptionRead> {
  return apiRequest("/api/v1/subscriptions", {
    method: "POST",
    headers: buildCustomerHeaders({ ...auth, customerId: payload.customer_id }),
    body: JSON.stringify(payload),
  });
}

export function submitAgentRequest(
  payload: {
    customer_id: string;
    message: string;
    thread_id?: string;
  },
  auth?: CustomerAuthContext
): Promise<AgentRunResponse> {
  return apiRequest("/api/v1/agent/requests", {
    method: "POST",
    headers: buildCustomerHeaders({ ...auth, customerId: payload.customer_id }),
    body: JSON.stringify(payload),
  });
}

export function listCustomerThreads(
  customerId: string,
  auth?: CustomerAuthContext
): Promise<AgentRunResponse[]> {
  return apiRequest(
    `/api/v1/agent/threads?customer_id=${encodeURIComponent(customerId)}`,
    { headers: buildCustomerHeaders({ ...auth, customerId }) }
  );
}

export function getThreadStatus(
  threadId: string,
  auth?: CustomerAuthContext
): Promise<AgentRunResponse> {
  return apiRequest(`/api/v1/agent/threads/${encodeURIComponent(threadId)}`, {
    headers: buildCustomerHeaders(auth),
  });
}

export function listAllThreads(
  status?: "awaiting_approval" | "completed"
): Promise<AgentRunResponse[]> {
  const query = status ? `?status=${encodeURIComponent(status)}` : "";
  return apiRequest(`/api/v1/agent/threads${query}`);
}

export function listExecutionAudit(): Promise<ExecutionAuditRead[]> {
  return apiRequest("/api/v1/agent/executions");
}

export function getWorkflowTrace(threadId: string): Promise<WorkflowTraceRead> {
  return apiRequest(`/api/v1/agent/traces/${encodeURIComponent(threadId)}`);
}

export function getLatestEvaluationReport(): Promise<EvaluationReportResponse> {
  return apiRequest("/api/v1/agent/evaluations/latest");
}

export function submitApprovalDecision(
  threadId: string,
  payload: { approved: boolean; notes?: string }
): Promise<AgentRunResponse> {
  return apiRequest(
    `/api/v1/agent/threads/${encodeURIComponent(threadId)}/approval`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

export function restoreOperationsDemoData(): Promise<{
  restored: boolean;
  seeded_records: number;
  baseline_threads: number;
}> {
  return apiRequest("/api/v1/agent/demo/restore", {
    method: "POST",
  });
}
