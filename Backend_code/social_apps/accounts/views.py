import logging

from django.contrib.auth import authenticate, get_user_model, login, logout
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from core.integrations import get_provider
from core.integrations.base import IntegrationError
from core.models import AccountSyncState, SocialPost
from core.throttling import LoginRateThrottle, PublicationRateThrottle

from .models import ConnectedAccount
from .serializers import AccountSerializer, LoginSerializer

logger = logging.getLogger(__name__)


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
    @action(detail=True, methods=["get"], url_path="posts")
    def posts(self, request, pk=None):
        account = self.get_object()
        if not account.configured:
            return Response(
                {"detail": "Authorize this account before discovering posts.", "code": "not_connected"},
                status=409,
            )
        sync_state = AccountSyncState.objects.filter(account=account).first()
        posts = SocialPost.objects.filter(account=account).order_by("-published_at", "-id")
        try:
            offset = int(request.query_params.get("cursor", "0"))
        except ValueError:
            return Response({"detail": "cursor must be a non-negative integer."}, status=400)
        if offset < 0:
            return Response({"detail": "cursor must be a non-negative integer."}, status=400)
        if offset > 1_000_000:
            return Response({"detail": "cursor is outside the supported range."}, status=400)
        page_size = 50
        page_posts = list(posts[offset : offset + page_size + 1])
        has_more = len(page_posts) > page_size
        page_posts = page_posts[:page_size]
        if account.platform == "tiktok":
            limitation = "TikTok video discovery requires the video.list permission. Reconnect if the account has not granted it; TikTok comments are not available through this integration."
        elif account.platform == "x":
            limitation = "X post discovery is available, but this integration can only import mentions, not every reply thread on your posts."
        elif account.platform == "linkedin":
            limitation = "LinkedIn post and comment discovery requires approved Community Management API access and the r_member_social scope."
        else:
            limitation = ""
        return Response(
            {
                "results": [
                    {
                        "id": post.external_id,
                        "title": post.title,
                        "text": post.text,
                        "media_type": post.media_type,
                        "permalink": post.permalink,
                        "published_at": post.published_at,
                        "comments_backfill_complete": post.comments_backfill_complete,
                        "comments_error_code": post.comments_error_code,
                        "last_comments_synced_at": post.last_comments_synced_at,
                    }
                    for post in page_posts
                ],
                "count": posts.count(),
                "next_cursor": str(offset + page_size) if has_more else None,
                "sync": {
                    "posts_backfill_complete": (
                        sync_state.posts_backfill_complete if sync_state else False
                    ),
                    "last_synced_at": sync_state.last_synced_at if sync_state else None,
                    "error_code": sync_state.error_code if sync_state else "",
                },
                "limitation": limitation,
            }
        )

    @action(detail=True, methods=["post"], url_path="sync")
    def sync(self, request, pk=None):
        account = self.get_object()
        if not account.configured:
            return Response(
                {"detail": "Authorize this account before syncing posts and comments.", "code": "not_connected"},
                status=409,
            )
        from core.tasks import sync_social_interactions

        task = sync_social_interactions.delay([account.pk])
        return Response(
            {"detail": "Post and comment sync queued.", "task_id": task.id},
            status=status.HTTP_202_ACCEPTED,
        )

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
                page = provider.list_comments_page(
                    account,
                    post_id,
                    cursor=request.query_params.get("cursor") or None,
                )
                return Response(page)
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
