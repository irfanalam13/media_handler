from django.db import transaction
from django.db.models import Prefetch
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from core.ai import PLATFORM_CAPTION_GUIDANCE, generate_draft, generate_platform_draft
from core.throttling import PublicationRateThrottle
from social_apps.publishing.capabilities import (
    publishing_capabilities,
    validate_format_media,
)
from social_apps.publishing.services import queue_draft_publication

from .models import Content, Draft, PublishingAttempt
from .serializers import (
    ContentCreateSerializer,
    ContentPublishRequestSerializer,
    ContentSerializer,
    DraftSerializer,
    PublishRequestSerializer,
)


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
            try:
                validate_format_media(
                    draft.account,
                    draft.content_format,
                    draft.media.all(),
                    require_media=True,
                )
            except ValidationError as exc:
                return Response({"detail": str(exc.detail)}, status=400)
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
                    content_format=variant["content_format"],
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


class PublishingCapabilitiesView(APIView):
    def get(self, request):
        return Response(publishing_capabilities())
