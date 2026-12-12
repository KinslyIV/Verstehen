"""Subscription classification from the public SDK's initialization response."""

from pydantic import JsonValue
from pydantic_ai.exceptions import UserError

_PLANS = frozenset({"pro", "max", "ultra", "team", "enterprise"})


def require_subscription(info: dict[str, JsonValue]) -> None:
    """Reject unsupported accounts before a generation prompt is sent."""
    raw = info.get("account")
    account = raw if isinstance(raw, dict) else {}
    plan = account.get("subscriptionType")
    normalized = (
        plan.casefold().removeprefix("claude ").strip() if isinstance(plan, str) else ""
    )
    if account.get("apiProvider") != "firstParty" or normalized not in _PLANS:
        raise UserError(
            "An eligible first-party Claude subscription is required. SDK account: "
            + str(account)
        )
