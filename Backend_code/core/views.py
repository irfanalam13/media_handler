import logging

from django.contrib.auth import authenticate, get_user_model, login, logout
from django.db import transaction
from django.db.models import Prefetch
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django.views.decorators.http import require_GET
from kombu.exceptions import OperationalError
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .ai import PLATFORM_CAPTION_GUIDANCE, generate_draft, generate_platform_draft
from .analytics import AnalyticsError, build_analytics_report, generate_analytics_advice
from .cloudinary_media import (
    CloudinaryMediaError,
    cloudinary_is_configured,
    delete_from_cloudinary,
    fetch_from_cloudinary,
    upload_to_cloudinary,
)
from .comment_intelligence import analysis_configuration
from .integrations import get_provider
from .integrations.base import IntegrationError
from .media_urls import is_valid_public_media_token
from .models import (
    ConnectedAccount,
    Content,
    Draft,
    Media,
    MetricSnapshot,
    PublishingAttempt,
    ReplyDraft,
    ReplyPreferences,
    ReplyPublicationAttempt,
    SocialInteraction,
)
from .publication import queue_draft_publication
from .replies import (
    ReplyAssistantError,
    generate_reply,
    reply_generation_configuration,
    review_reply_safety,
)
from .reply_publishing import ReplyPublishingError, publish_approved_reply
from .serializers import (
    AccountSerializer,
    AnalyticsReportRequestSerializer,
    ContentCreateSerializer,
    ContentPublishRequestSerializer,
    ContentSerializer,
    DraftSerializer,
    LoginSerializer,
    MediaSerializer,
    MetricSerializer,
    PublishRequestSerializer,
    ReplyApprovalSerializer,
    ReplyDraftSerializer,
    ReplyGenerationRequestSerializer,
    ReplyPreferencesSerializer,
    ReplyPublishConfirmationSerializer,
    ReplyTextSerializer,
    SocialInteractionSerializer,
)
from .tasks import (
    analyze_pending_interactions,
    sync_social_interactions,
)
from .throttling import AnalyticsRateThrottle, LoginRateThrottle, PublicationRateThrottle

logger = logging.getLogger(__name__)


class CloudinaryServiceUnavailable(APIException):
    status_code = 502
    default_detail = "Cloudinary media service is unavailable."
    default_code = "cloudinary_unavailable"


@require_GET
def serve_public_media(request, media_id):
    token = request.GET.get("token", "")
    if not is_valid_public_media_token(media_id, token):
        raise Http404

    media = get_object_or_404(Media, pk=media_id)
    if media.content_type.lower() not in {"image/jpeg", "image/jpg"}:
        raise Http404

    if media.cloudinary_public_id:
        try:
            response = HttpResponse(
                fetch_from_cloudinary(media),
                content_type="image/jpeg",
            )
        except CloudinaryMediaError as exc:
            logger.error("cloudinary_media_fetch_failed media_id=%s", media.pk)
            return HttpResponse(str(exc), status=502, content_type="text/plain")
    else:
        response = FileResponse(media.file.open("rb"), content_type="image/jpeg")
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [LoginRateThrottle]
    @method_decorator(csrf_protect)
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        User = get_user_model()
        matches = User.objects.filter(email__iexact=serializer.validated_data["email"])
        if matches.count() != 1:
            return Response({"detail":"Invalid credentials."}, status=status.HTTP_401_UNAUTHORIZED)
        candidate = matches.first()
        user = authenticate(request, username=candidate.get_username(), password=serializer.validated_data["password"])
        if not user:
            return Response({"detail":"Invalid credentials."}, status=status.HTTP_401_UNAUTHORIZED)
        login(request, user)
        return Response({"id":user.id,"email":user.email,"single_owner":not user.is_superuser})

class CsrfView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    @method_decorator(ensure_csrf_cookie)
    def get(self, request):
        return Response({"detail":"CSRF cookie set."})

class LogoutView(APIView):
    def post(self, request):
        logout(request)
        return Response({"detail":"Logged out."})

class MeView(APIView):
    def get(self, request):
        u=request.user
        return Response({"id":u.id,"email":u.email})

class AccountViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class=AccountSerializer
    def get_queryset(self):
        return ConnectedAccount.objects.filter(owner=self.request.user)
    @action(detail=True, methods=["post"])
    def disconnect(self, request, pk=None):
        account = self.get_object()
        account.configured = False
        account.access_token = ""
        account.refresh_token = ""
        account.token_expires_at = None
        account.scopes = []
        account.save(
            update_fields=[
                "configured", "access_token", "refresh_token", "token_expires_at", "scopes",
            ]
        )
        return Response(
            {
                "detail": "Authorization removed locally. Revoke this app in the platform settings to revoke provider access.",
                "account": AccountSerializer(account).data,
            }
        )
    @action(detail=True, methods=["post"], url_path="subscribe-webhook")
    def subscribe_webhook(self, request, pk=None):
        account = self.get_object()
        if account.platform not in {"facebook", "instagram"}:
            return Response(
                {"detail": "Webhook subscriptions are not available for this platform."},
                status=501,
            )
        try:
            get_provider(account.platform).subscribe_webhook(account)
        except IntegrationError as exc:
            account.provider_data = {
                **account.provider_data,
                "webhook_status": "polling_only",
                "webhook_error_code": exc.code,
            }
            account.save(update_fields=["provider_data"])
            return Response(
                {"detail": str(exc), "code": exc.code},
                status=exc.status_code,
            )
        account.provider_data = {
            **account.provider_data,
            "webhook_status": "subscribed",
        }
        account.provider_data.pop("webhook_error_code", None)
        account.save(update_fields=["provider_data"])
        return Response(AccountSerializer(account).data)
    @action(
        detail=True,
        methods=["get", "post"],
        url_path="comments",
        throttle_classes=[PublicationRateThrottle],
    )
    def comments(self, request, pk=None):
        account = self.get_object()
        if not account.configured:
            return Response(
                {"detail": "Authorize this account before accessing comments.", "code": "not_connected"},
                status=409,
            )
        provider = get_provider(account.platform)
        try:
            if request.method == "GET":
                post_id = request.query_params.get("post_id", "").strip()
                if account.platform != "x" and not post_id:
                    return Response({"detail": "post_id is required."}, status=400)
                comments = provider.list_comments(account, post_id)
                return Response({"results": comments})
            comment_id = str(request.data.get("comment_id", "")).strip()
            message = str(request.data.get("message", "")).strip()
            post_id = str(request.data.get("post_id", "")).strip()
            if not comment_id:
                return Response({"detail": "comment_id is required."}, status=400)
            if account.platform == "linkedin" and not post_id:
                return Response({"detail": "post_id is required for LinkedIn comment replies."}, status=400)
            if not message or len(message) > 10000:
                return Response({"detail": "message must contain 1 to 10000 characters."}, status=400)
            reply_id = provider.reply_to_comment(account, post_id, comment_id, message)
            logger.info(
                "manual_reply_published owner_id=%s account_id=%s platform=%s",
                request.user.pk,
                account.pk,
                account.platform,
            )
            return Response({"id": reply_id, "success": True}, status=201)
        except IntegrationError as exc:
            return Response({"detail": str(exc), "code": exc.code}, status=exc.status_code)

class MediaViewSet(viewsets.ModelViewSet):
    serializer_class=MediaSerializer
    def get_queryset(self):
        return Media.objects.filter(owner=self.request.user)
    def perform_create(self, serializer):
        uploaded_file = serializer.validated_data["file"]
        content_type = getattr(uploaded_file, "content_type", "") or ""
        original_filename = uploaded_file.name

        if cloudinary_is_configured():
            try:
                asset = upload_to_cloudinary(uploaded_file)
            except CloudinaryMediaError as exc:
                logger.error("cloudinary_media_upload_failed owner_id=%s", self.request.user.pk)
                raise CloudinaryServiceUnavailable(str(exc)) from exc
            media = Media.objects.create(
                owner=self.request.user,
                original_filename=original_filename,
                content_type=content_type,
                cloudinary_public_id=asset["public_id"],
                cloudinary_resource_type=asset["resource_type"],
                cloudinary_format=asset["format"],
            )
        else:
            media = serializer.save(
                owner=self.request.user,
                original_filename=original_filename,
                content_type=content_type,
            )
        serializer.instance = media
    def perform_destroy(self, instance):
        if instance.cloudinary_public_id:
            try:
                delete_from_cloudinary(instance)
            except CloudinaryMediaError as exc:
                logger.error("cloudinary_media_delete_failed media_id=%s", instance.pk)
                raise CloudinaryServiceUnavailable(str(exc)) from exc
        instance.delete()

