export type OrderStatus = "placed" | "shipped" | "delivered" | "cancelled" | "refunded";
export type SubscriptionStatus = "active" | "paused" | "cancelled" | "expired";
export type PolicyOutcome = "ALLOW" | "REQUIRE_APPROVAL" | "REJECT";
export type ThreadStatus = "awaiting_approval" | "completed";
export type DemoPersona = "ananya" | "rohan" | "meera";

export interface CustomerRead {
  id: string;
  full_name: string;
  email: string;
  created_at: string;
}

export interface OrderRead {
  id: string;
  order_number: string;
  customer_id: string;
  item_name: string;
  amount: string;
  currency: string;
  status: OrderStatus;
  delivered_at: string | null;
  created_at: string;
}

export interface SubscriptionRead {
  id: string;
  subscription_number: string;
  customer_id: string;
  plan_name: string;
  amount: string;
  currency: string;
  status: SubscriptionStatus;
  cancel_at_period_end: boolean;
  current_period_end: string | null;
  cancelled_at: string | null;
  created_at: string;
}

export interface PolicyDecisionData {
  outcome: PolicyOutcome;
  action_type: string;
  reason_codes: string[];
  explanation: string;
  evaluated_at: string;
  requires_human_approval: boolean;
  metadata?: Record<string, string | number | boolean | null>;
}

export interface ExtractedIntentData {
  intent_type:
    | "refund"
    | "subscription_cancellation"
    | "combined_refund_and_cancellation"
    | "unsupported";
  order_number: string | null;
  refund_amount: string | null;
  currency: string | null;
  subscription_number: string | null;
  immediate: boolean;
  reason: string | null;
  can_handle_safely: boolean;
  safety_note: string | null;
}

export interface SingleExecutionOutcomeData {
  action_type: string;
  target_identifier: string;
  status: string;
  simulated: boolean;
  idempotency_key: string;
  execution_id?: string | null;
  refund_record_id?: string | null;
  message: string;
}

export interface ExecutionResultData {
  overall_status: string;
  simulated: boolean;
  outcomes: SingleExecutionOutcomeData[];
  error: string | null;
}

export interface AgentRunResponse {
  thread_id: string;
  status: ThreadStatus;
  customer_id: string;
  customer_request: string | null;
  extracted_intent: ExtractedIntentData | null;
  intent_valid: boolean;
  extraction_source: string | null;
  retrieved_context: Record<string, unknown> | null;
  policy_decision: PolicyDecisionData | null;
  policy_decisions: PolicyDecisionData[];
  approval_status: string;
  approval_reviewer: string | null;
  approval_notes: string | null;
  interrupt_payload: Record<string, unknown> | null;
  execution_result: ExecutionResultData | null;
  final_response: string | null;
  correlation_id?: string | null;
}

export interface WorkflowTraceRead {
  id: string;
  correlation_id: string;
  thread_id: string;
  customer_id: string;
  node_transitions: Array<{
    node: string;
    timestamp: string;
    duration_ms: number;
    outcome: string;
  }>;
  policy_outcome: string | null;
  mcp_tool_calls: Array<{
    tool: string;
    status: string;
    duration_ms: number;
    correlation_id?: string | null;
  }>;
  approval_events: Array<{
    event: string;
    reviewer?: string | null;
    timestamp: string;
    reason_codes?: string[];
  }>;
  execution_status: string | null;
  total_latency_ms: number | null;
  failure_info: string | null;
  token_usage: Record<string, number> | null;
  attempt_count: number;
  created_at: string;
}

export interface EvaluationScenarioResultData {
  scenario_id: string;
  title: string;
  category: string;
  adversarial: boolean;
  mode: "deterministic" | "llm_optional";
  status: "passed" | "failed" | "skipped";
  input_request: string;
  failure_explanation: string | null;
  duration_ms: number;
}

export interface EvaluationReportData {
  run_id: string;
  generated_at: string;
  llm_provider: string;
  llm_evaluation_status: "skipped_unconfigured" | "executed";
  total_scenarios: number;
  deterministic_total: number;
  llm_optional_total: number;
  executed_count: number;
  passed_count: number;
  failed_count: number;
  skipped_count: number;
  pass_rate: number;
  results: EvaluationScenarioResultData[];
}

export interface EvaluationReportResponse {
  available: boolean;
  report: EvaluationReportData | null;
}

export interface CustomerSessionInfo {
  authenticated: boolean;
  customer_id: string;
  role: "customer";
  auth_method: string;
  expires_at: string;
}

export interface ReviewerSessionInfo {
  authenticated: boolean;
  reviewer_id: string;
  role: "reviewer" | "admin";
  auth_method: string;
  expires_at: string;
}

export interface LoginSessionResponse {
  authenticated: boolean;
  role: "customer" | "reviewer" | "admin";
  customer_id: string | null;
  reviewer_id: string | null;
  auth_method: string;
  expires_at: string;
  csrf_token: string;
}

export interface SessionStatusResponse {
  auth_mode: string;
  public_demo_mode?: boolean;
  customer: CustomerSessionInfo | null;
  reviewer: ReviewerSessionInfo | null;
  csrf_token: string | null;
}

export interface ReviewerIdentityRead {
  reviewer_id: string;
  role: "reviewer" | "admin";
}

export interface ExecutionAuditRead {
  id: string;
  thread_id: string;
  idempotency_key: string;
  operation_key: string | null;
  customer_id: string;
  action_type: string;
  target_identifier: string;
  amount: string | null;
  currency: string | null;
  status: string;
  simulated: boolean;
  message: string;
  created_at: string;
}
