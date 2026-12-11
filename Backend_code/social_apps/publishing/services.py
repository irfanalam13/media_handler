from django.utils import timezone
from kombu.exceptions import OperationalError
from rest_framework import status
from rest_framework.exceptions import ValidationError

from core.models import PublishingAttempt
from core.tasks import publish_one
from social_apps.publishing.capabilities import validate_format_media


def queue_draft_publication(draft, *, confirm_not_published=False):
    if draft.status == "published":
        return (
            {
                "draft_id": draft.id,
                "status": draft.status,
                "queued": False,
                "detail": "This platform version is already published.",
            },
            status.HTTP_200_OK,
        )
    if draft.status == "publishing":
        return (
            {
                "draft_id": draft.id,
                "status": draft.status,
                "queued": False,
                "detail": "Publication is already in progress.",
            },
            status.HTTP_202_ACCEPTED,
        )

    try:
        validate_format_media(
            draft.account,
            draft.content_format,
            draft.media.all(),
            require_media=True,
        )
    except ValidationError as exc:
        return (
            {
                "draft_id": draft.id,
                "status": draft.status,
                "queued": False,
                "detail": str(exc.detail),
                "code": "invalid_publishing_content",
            },
            status.HTTP_400_BAD_REQUEST,
        )

    latest = draft.publishing_attempts.order_by("-attempt_number").first()
    if draft.status == "failed" and not latest and not confirm_not_published:
        return (
            {
                "draft_id": draft.id,
                "status": draft.status,
                "queued": False,
                "detail": "No attempt record exists. Verify the platform before retrying.",
                "code": "publication_outcome_unknown",
            },
            status.HTTP_409_CONFLICT,
        )
    if latest and not latest.safe_to_retry and not confirm_not_published:
        return (
            {
                "draft_id": draft.id,
                "status": draft.status,
                "queued": False,
                "detail": "Verify that the platform did not publish this version before retrying.",
                "code": "publication_outcome_unknown",
            },
            status.HTTP_409_CONFLICT,
        )

    attempt = PublishingAttempt.objects.create(
        draft=draft,
        attempt_number=(latest.attempt_number if latest else 0) + 1,
    )
    try:
        task = publish_one.apply_async(
            args=[draft.id],
            kwargs={"claimed": True, "attempt_id": attempt.id},
        )
    except OperationalError:
        attempt.status = "failed"
        attempt.error_code = "task_queue_unavailable"
        attempt.message = "The publishing task could not be queued."
        attempt.safe_to_retry = True
        attempt.finished_at = timezone.now()
        attempt.save(
            update_fields=[
                "status",
                "error_code",
                "message",
                "safe_to_retry",
                "finished_at",
            ],
        )
        return (
            {
                "draft_id": draft.id,
                "status": draft.status,
                "queued": False,
                "detail": attempt.message,
                "code": attempt.error_code,
            },
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    draft.status = "publishing"
    draft.save(update_fields=["status"])
    return (
        {
            "draft_id": draft.id,
            "status": draft.status,
            "queued": True,
            "task_id": task.id,
            "attempt_id": attempt.id,
            "detail": "Publication queued. The final status will appear when the provider responds.",
        },
        status.HTTP_202_ACCEPTED,
    )
