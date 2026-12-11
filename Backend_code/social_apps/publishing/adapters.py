"""Dispatch social actions through provider-specific official API clients."""
from dataclasses import dataclass

from core.integrations import get_provider
from core.integrations.base import IntegrationError


@dataclass(frozen=True)
class AdapterResult:
    success: bool
    message: str
    external_post_id: str = ""
    code: str = ""

class OfficialProviderAdapter:
    def __init__(self, account):
        self.account = account

    def publish(self, draft):
        if not self.account.configured:
            return AdapterResult(
                False,
                "Integration is not configured. No publication occurred.",
                code="not_connected",
            )
        try:
            post_id = get_provider(self.account.platform).publish(self.account, draft)
        except IntegrationError as exc:
            return AdapterResult(False, str(exc), code=exc.code)
        return AdapterResult(True, "Published through the official platform API.", post_id)

    def sync_metrics(self):
        if not self.account.configured:
            return {"supported": False, "reason": "Integration is not configured."}
        try:
            metrics = get_provider(self.account.platform).sync_metrics(self.account)
        except IntegrationError as exc:
            return {"supported": False, "reason": str(exc), "code": exc.code}
        if not metrics:
            return {
                "supported": False,
                "reason": "The provider returned no metrics for this account.",
                "code": "metrics_unavailable",
            }
        return {"supported": True, **metrics}
