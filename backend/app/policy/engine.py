from app.policy.rules import (
    ensure_utc,
    evaluate_actor_authorization,
    evaluate_customer_presence,
    evaluate_refund_rules,
    evaluate_subscription_cancellation_rules,
)
from app.policy.types import (
    ActionType,
    PolicyConfig,
    PolicyContext,
    PolicyDecision,
    PolicyOutcome,
    ProposedAction,
    ReasonCode,
    RuleFinding,
)


class PolicyEngine:
    """Deterministic, LLM-independent policy evaluation engine.

    Policy evaluation is strictly read-only and never executes mutations.
    Precedence: REJECT > REQUIRE_APPROVAL > ALLOW.
    """

    def __init__(self, config: PolicyConfig | None = None) -> None:
        self.config = config or PolicyConfig()

    def evaluate(
        self, action: ProposedAction, context: PolicyContext
    ) -> PolicyDecision:
        now_utc = ensure_utc(context.evaluated_at)

        # 1. Fail-closed authorization and customer presence checks
        preflight_findings: list[RuleFinding] = []
        auth_finding = evaluate_actor_authorization(action)
        if auth_finding is not None:
            preflight_findings.append(auth_finding)

        customer_finding = evaluate_customer_presence(action, context)
        if customer_finding is not None:
            preflight_findings.append(customer_finding)

        if preflight_findings:
            return self._build_decision(
                outcome=PolicyOutcome.REJECT,
                action_type=action.action_type,
                findings=preflight_findings,
                evaluated_at=now_utc,
                metadata={"customer_id": action.customer_id},
            )

        # 2. Action-specific deterministic rules
        if action.action_type == ActionType.REFUND:
            findings, metadata = evaluate_refund_rules(
                action=action,
                context=context,
                config=self.config,
                now_utc=now_utc,
            )
            allow_code = ReasonCode.AUTO_REFUND_ELIGIBLE
            allow_msg = (
                f"Refund of ₹{action.refund_amount} for order '{metadata.get('order_number')}' "
                "satisfies ownership, 7-day return window, automatic limit, and risk checks."
            )
        elif action.action_type == ActionType.SUBSCRIPTION_CANCELLATION:
            findings, metadata = evaluate_subscription_cancellation_rules(
                action=action,
                context=context,
                config=self.config,
            )
            allow_code = ReasonCode.AUTO_CANCELLATION_ELIGIBLE
            allow_msg = (
                f"Subscription cancellation for '{metadata.get('subscription_number')}' "
                "satisfies ownership, authorization, and eligibility checks."
            )
        else:  # pragma: no cover - defensive exhaustiveness guard
            return self._build_decision(
                outcome=PolicyOutcome.REJECT,
                action_type=action.action_type,
                findings=[
                    RuleFinding(
                        outcome=PolicyOutcome.REJECT,
                        reason_code=ReasonCode.INVALID_ACTION_INPUT,
                        message=f"Unsupported action type: {action.action_type}",
                    )
                ],
                evaluated_at=now_utc,
                metadata={},
            )

        rejects = [f for f in findings if f.outcome == PolicyOutcome.REJECT]
        if rejects:
            return self._build_decision(
                outcome=PolicyOutcome.REJECT,
                action_type=action.action_type,
                findings=rejects,
                evaluated_at=now_utc,
                metadata=metadata,
            )

        approvals = [f for f in findings if f.outcome == PolicyOutcome.REQUIRE_APPROVAL]
        if approvals:
            return self._build_decision(
                outcome=PolicyOutcome.REQUIRE_APPROVAL,
                action_type=action.action_type,
                findings=approvals,
                evaluated_at=now_utc,
                metadata=metadata,
            )

        return PolicyDecision(
            outcome=PolicyOutcome.ALLOW,
            action_type=action.action_type,
            reason_codes=[allow_code],
            explanation=allow_msg,
            evaluated_at=now_utc,
            requires_human_approval=False,
            metadata=metadata,
        )

    @staticmethod
    def _build_decision(
        *,
        outcome: PolicyOutcome,
        action_type: ActionType,
        findings: list[RuleFinding],
        evaluated_at,
        metadata: dict[str, str | int | float | bool | None],
    ) -> PolicyDecision:
        deduped_codes: list[ReasonCode] = []
        for finding in findings:
            if finding.reason_code not in deduped_codes:
                deduped_codes.append(finding.reason_code)

        explanation = " ".join(finding.message for finding in findings)
        return PolicyDecision(
            outcome=outcome,
            action_type=action_type,
            reason_codes=deduped_codes,
            explanation=explanation,
            evaluated_at=evaluated_at,
            requires_human_approval=(outcome == PolicyOutcome.REQUIRE_APPROVAL),
            metadata=metadata,
        )
