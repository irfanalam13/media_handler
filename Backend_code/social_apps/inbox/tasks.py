import logging
from datetime import timedelta

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from core.integrations.base import IntegrationError

logger = logging.getLogger(__name__)


@shared_task(name="core.tasks.sync_social_interactions")
def sync_social_interactions(account_ids=None):
    from core.models import ConnectedAccount
    from social_apps.inbox.services import sync_account_interactions

    accounts = ConnectedAccount.objects.filter(configured=True)
    if account_ids is not None:
        accounts = accounts.filter(id__in=account_ids)

    created = 0
    unsupported = 0
    failures = []
    for account in accounts.iterator():
        try:
            created += sync_account_interactions(account)
        except IntegrationError as exc:
            logger.warning(
                "Social interaction sync failed for account %s (%s): %s",
                account.pk,
                account.platform,
                exc.code,
            )
            if exc.code == "capability_unavailable":
                unsupported += 1
            else:
                failures.append({"account_id": account.pk, "code": exc.code})
    return {"created": created, "unsupported": unsupported, "failures": failures}


@shared_task(
    acks_late=True,
    reject_on_worker_lost=True,
    name="core.tasks.process_meta_webhook",
)
def process_meta_webhook(payload):
    from social_apps.inbox.services import process_meta_webhook as ingest_meta_webhook

    return {"created": ingest_meta_webhook(payload)}


@shared_task(name="core.tasks.analyze_pending_interactions")
def analyze_pending_interactions(account_ids=None, limit=20):
    from core.models import SocialInteraction
    from social_apps.inbox.analysis import (
        CommentAnalysisError,
        analysis_configuration,
        classify_interaction,
    )

    available, reason = analysis_configuration()
    if not available:
        return {"available": False, "reason": reason, "processed": 0, "failed": 0}

    limit = max(1, min(int(limit), 50))
    now = timezone.now()
    interactions = SocialInteraction.objects.all()
    if account_ids is not None:
        interactions = interactions.filter(account_id__in=account_ids)
    interactions.filter(
        analysis_status="processing",
        analysis_started_at__lt=now - timedelta(minutes=20),
    ).update(
        analysis_status="pending",
        analysis_started_at=None,
        analysis_error_code="worker_interrupted",
        updated_at=now,
    )

    with transaction.atomic():
        interaction_ids = list(
            interactions.filter(analysis_status="pending")
            .order_by("created_at", "id")
            .select_for_update()
            .values_list("id", flat=True)[:limit]
        )
        SocialInteraction.objects.filter(id__in=interaction_ids).update(
            analysis_status="processing",
            analysis_started_at=now,
            analysis_error_code="",
            updated_at=now,
        )

    processed = 0
    failed = 0
    for interaction_id in interaction_ids:
        interaction = SocialInteraction.objects.select_related("account").get(
            id=interaction_id
        )
        try:
            result, model_name = classify_interaction(
                interaction.text,
                platform=interaction.account.platform,
            )
        except CommentAnalysisError as exc:
            interaction.analysis_status = "failed"
            interaction.analysis_error_code = exc.code
            interaction.analysis_started_at = None
            interaction.save(
                update_fields=[
                    "analysis_status",
                    "analysis_error_code",
                    "analysis_started_at",
                    "updated_at",
                ]
            )
            logger.warning(
                "AI analysis failed for interaction %s: %s",
                interaction.pk,
                exc.code,
            )
            failed += 1
            continue

        interaction.analysis_status = "completed"
        interaction.analysis_result = result.model_dump(mode="json")
        interaction.analysis_model = model_name[:100]
        interaction.analysis_error_code = ""
        interaction.analysis_started_at = None
        interaction.analyzed_at = timezone.now()
        interaction.save(
            update_fields=[
                "analysis_status",
                "analysis_result",
                "analysis_model",
                "analysis_error_code",
                "analysis_started_at",
                "analyzed_at",
                "updated_at",
            ]
        )
        processed += 1
    return {"available": True, "processed": processed, "failed": failed}


@shared_task(name="core.tasks.recover_stalled_reply_publications")
def recover_stalled_reply_publications(stale_after_seconds=300):
    from core.models import ReplyDraft, ReplyPublicationAttempt

    stale_before = timezone.now() - timedelta(seconds=max(60, int(stale_after_seconds)))
    with transaction.atomic():
        attempts = list(
            ReplyPublicationAttempt.objects.filter(
                status="publishing",
                started_at__lt=stale_before,
            )
            .select_for_update()
            .values_list("id", "reply_draft_id")
        )
        attempt_ids = [attempt_id for attempt_id, _ in attempts]
        reply_ids = [reply_id for _, reply_id in attempts]
        if attempt_ids:
            recovered_at = timezone.now()
            ReplyPublicationAttempt.objects.filter(id__in=attempt_ids).update(
                status="unknown",
                error_code="worker_interrupted",
                message="The worker stopped before recording a final platform response.",
                safe_to_retry=False,
                finished_at=recovered_at,
            )
            ReplyDraft.objects.filter(
                id__in=reply_ids,
                status="publishing",
            ).update(status="approved", updated_at=recovered_at)
            logger.warning(
                "reply_publication_recovery count=%s outcome=unknown",
                len(attempt_ids),
            )
    return {"recovered": len(attempt_ids)}
