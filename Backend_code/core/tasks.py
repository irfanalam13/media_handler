import logging
from datetime import timedelta

from celery import shared_task
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.utils import timezone

from core.integrations.base import IntegrationError

logger = logging.getLogger(__name__)

@shared_task
def publish_one(draft_id, claimed=False, attempt_id=None):
    from .adapters import OfficialProviderAdapter
    from .models import Draft, PublishingAttempt

    retryable_failure_codes = {
        "capability_unavailable",
        "invalid_privacy_level",
        "not_connected",
        "provider_not_configured",
        "provider_rejected_request",
        "reauthorization_required",
        "unsupported_media",
    }

    with transaction.atomic():
        try:
            draft = Draft.objects.select_for_update().select_related("account").get(id=draft_id)
        except Draft.DoesNotExist:
            return {"success": False, "message": "Draft not found."}
        if draft.status == "published":
            return {
                "success": True,
                "message": "Draft was already published.",
                "external_post_id": draft.external_post_id,
            }
        if attempt_id is not None:
            try:
                attempt = PublishingAttempt.objects.select_for_update().get(
                    id=attempt_id,
                    draft=draft,
                )
            except PublishingAttempt.DoesNotExist:
                return {"success": False, "message": "Publishing attempt not found."}
        else:
            attempt = (
                PublishingAttempt.objects.select_for_update()
                .filter(draft=draft, status="queued")
                .order_by("-attempt_number")
                .first()
            )
        if attempt and attempt.status != "queued":
            return {
                "success": attempt.status == "succeeded",
                "message": attempt.message or "This publishing attempt was already processed.",
                "attempt_id": attempt.id,
                "external_post_id": attempt.external_post_id,
            }
        if draft.status == "publishing" and not claimed:
            return {"success": False, "message": "Publication is already in progress."}
        if attempt is None:
            latest = draft.publishing_attempts.order_by("-attempt_number").first()
            attempt = PublishingAttempt.objects.create(
                draft=draft,
                attempt_number=(latest.attempt_number if latest else 0) + 1,
            )
        if draft.status == "publishing" and attempt.status != "queued":
            return {"success": False, "message": "Publication is already in progress."}
        draft.status = "publishing"
        draft.save(update_fields=["status"])
        attempt.status = "publishing"
        attempt.started_at = timezone.now()
        attempt.message = ""
        attempt.error_code = ""
        attempt.save(
            update_fields=["status", "started_at", "message", "error_code"],
        )

    try:
        result = OfficialProviderAdapter(draft.account).publish(draft)
    except (OSError, ImproperlyConfigured, ValueError) as exc:
        unknown_outcome = isinstance(exc, OSError)
        finished_at = timezone.now()
        draft.status = "failed"
        draft.save(update_fields=["status"])
        attempt.status = "unknown" if unknown_outcome else "failed"
        attempt.error_code = "local_error"
        attempt.message = "Publication failed before a confirmed platform response."
        attempt.safe_to_retry = not unknown_outcome
        attempt.finished_at = finished_at
        attempt.save(
            update_fields=[
                "status",
                "error_code",
                "message",
                "safe_to_retry",
                "finished_at",
            ],
        )
        raise

    finished_at = timezone.now()
    if result.success:
        draft.status = "published"
        draft.external_post_id = result.external_post_id
        attempt.status = "succeeded"
        attempt.external_post_id = result.external_post_id
        attempt.safe_to_retry = False
    else:
        draft.status = "failed"
        attempt.status = (
            "failed" if result.code in retryable_failure_codes else "unknown"
        )
        attempt.safe_to_retry = result.code in retryable_failure_codes
    attempt.error_code = result.code
    attempt.message = result.message
    attempt.finished_at = finished_at
    draft.save(update_fields=["status", "external_post_id"])
    attempt.save(
        update_fields=[
            "status",
            "error_code",
            "message",
            "external_post_id",
            "safe_to_retry",
            "finished_at",
        ],
    )
    logger.info(
        "post_publication_attempt owner_id=%s draft_id=%s attempt_id=%s status=%s error_code=%s",
        draft.owner_id,
        draft.id,
        attempt.id,
        attempt.status,
        attempt.error_code or "-",
    )
    return {
        "success": result.success,
        "message": result.message,
        "external_post_id": result.external_post_id,
        "code": result.code,
        "attempt_id": attempt.id,
        "safe_to_retry": attempt.safe_to_retry,
    }

@shared_task
def publish_due_posts():
    from .models import Draft
    count=0
    for draft in Draft.objects.filter(status="scheduled",scheduled_for__lte=timezone.now()):
        publish_one(draft.id)
        count += 1
    return {"processed":count}

@shared_task
def sync_supported_metrics():
    from .adapters import OfficialProviderAdapter
    from .models import ConnectedAccount, MetricSnapshot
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


@shared_task
def sync_social_interactions(account_ids=None):
    from .inbox import sync_account_interactions
    from .models import ConnectedAccount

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


@shared_task(acks_late=True, reject_on_worker_lost=True)
def process_meta_webhook(payload):
    from .inbox import process_meta_webhook as ingest_meta_webhook

    return {"created": ingest_meta_webhook(payload)}


@shared_task
def analyze_pending_interactions(account_ids=None, limit=20):
    from .comment_intelligence import (
        CommentAnalysisError,
        analysis_configuration,
        classify_interaction,
    )
    from .models import SocialInteraction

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


@shared_task
def recover_stalled_reply_publications(stale_after_seconds=300):
    from .models import ReplyDraft, ReplyPublicationAttempt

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
