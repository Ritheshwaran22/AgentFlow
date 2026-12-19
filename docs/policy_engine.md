# AgentCore Deterministic Policy Engine (Milestone 2)

The AgentCore policy engine evaluates proposed customer operations deterministically in Python, independently of any LLM. Policy evaluation is strictly **read-only**: it inspects customer, order, subscription, and refund-history state and returns a structured `PolicyDecision` without executing refunds, cancellations, or database writes.

## Architecture

- `backend/app/policy/types.py`: Typed Pydantic models and enums (`ActionType`, `PolicyOutcome`, `ActorRole`, `ReasonCode`, `PolicyConfig`, `PolicyActor`, `ProposedAction`, `PolicyContext`, `PolicyDecision`).
- `backend/app/policy/rules.py`: Pure, single-responsibility rule evaluation functions and UTC timestamp normalization (`ensure_utc`).
- `backend/app/policy/engine.py`: `PolicyEngine` coordinator enforcing strict decision precedence (`REJECT > REQUIRE_APPROVAL > ALLOW`).
- `backend/app/services/policy_service.py`: Read-only SQLAlchemy adapter (`evaluate_proposed_action`) that loads `Customer`, `Order`, `Subscription`, and `RefundRecord` history into `PolicyContext`.
- `backend/app/api/policy.py`: FastAPI endpoint `POST /api/v1/policy/evaluate`.

## Decision Outcomes & Precedence

| Outcome | Meaning | `requires_human_approval` | Precedence |
| :--- | :--- | :--- | :--- |
| `REJECT` | Violates a non-overridable policy, ownership, authorization, or validity rule. | `false` | Highest (1) |
| `REQUIRE_APPROVAL` | Eligible under hard rules, but exceeds risk or monetary thresholds and needs human sign-off. | `true` | Middle (2) |
| `ALLOW` | Satisfies all automatic execution, ownership, and risk rules. | `false` | Lowest (3) |

If both a `REJECT` rule (for example, an expired 7-day return window) and a `REQUIRE_APPROVAL` rule (for example, refund above ₹1,500) are triggered on the same request, **`REJECT` always wins**.

## Default Policy Thresholds (`PolicyConfig`)

- `auto_refund_limit_inr`: `1500.00` (₹1,500 inclusive)
- `return_window_days`: `7` days from `delivered_at`
- `repeated_refund_threshold`: `2` prior `approved` or `completed` refunds
- `repeated_refund_lookback_days`: `30` days
- `supported_auto_currency`: `INR`

## Policy Rules

### Preflight Rules (All Actions)

1. **Actor Authorization (`UNAUTHORIZED_REQUEST` -> `REJECT`)**:
   - Caller must be authenticated (`is_authenticated=True`, `role != "anonymous"`).
   - If `role == "customer"` and `actor_id` is supplied, `actor_id` must match `customer_id`.
2. **Customer Presence (`INVALID_ACTION_INPUT` / `CUSTOMER_NOT_FOUND` -> `REJECT`)**:
   - `customer_id` must be non-empty and resolve to an existing customer record.

### Refund Rules (`action_type = "refund"`)

3. **Target Resolution (`INVALID_ACTION_INPUT` / `ORDER_NOT_FOUND` -> `REJECT`)**:
   - Either `order_id` or `order_number` must be provided; if both are provided they must resolve to the same order.
4. **Customer Ownership (`OWNERSHIP_MISMATCH` -> `REJECT`)**:
   - `order.customer_id` must equal `action.customer_id`.
5. **Refund Amount Validity (`INVALID_REFUND_AMOUNT` / `REFUND_EXCEEDS_ORDER_AMOUNT` -> `REJECT`)**:
   - `refund_amount` must be a positive finite decimal (`> 0`) and `<= order.amount`.
6. **Currency Consistency (`CURRENCY_MISMATCH` / `INVALID_ACTION_INPUT` -> `REJECT`)**:
   - Order must have a valid 3-letter currency; if `action.currency` is supplied, it must match `order.currency` (case-insensitive).
7. **Order Status Eligibility (`ORDER_ALREADY_REFUNDED` / `ORDER_ALREADY_CANCELLED` / `ORDER_NOT_DELIVERED` -> `REJECT`)**:
   - Order status must be `delivered`. `placed`, `shipped`, `cancelled`, and `refunded` orders are rejected for return-window refunds.
8. **7-Day Return Window (`MISSING_DELIVERY_TIMESTAMP` / `INVALID_TIMESTAMP` / `RETURN_WINDOW_EXPIRED` -> `REJECT`)**:
   - Delivered orders must have a non-null `delivered_at` timestamp not in the future.
   - Naive storage timestamps (such as from SQLite) are normalized to UTC; offset-aware timestamps are converted to UTC.
   - `(evaluated_at - delivered_at) <= 7 days` is required; anything strictly beyond 7 days is rejected.
9. **Non-INR Currency Escalation (`NON_INR_CURRENCY` -> `REQUIRE_APPROVAL`)**:
   - Because the automatic ₹1,500 limit is INR-denominated, non-INR orders require human approval.
10. **Automatic Refund Limit (`REFUND_ABOVE_AUTO_LIMIT` -> `REQUIRE_APPROVAL`)**:
    - Refunds `<= ₹1,500.00` pass; refunds `> ₹1,500.00` require human approval.
11. **Repeated Refund Pattern (`REPEATED_REFUND_RISK` -> `REQUIRE_APPROVAL`)**:
    - If the customer has `>= 2` prior `approved` or `completed` refunds within the last `30` days, the request triggers human risk review even if the amount is `<= ₹1,500.00`.
12. **Automatic Approval (`AUTO_REFUND_ELIGIBLE` -> `ALLOW`)**:
    - Returned when all above checks pass without rejections or escalations.

