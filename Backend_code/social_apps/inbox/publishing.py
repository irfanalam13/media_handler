import logging

from django.db import transaction
from django.utils import timezone

from core.integrations import get_provider
from core.integrations.base import IntegrationError
from core.models import ReplyDraft, ReplyPublicationAttempt

logger = logging.getLogger(__name__)

RETRYABLE_FAILURE_CODES = {
    "capability_unavailable",
    "not_connected",
    "provider_not_configured",
    "provider_rejected_request",
    "reauthorization_required",
}


class ReplyPublishingError(Exception):
    def __init__(self, message, *, code, status_code=409):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def publish_approved_reply(reply_id, owner, *, confirm_not_published=False):
    with transaction.atomic():
        try:
            draft = (
                ReplyDraft.objects.select_for_update()
                .select_related("interaction__account")
                .get(
                    id=reply_id,
                    interaction__account__owner=owner,
                )
            )
        except ReplyDraft.DoesNotExist as exc:
            raise ReplyPublishingError(
                "Generate and approve a reply before publishing it.",
                code="reply_not_found",
                status_code=404,
            ) from exc

        if draft.status != "approved":
            raise ReplyPublishingError(
                "Approve the reply before publishing it.",
                code="reply_not_approved",
            )
        latest_attempt = (
            ReplyPublicationAttempt.objects.select_for_update()
            .filter(reply_draft=draft)
            .order_by("-attempt_number")
            .first()
        )
        if latest_attempt and latest_attempt.status == "publishing":
            raise ReplyPublishingError(
                "Reply publication is already in progress.",
                code="reply_publication_in_progress",
            )
        if latest_attempt and latest_attempt.status == "succeeded":
            raise ReplyPublishingError(
                "This reply already has a successful publication attempt.",
                code="reply_already_published",
            )
        if (
            latest_attempt
            and not latest_attempt.safe_to_retry
            and not confirm_not_published
        ):
            raise ReplyPublishingError(
                "The platform outcome is uncertain. Verify that the reply was not published, then explicitly confirm before retrying.",
                code="reply_outcome_unknown",
            )

        account = draft.interaction.account
        if not account.configured:
            raise ReplyPublishingError(
                "Authorize this account before publishing a reply.",
                code="not_connected",
            )
        attempt = ReplyPublicationAttempt.objects.create(
            reply_draft=draft,
            attempt_number=(latest_attempt.attempt_number if latest_attempt else 0) + 1,
            status="publishing",
            started_at=timezone.now(),
        )
        draft.status = "publishing"
        draft.save(update_fields=["status", "updated_at"])

    try:
        external_reply_id = get_provider(account.platform).reply_to_comment(
            account,
            draft.interaction.post_id,
            draft.interaction.external_id,
            draft.text,
        )
    except IntegrationError as exc:
        safe_to_retry = exc.code in RETRYABLE_FAILURE_CODES
        _finish_attempt(
            attempt,
            status="failed" if safe_to_retry else "unknown",
            error_code=exc.code,
            message=str(exc),
            safe_to_retry=safe_to_retry,
        )
        raise ReplyPublishingError(
            str(exc),
            code=exc.code,
            status_code=exc.status_code,
        ) from exc
    except (OSError, TimeoutError) as exc:
        _finish_attempt(
            attempt,
            status="unknown",
            error_code="provider_connection_error",
            message="The platform response was not received; publication outcome is unknown.",
            safe_to_retry=False,
        )
        raise ReplyPublishingError(
            "The platform response was not received; verify publication before retrying.",
            code="reply_outcome_unknown",
            status_code=502,
        ) from exc

    if not isinstance(external_reply_id, str) or not external_reply_id:
        _finish_attempt(
            attempt,
            status="unknown",
            error_code="provider_invalid_response",
            message="The platform did not confirm whether it published the reply.",
            safe_to_retry=False,
        )
        raise ReplyPublishingError(
            "The platform did not confirm whether it published the reply.",
            code="reply_outcome_unknown",
            status_code=502,
        )

    with transaction.atomic():
        draft = ReplyDraft.objects.select_for_update().get(id=draft.id)
        attempt = ReplyPublicationAttempt.objects.select_for_update().get(id=attempt.id)
        draft.status = "published"
        draft.external_reply_id = external_reply_id
        draft.published_at = timezone.now()
        draft.save(
            update_fields=[
                "status",
                "external_reply_id",
                "published_at",
                "updated_at",
            ]
        )
        attempt.status = "succeeded"
        attempt.external_reply_id = external_reply_id
        attempt.safe_to_retry = False
        attempt.finished_at = timezone.now()
        attempt.save(
            update_fields=[
                "status",
                "external_reply_id",
                "safe_to_retry",
                "finished_at",
            ]
        )
        logger.info(
            "reply_publication_attempt owner_id=%s reply_id=%s attempt_id=%s status=succeeded",
            draft.interaction.account.owner_id,
            draft.id,
            attempt.id,
        )
    return draft


def _finish_attempt(attempt, *, status, error_code, message, safe_to_retry):
    attempt.status = status
    attempt.error_code = error_code
    attempt.message = message
    attempt.safe_to_retry = safe_to_retry
    attempt.finished_at = timezone.now()
    attempt.save(
        update_fields=[
            "status",
            "error_code",
            "message",
            "safe_to_retry",
            "finished_at",
        ]
    )
    logger.warning(
        "reply_publication_attempt owner_id=%s reply_id=%s attempt_id=%s status=%s error_code=%s",
        attempt.reply_draft.interaction.account.owner_id,
        attempt.reply_draft_id,
        attempt.id,
        status,
        error_code,
    )
    ReplyDraft.objects.filter(
        id=attempt.reply_draft_id,
        status="publishing",
    ).update(status="approved", updated_at=timezone.now())
