import type { PolicyDecisionData } from "./types";

export function formatMoney(amount: string | number | null, currency = "INR"): string {
  if (amount === null || amount === undefined || amount === "") {
    return "—";
  }
  const num = Number(amount);
  if (!Number.isFinite(num)) {
    return `${currency} ${amount}`;
  }
  if (currency.toUpperCase() === "INR") {
    return new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency: "INR",
      minimumFractionDigits: 2,
    }).format(num);
  }
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: currency.toUpperCase(),
    minimumFractionDigits: 2,
  }).format(num);
}

export function formatTimestamp(value: string | null | undefined): string {
  if (!value) {
    return "—";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

const REASON_EXPLANATIONS: Record<string, string> = {
  AUTO_REFUND_ELIGIBLE:
    "Your refund meets our 7-day return window and ₹1,500 automatic approval threshold.",
  AUTO_CANCELLATION_ELIGIBLE:
    "Your subscription is active and eligible for immediate automatic cancellation.",
  REFUND_ABOVE_AUTO_LIMIT:
    "Refunds above ₹1,500 require a quick check by a human operations reviewer before processing.",
  REPEATED_REFUND_RISK:
    "Because multiple refunds were processed recently on your account, a human reviewer needs to confirm this request.",
  NON_INR_CURRENCY:
    "Non-INR refund requests require manual confirmation by an operations reviewer.",
  IMMEDIATE_HIGH_VALUE_CANCELLATION:
    "Immediate cancellation of this plan requires human reviewer sign-off.",
  RETURN_WINDOW_EXPIRED:
    "This order was delivered more than 7 days ago, which is outside our return window.",
  ORDER_NOT_DELIVERED:
    "Only delivered orders are eligible for a return-window refund.",
  ORDER_ALREADY_REFUNDED:
    "A refund has already been completed for this order.",
  ORDER_ALREADY_CANCELLED:
    "This order was already cancelled and cannot be refunded.",
  OWNERSHIP_MISMATCH:
    "We could not verify that this record belongs to your signed-in customer account.",
  ORDER_NOT_FOUND:
    "We could not find an order matching that order number.",
  SUBSCRIPTION_NOT_FOUND:
    "We could not find a subscription matching that subscription number.",
  SUBSCRIPTION_ALREADY_CANCELLED:
    "This subscription is already cancelled.",
  INVALID_REFUND_AMOUNT:
    "Please enter a refund amount greater than ₹0.",
  REFUND_EXCEEDS_ORDER_AMOUNT:
    "The requested refund amount exceeds what was paid for this order.",
  MISSING_DELIVERY_TIMESTAMP:
    "This order does not have a confirmed delivery date on file yet.",
};

export function explainPolicyInPlainLanguage(
  decision: PolicyDecisionData | null | undefined
): string {
  if (!decision) {
    return "No policy evaluation was recorded for this request.";
  }
  const friendly = decision.reason_codes
    .map((code) => REASON_EXPLANATIONS[code])
    .filter(Boolean);
  if (friendly.length > 0) {
    return friendly.join(" ");
  }
  return decision.explanation;
}