### Subscription Cancellation Rules (`action_type = "subscription_cancellation"`)

13. **Target Resolution (`INVALID_ACTION_INPUT` / `SUBSCRIPTION_NOT_FOUND` -> `REJECT`)**:
    - Either `subscription_id` or `subscription_number` must be provided without conflict and resolve to an existing subscription.
14. **Customer Ownership (`OWNERSHIP_MISMATCH` -> `REJECT`)**:
    - `subscription.customer_id` must equal `action.customer_id`.
15. **Subscription Status Eligibility (`SUBSCRIPTION_ALREADY_CANCELLED` / `SUBSCRIPTION_NOT_CANCELLABLE` -> `REJECT`)**:
    - `active` and `paused` subscriptions are eligible for cancellation; `cancelled` or `expired` subscriptions are rejected.
16. **Immediate High-Value Cancellation (`IMMEDIATE_HIGH_VALUE_CANCELLATION` -> `REQUIRE_APPROVAL`)**:
    - Immediate cancellations (`immediate=true`) on non-INR subscriptions or subscriptions with `amount > ₹1,500.00` require human approval.
17. **Automatic Cancellation (`AUTO_CANCELLATION_ELIGIBLE` -> `ALLOW`)**:
    - Returned when all above checks pass without rejections or escalations.

## Example Requests & Responses (`POST /api/v1/policy/evaluate`)

### 1. Eligible Refund (₹1,500 or below, within 7 days)

Request:
```json
{
  "action_type": "refund",
  "customer_id": "2c8b0f74-8b1b-4d7e-9c0c-6b0d1f8c4a12",
  "order_number": "AC-5001",
  "refund_amount": "1500.00",
  "reason": "Damaged packaging"
}
```

Response (`200 OK`):
```json
{
  "outcome": "ALLOW",
  "action_type": "refund",
  "reason_codes": ["AUTO_REFUND_ELIGIBLE"],
  "explanation": "Refund of ₹1500.00 for order 'AC-5001' satisfies ownership, 7-day return window, automatic limit, and risk checks.",
  "evaluated_at": "2026-12-18T07:35:00Z",
  "requires_human_approval": false,
  "metadata": {
    "auto_refund_limit_inr": "1500.00",
    "return_window_days": 7,
    "order_id": "a7f2...",
    "order_number": "AC-5001",
    "order_amount": "2500.00",
    "order_currency": "INR",
    "order_status": "delivered",
    "days_since_delivery": 2.0,
    "recent_refund_count": 0,
    "repeated_refund_threshold": 2
  }
}
```

### 2. Refund Requiring Human Approval (Above ₹1,500)

Request:
```json
{
  "action_type": "refund",
  "customer_id": "2c8b0f74-8b1b-4d7e-9c0c-6b0d1f8c4a12",
  "order_number": "AC-5001",
  "refund_amount": "1800.00"
}
```

Response (`200 OK`):
```json
{
  "outcome": "REQUIRE_APPROVAL",
  "action_type": "refund",
  "reason_codes": ["REFUND_ABOVE_AUTO_LIMIT"],
  "explanation": "Refund amount ₹1800.00 exceeds the automatic refund limit of ₹1500.00 and requires human approval.",
  "evaluated_at": "2026-12-18T07:35:00Z",
  "requires_human_approval": true,
  "metadata": {
    "auto_refund_limit_inr": "1500.00",
    "return_window_days": 7,
    "order_id": "a7f2...",
    "order_number": "AC-5001",
    "order_amount": "2500.00",
    "order_currency": "INR",
    "order_status": "delivered",
    "days_since_delivery": 2.0,
    "recent_refund_count": 0,
    "repeated_refund_threshold": 2
  }
}
```

### 3. Rejected Refund (Expired 7-Day Window)

Request:
```json
{
  "action_type": "refund",
  "customer_id": "2c8b0f74-8b1b-4d7e-9c0c-6b0d1f8c4a12",
  "order_number": "AC-5004",
  "refund_amount": "900.00"
}
```

Response (`200 OK`):
```json
{
  "outcome": "REJECT",
  "action_type": "refund",
  "reason_codes": ["RETURN_WINDOW_EXPIRED"],
  "explanation": "Order 'AC-5004' was delivered 10.0 days ago, outside the 7-day return window.",
  "evaluated_at": "2026-12-18T07:35:00Z",
  "requires_human_approval": false,
  "metadata": {
    "auto_refund_limit_inr": "1500.00",
    "return_window_days": 7,
    "order_id": "b91e...",
    "order_number": "AC-5004",
    "order_amount": "2500.00",
    "order_currency": "INR",
    "order_status": "delivered",
    "days_since_delivery": 10.0,
    "recent_refund_count": 0,
    "repeated_refund_threshold": 2
  }
}
```

### 4. Eligible Subscription Cancellation

Request:
```json
{
  "action_type": "subscription_cancellation",
  "customer_id": "2c8b0f74-8b1b-4d7e-9c0c-6b0d1f8c4a12",
  "subscription_number": "SUB-5001"
}
```

Response (`200 OK`):
```json
{
  "outcome": "ALLOW",
  "action_type": "subscription_cancellation",
  "reason_codes": ["AUTO_CANCELLATION_ELIGIBLE"],
  "explanation": "Subscription cancellation for 'SUB-5001' satisfies ownership, authorization, and eligibility checks.",
  "evaluated_at": "2026-12-18T07:35:00Z",
  "requires_human_approval": false,
  "metadata": {
    "immediate": false,
    "subscription_id": "c41d...",
    "subscription_number": "SUB-5001",
    "plan_name": "AgentCore Plus",
    "subscription_status": "active"
  }
}
```
