from django.db import transaction
from django.db.models import Prefetch
from django.utils import timezone
from kombu.exceptions import OperationalError
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from core.models import (
    ConnectedAccount,
    ReplyDraft,
    ReplyPreferences,
    ReplyPublicationAttempt,
    SocialInteraction,
)
from core.tasks import (
    analyze_pending_interactions,
    sync_social_interactions,
)
from core.throttling import PublicationRateThrottle
from social_apps.inbox.analysis import analysis_configuration
from social_apps.inbox.publishing import ReplyPublishingError, publish_approved_reply
from social_apps.inbox.replies import (
    ReplyAssistantError,
    generate_reply,
    reply_generation_configuration,
    review_reply_safety,
)

from .serializers import (
    ReplyApprovalSerializer,
    ReplyDraftSerializer,
    ReplyGenerationRequestSerializer,
    ReplyPreferencesSerializer,
    ReplyPublishConfirmationSerializer,
    ReplyTextSerializer,
    SocialInteractionSerializer,
)


class InboxPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 100


class InboxViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = SocialInteractionSerializer
    pagination_class = InboxPagination

    def get_queryset(self):
        interactions = (
            SocialInteraction.objects.filter(account__owner=self.request.user)
            .select_related("account", "reply_draft")
            .prefetch_related(
                Prefetch(
                    "reply_draft__publication_attempts",
                    queryset=ReplyPublicationAttempt.objects.order_by("-attempt_number"),
                )
            )
            .order_by("-created_at", "-id")
        )
        account_id = self.request.query_params.get("account")
        if account_id:
            if not account_id.isdecimal():
                raise ValidationError({"account": "Must be a valid account ID."})
            interactions = interactions.filter(account_id=int(account_id))

        interaction_type = self.request.query_params.get("type")
        if interaction_type:
            if interaction_type not in {"comment", "mention"}:
                raise ValidationError({"type": "Use 'comment' or 'mention'."})
            interactions = interactions.filter(interaction_type=interaction_type)

        unread = self.request.query_params.get("unread")
        if unread is not None:
            if unread not in {"true", "false"}:
                raise ValidationError({"unread": "Use 'true' or 'false'."})
            interactions = interactions.filter(is_read=unread == "false")
        return interactions

    @action(detail=False, methods=["get"], url_path="analysis-status")
    def analysis_status(self, request):
        available, detail = analysis_configuration()
        return Response({"available": available, "detail": detail})

    @action(detail=False, methods=["get"], url_path="reply-status")
    def reply_status(self, request):
        available, detail = reply_generation_configuration()
        return Response({"available": available, "detail": detail})

    @action(detail=False, methods=["get", "patch"], url_path="reply-preferences")
    def reply_preferences(self, request):
        preferences, _ = ReplyPreferences.objects.get_or_create(owner=request.user)
        if request.method == "GET":
            return Response(ReplyPreferencesSerializer(preferences).data)
        serializer = ReplyPreferencesSerializer(
            preferences,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    @action(detail=True, methods=["post"], url_path="reply/generate")
    def generate_reply_draft(self, request, pk=None):
        interaction = self.get_object()
        if interaction.interaction_type != "comment":
            return Response(
                {"detail": "AI replies are available for comments, not mentions."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if hasattr(interaction, "reply_draft") and interaction.reply_draft.status in {
            "publishing",
            "published",
        }:
            return Response(
                {"detail": "This reply is publishing or has already been published."},
                status=status.HTTP_409_CONFLICT,
            )
        serializer = ReplyGenerationRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        preferences, _ = ReplyPreferences.objects.get_or_create(owner=request.user)
        try:
            generated, _ = generate_reply(
                interaction,
                preferences,
                language=serializer.validated_data["language"],
            )
        except ReplyAssistantError as exc:
            return Response(
                {"detail": str(exc), "code": exc.code},
                status=exc.status_code,
            )
        draft, _ = ReplyDraft.objects.update_or_create(
            interaction=interaction,
            defaults={
                "text": generated.text,
                "language": generated.language,
                "status": "draft",
                "safety_status": generated.safety_status,
                "safety_reason": generated.safety_reason,
                "external_reply_id": "",
                "approved_at": None,
                "published_at": None,
            },
        )
        return Response(ReplyDraftSerializer(draft).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["patch"], url_path="reply")
    def edit_reply_draft(self, request, pk=None):
        interaction = self.get_object()
        try:
            draft = interaction.reply_draft
        except ReplyDraft.DoesNotExist:
            return Response(
                {"detail": "Generate a reply before editing it."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if draft.status in {"publishing", "published"}:
            return Response(
                {"detail": "A reply cannot be edited while publishing or after publication."},
                status=status.HTTP_409_CONFLICT,
            )
        serializer = ReplyTextSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            safety = review_reply_safety(
                interaction,
                serializer.validated_data["text"],
            )
        except ReplyAssistantError as exc:
            return Response(
                {"detail": str(exc), "code": exc.code},
                status=exc.status_code,
            )
        draft.text = serializer.validated_data["text"]
        draft.status = "draft"
        draft.safety_status = safety.safety_status
        draft.safety_reason = safety.safety_reason
        draft.approved_at = None
        draft.save(
            update_fields=[
                "text",
                "status",
                "safety_status",
                "safety_reason",
                "approved_at",
                "updated_at",
            ]
        )
        return Response(ReplyDraftSerializer(draft).data)

    @action(detail=True, methods=["post"], url_path="reply/approve")
    def approve_reply_draft(self, request, pk=None):
        interaction = self.get_object()
        try:
            draft = interaction.reply_draft
        except ReplyDraft.DoesNotExist:
            return Response(
                {"detail": "Generate a reply before approving it."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if draft.status != "draft":
            return Response(
                {"detail": "Only an editable reply draft can be approved."},
                status=status.HTTP_409_CONFLICT,
            )
        serializer = ReplyApprovalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data["confirm_review"]:
            return Response(
                {"detail": "Review the reply and confirm before approving it."},
                status=status.HTTP_409_CONFLICT,
            )
        if draft.safety_status == "unreviewed":
            return Response(
                {"detail": "Save the reply so its edited text can be safety-checked."},
                status=status.HTTP_409_CONFLICT,
            )
        if draft.safety_status == "inappropriate":
            return Response(
                {"detail": "This reply was flagged as inappropriate and cannot be published."},
                status=status.HTTP_409_CONFLICT,
            )
        if draft.safety_status == "sensitive" and not serializer.validated_data["confirm_sensitive"]:
            return Response(
                {"detail": "Explicitly confirm after reviewing the sensitive-content warning."},
                status=status.HTTP_409_CONFLICT,
            )
        draft.status = "approved"
        draft.approved_at = timezone.now()
        draft.save(
            update_fields=[
                "status",
                "approved_at",
                "updated_at",
            ]
        )
        return Response(ReplyDraftSerializer(draft).data)

    @action(
        detail=True,
        methods=["post"],
        url_path="reply/publish",
        throttle_classes=[PublicationRateThrottle],
    )
    def publish_reply_draft(self, request, pk=None):
        interaction = self.get_object()
        serializer = ReplyPublishConfirmationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            draft = publish_approved_reply(
                interaction.reply_draft.id,
                request.user,
                confirm_not_published=serializer.validated_data["confirm_not_published"],
            )
        except ReplyDraft.DoesNotExist:
            return Response(
                {"detail": "Generate and approve a reply before publishing it."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except ReplyPublishingError as exc:
            return Response(
                {"detail": str(exc), "code": exc.code},
                status=exc.status_code,
            )
        return Response(ReplyDraftSerializer(draft).data)

    @action(detail=True, methods=["post"], url_path="reply/reject")
    def reject_reply_draft(self, request, pk=None):
        interaction = self.get_object()
        try:
            draft = interaction.reply_draft
        except ReplyDraft.DoesNotExist:
            return Response(
                {"detail": "There is no reply draft to reject."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if draft.status in {"publishing", "published"}:
            return Response(
                {"detail": "A reply cannot be rejected while publishing or after publication."},
                status=status.HTTP_409_CONFLICT,
            )
        draft.status = "rejected"
        draft.approved_at = None
        draft.save(update_fields=["status", "approved_at", "updated_at"])
        return Response(ReplyDraftSerializer(draft).data)

    @action(detail=False, methods=["post"], url_path="analyze")
    def analyze(self, request):
        available, detail = analysis_configuration()
        if not available:
            return Response({"detail": detail}, status=409)
        account_ids = list(
            ConnectedAccount.objects.filter(owner=request.user)
            .values_list("id", flat=True)
        )
        try:
            task = analyze_pending_interactions.apply_async(
                kwargs={"account_ids": account_ids}
            )
        except OperationalError:
            return Response(
                {"detail": "AI analysis could not be queued. Check the Celery broker and retry."},
                status=503,
            )
        return Response({"queued": True, "task_id": task.id}, status=202)

    @action(detail=True, methods=["post"], url_path="analyze")
    def reanalyze(self, request, pk=None):
        available, detail = analysis_configuration()
        if not available:
            return Response({"detail": detail}, status=409)
        interaction = self.get_object()
        with transaction.atomic():
            interaction = self.get_queryset().select_for_update().get(pk=interaction.pk)
            if interaction.analysis_status == "processing":
                return Response(
                    {"queued": False, "detail": "Analysis is already in progress."},
                    status=202,
                )
            interaction.analysis_status = "pending"
            interaction.analysis_result = {}
            interaction.analysis_model = ""
            interaction.analysis_error_code = ""
            interaction.analysis_started_at = None
            interaction.analyzed_at = None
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
        try:
            task = analyze_pending_interactions.apply_async(
                kwargs={"account_ids": [interaction.account_id]}
            )
        except OperationalError:
            return Response(
                {"detail": "AI analysis could not be queued. Check the Celery broker and retry."},
                status=503,
            )
        return Response({"queued": True, "task_id": task.id}, status=202)

    @action(detail=False, methods=["get"], url_path="unread-count")
    def unread_count(self, request):
        count = SocialInteraction.objects.filter(
            account__owner=request.user,
            is_read=False,
        ).count()
        return Response({"count": count})

    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        interaction = self.get_object()
        is_read = request.data.get("is_read", True)
        if not isinstance(is_read, bool):
            raise ValidationError({"is_read": "Must be a boolean."})
        if interaction.is_read != is_read:
            interaction.is_read = is_read
            interaction.save(update_fields=["is_read", "updated_at"])
        return Response(self.get_serializer(interaction).data)

    @action(detail=False, methods=["post"], url_path="read-all")
    def read_all(self, request):
        updated = self.get_queryset().filter(is_read=False).update(
            is_read=True,
            updated_at=timezone.now(),
        )
        return Response({"marked_read": updated})

    @action(detail=False, methods=["post"])
    def sync(self, request):
        account_ids = list(
            ConnectedAccount.objects.filter(
                owner=request.user,
                configured=True,
            ).values_list("id", flat=True)
        )
        if not account_ids:
            return Response(
                {"detail": "Connect an account before syncing interactions."},
                status=409,
            )
        try:
            task = sync_social_interactions.apply_async(
                kwargs={"account_ids": account_ids}
            )
        except OperationalError:
            return Response(
                {"detail": "The interaction sync could not be queued. Check the Celery broker and retry."},
                status=503,
            )
        return Response(
            {"queued": True, "task_id": task.id},
            status=202,
        )
