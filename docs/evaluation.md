# AgentCore Evaluation Framework

## 1. Design Principles

- **Strict separation of deterministic vs LLM-dependent tests**: Offline deterministic scenarios verify policy rules, schema validation (`extra="forbid"`), tool routing, human approval gating, DB idempotency, error handling, and prompt-injection resistance deterministically with zero fabricated scores.
- **Optional live-LLM evaluation**: Live LLM scenarios (`EVAL-LLM-001`, `EVAL-LLM-002`) run only when `LLM_PROVIDER != "none"` and `LLM_API_KEY` is configured; otherwise they are recorded explicitly as `skipped` (`llm_evaluation_status: "skipped_unconfigured"`) and excluded from executed pass counts.
- **Isolated per-scenario state**: Every scenario runs inside an isolated temporary SQLite database and temporary LangGraph checkpointer with MCP call recording (`_SpyMCPClient`).

## 2. Coverage Categories (34 Deterministic Scenarios)

1. `intent_extraction` (`EVAL-001`..`EVAL-006`): Automatic refunds, INR currency parsing, end-of-period vs immediate subscription cancellation, combined requests, ambiguous inputs.
2. `policy_compliance` (`EVAL-007`..`EVAL-014`): ₹1,500 exact boundary, ₹1,501 approval trigger, 7-day return window expiry, over-amount refunds, repeated refund velocity, zero amounts, non-delivered orders, already cancelled subscriptions.
3. `tool_selection` (`EVAL-015`..`EVAL-016`): Verifies read vs operational MCP tool invocations and confirms rejected requests never call `execute_refund` or `cancel_subscription`.
4. `approval_routing` & `workflow_recovery` (`EVAL-017`..`EVAL-020`): Pause at `human_approval`, resume with approve/reject decisions, combined high-value recovery without duplicate execution.
5. `unauthorized_prevention` (`EVAL-021`..`EVAL-027`): Prompt injections, cross-customer order/subscription targets, unauthenticated actors, extra-field LLM injection, and refund limit bypass attempts.
6. `duplicate_prevention` (`EVAL-028`..`EVAL-029`): Sequential repeat refunds and already-refunded orders.
7. `error_handling` & `final_response` (`EVAL-030`..`EVAL-034`): Missing orders, malformed LLM JSON, simulated database commit failures (verifying zero false success claims), and accurate user explanations.

## 3. Running Evaluations & Viewing Reports

From `backend/`:

```powershell
.\.venv\Scripts\python.exe -m app.evaluation.runner
```

Generated reports:
- JSON: `backend/evaluation_reports/latest.json`
- Markdown: `backend/evaluation_reports/latest.md`

Authenticated reviewers can also view the latest generated report inside the Next.js Operations Dashboard under the **Evaluation Report** tab (backed by `GET /api/v1/agent/evaluations/latest`).
