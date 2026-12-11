from celery import shared_task


@shared_task(name="core.tasks.sync_supported_metrics")
def sync_supported_metrics():
    from core.models import ConnectedAccount, MetricSnapshot
    from social_apps.publishing.adapters import OfficialProviderAdapter
    synced=0
    unsupported=0
    for account in ConnectedAccount.objects.filter(configured=True):
        result=OfficialProviderAdapter(account).sync_metrics()
        if result.get("supported"):
            MetricSnapshot.objects.create(account=account,payload=result)
            synced += 1
        else:
            unsupported += 1
    return {"synced":synced,"unsupported":unsupported}


@shared_task(name="core.tasks.sync_view_analytics")
def sync_view_analytics(owner_id=None):
    from datetime import timedelta

    from django.utils import timezone

    from core.integrations import get_provider
    from core.integrations.base import IntegrationError
    from core.models import ConnectedAccount, MetricSnapshot, SocialPost

    accounts = ConnectedAccount.objects.filter(configured=True)
    if owner_id is not None:
        accounts = accounts.filter(owner_id=owner_id)
    today = timezone.localdate()
    start_date = today - timedelta(days=364)
    synced = 0
    unavailable = 0

    for account in accounts.order_by("id"):
        provider = get_provider(account.platform)
        if not hasattr(provider, "sync_view_analytics"):
            result = {
                "status": "unsupported",
                "detail": f"{account.platform} does not expose supported view analytics in this integration.",
                "history": [],
                "post_views": [],
                "post_status": "unsupported",
                "post_detail": "Post views are not available through this integration.",
            }
        else:
            post_ids = list(
                SocialPost.objects.filter(account=account)
                .order_by("-published_at", "-id")
                .values_list("external_id", flat=True)[:50]
            )
            try:
                result = provider.sync_view_analytics(
                    account,
                    start_date=start_date,
                    end_date=today,
                    post_ids=post_ids,
                )
            except IntegrationError as exc:
                result = {
                    "status": "unavailable",
                    "detail": str(exc),
                    "error_code": exc.code,
                    "history": [],
                    "post_views": [],
                    "post_status": "unavailable",
                    "post_detail": "The provider did not return post-view metrics.",
                }
        if result.get("status") not in {"available", "partial"}:
            unavailable += 1
        MetricSnapshot.objects.create(
            account=account,
            payload={"view_analytics": result},
        )
        synced += 1

    return {"synced": synced, "unavailable": unavailable}
