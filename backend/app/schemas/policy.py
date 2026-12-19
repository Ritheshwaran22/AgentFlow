from decimal import Decimal

from pydantic import BaseModel, Field

from app.policy.types import ActionType, PolicyActor, PolicyDecision, ProposedAction


class PolicyEvaluateRequest(BaseModel):
    """API request payload for evaluating a proposed customer operation."""

    action_type: ActionType
    customer_id: str
    order_id: str | None = None
    order_number: str | None = None
    refund_amount: Decimal | None = None
    currency: str | None = None
    subscription_id: str | None = None
    subscription_number: str | None = None
    immediate: bool = False
    reason: str | None = Field(default=None, max_length=255)
    actor: PolicyActor = Field(default_factory=PolicyActor)

    def to_proposed_action(self) -> ProposedAction:
        return ProposedAction(
            action_type=self.action_type,
            customer_id=self.customer_id,
            order_id=self.order_id,
            order_number=self.order_number,
            refund_amount=self.refund_amount,
            currency=self.currency,
            subscription_id=self.subscription_id,
            subscription_number=self.subscription_number,
            immediate=self.immediate,
            reason=self.reason,
            actor=self.actor,
        )


PolicyEvaluateResponse = PolicyDecision