class DraftViewSet(viewsets.ModelViewSet):
    serializer_class=DraftSerializer
    def get_queryset(self):
        return (
            Draft.objects.filter(owner=self.request.user)
            .select_related("account", "content")
            .prefetch_related(
                "media",
                Prefetch(
                    "publishing_attempts",
                    queryset=PublishingAttempt.objects.order_by("-attempt_number"),
                ),
            )
        )
    def perform_create(self, serializer):
        serializer.save(owner=self.request.user, status="draft")
    @action(
        detail=True,
        methods=["post"],
        throttle_classes=[PublicationRateThrottle],
    )
    def publish(self, request, pk=None):
        serializer = PublishRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            draft = self.get_queryset().select_for_update(of=("self",)).get(pk=pk)
            result, response_status = queue_draft_publication(
                draft,
                confirm_not_published=serializer.validated_data["confirm_not_published"],
            )
        return Response(result, status=response_status)
    @action(detail=True, methods=["post"])
    def schedule(self, request, pk=None):
        with transaction.atomic():
            draft = self.get_queryset().select_for_update(of=("self",)).get(pk=pk)
            if draft.status in {"published", "publishing"}:
                return Response(
                    {"detail": f"A {draft.status} post cannot be scheduled."},
                    status=409,
                )
            latest_attempt = draft.publishing_attempts.order_by("-attempt_number").first()
            if latest_attempt and not latest_attempt.safe_to_retry:
                return Response(
                    {
                        "detail": "Verify the previous publication outcome before rescheduling this version.",
                        "code": "publication_outcome_unknown",
                    },
                    status=409,
                )
            scheduled_for = parse_datetime(request.data.get("scheduled_for", ""))
            if not scheduled_for:
                return Response({"detail": "scheduled_for is required."}, status=400)
            if timezone.is_naive(scheduled_for):
                return Response({"detail": "scheduled_for must include a timezone."}, status=400)
            if scheduled_for <= timezone.now():
                return Response({"detail": "scheduled_for must be in the future."}, status=400)
            draft.status = "scheduled"
            draft.scheduled_for = scheduled_for
            draft.save(update_fields=["status", "scheduled_for"])
        return Response(DraftSerializer(draft,context={"request":request}).data)
    def perform_update(self, serializer):
        with transaction.atomic():
            draft = self.get_queryset().select_for_update(of=("self",)).get(
                pk=serializer.instance.pk
            )
            if draft.status == "publishing":
                raise ValidationError({"detail": "A post cannot be edited while publication is in progress."})
            serializer.instance = draft
            serializer.save()
    def perform_destroy(self, instance):
        with transaction.atomic():
            draft = self.get_queryset().select_for_update(of=("self",)).get(pk=instance.pk)
            if draft.status == "publishing":
                raise ValidationError({"detail": "A post cannot be deleted while publication is in progress."})
            draft.delete()


class ContentViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = ContentSerializer

    def get_queryset(self):
        platform_posts = (
            Draft.objects.select_related("account")
            .prefetch_related(
                "media",
                Prefetch(
                    "publishing_attempts",
                    queryset=PublishingAttempt.objects.order_by("-attempt_number"),
                ),
            )
            .order_by("id")
        )
        return (
            Content.objects.filter(owner=self.request.user)
            .prefetch_related(
                Prefetch("platform_posts", queryset=platform_posts),
            )
            .order_by("-created_at", "-id")
        )

    def get_serializer_class(self):
        if self.action == "create":
            return ContentCreateSerializer
        return ContentSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data

        with transaction.atomic():
            content = Content.objects.create(
                owner=request.user,
                source_text=validated["source_text"],
            )
            for variant in validated["variants"]:
                scheduled_for = variant.get("scheduled_for")
                post = Draft.objects.create(
                    owner=request.user,
                    content=content,
                    account=variant["account"],
                    text=variant["text"],
                    scheduled_for=scheduled_for,
                    status="scheduled" if scheduled_for else "draft",
                )
                post.media.set(variant.get("media", []))

        return Response(
            ContentSerializer(content, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    @action(
        detail=True,
        methods=["post"],
        throttle_classes=[PublicationRateThrottle],
    )
    def publish(self, request, pk=None):
        serializer = ContentPublishRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        confirmed_ids = set(serializer.validated_data["confirm_not_published_ids"])

        with transaction.atomic():
            content = self.get_object()
            platform_posts = (
                Draft.objects.filter(content=content, owner=request.user)
                .select_for_update()
                .select_related("account")
                .order_by("id")
            )
            results = []
            for post in platform_posts:
                result, _ = queue_draft_publication(
                    post,
                    confirm_not_published=post.id in confirmed_ids,
                )
                results.append(result)

        queued_count = sum(result["queued"] for result in results)
        return Response(
            {
                "content_id": content.id,
                "queued_count": queued_count,
                "variants": results,
            },
            status=status.HTTP_202_ACCEPTED if queued_count else status.HTTP_200_OK,
        )


class MetricViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class=MetricSerializer
    def get_queryset(self):
        return MetricSnapshot.objects.filter(account__owner=self.request.user)


class AnalyticsReportView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [AnalyticsRateThrottle]

    def get(self, request):
        serializer = AnalyticsReportRequestSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        return Response(
            build_analytics_report(
                request.user,
                days=serializer.validated_data["days"],
            )
        )


class AnalyticsRecommendationsView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [AnalyticsRateThrottle]

    def post(self, request):
        serializer = AnalyticsReportRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        report = build_analytics_report(
            request.user,
            days=serializer.validated_data["days"],
        )
        try:
            return Response(generate_analytics_advice(report))
        except AnalyticsError as exc:
            return Response(
                {"detail": str(exc), "code": exc.code},
                status=exc.status_code,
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

class HealthView(APIView):
    permission_classes=[AllowAny]
    def get(self, request):
        return Response({"status":"ok","live_integrations":"opt-in"})

class AIDraftView(APIView):
    def post(self, request):
        prompt = request.data.get("prompt", "")
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 10000:
            return Response(
                {"detail": "prompt must contain 1 to 10000 characters."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        prompt = prompt.strip()
        platform = request.data.get("platform")
        if platform is not None:
            if not isinstance(platform, str) or platform not in PLATFORM_CAPTION_GUIDANCE:
                return Response(
                    {"detail": "Choose a supported platform for caption adaptation."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            return Response(generate_platform_draft(prompt, platform))
        return Response(generate_draft(prompt))
