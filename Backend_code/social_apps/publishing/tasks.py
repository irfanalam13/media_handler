import logging

from celery import shared_task
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)


@shared_task(name="core.tasks.publish_one")
def publish_one(draft_id, claimed=False, attempt_id=None):
    from core.models import Draft, PublishingAttempt
    from social_apps.publishing.adapters import OfficialProviderAdapter

    retryable_failure_codes = {
        "capability_unavailable",
        "invalid_privacy_level",
        "media_processing_failed",
        "media_processing_pending",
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


@shared_task(name="core.tasks.publish_due_posts")
def publish_due_posts():
    from core.models import Draft
    count=0
    for draft in Draft.objects.filter(status="scheduled",scheduled_for__lte=timezone.now()):
        publish_one(draft.id)
        count += 1
    return {"processed":count}
