import hashlib
import logging
import secrets
from datetime import timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.http import HttpResponseRedirect
from django.utils import timezone
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.fields import get_token_cipher
from core.models import ConnectedAccount, OAuthState
from core.integrations import PROVIDERS, get_provider
from core.integrations.base import IntegrationError, token_expiration

logger = logging.getLogger(__name__)


def _redirect_result(*, platform, result):
    parts = urlsplit(settings.INTEGRATION_RETURN_URL)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query.update({"integration": result, "platform": platform})
    return HttpResponseRedirect(urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), "")))


def _consume_state(platform, value):
    if not value:
        raise IntegrationError("OAuth state is missing or expired.", status_code=400, code="invalid_state")
    state_hash = hashlib.sha256(value.encode("utf-8")).hexdigest()
    with transaction.atomic():
        state = (
            OAuthState.objects.select_for_update()
            .filter(
                platform=platform,
                state_hash=state_hash,
                created_at__gte=timezone.now() - timedelta(minutes=10),
            )
            .first()
        )
        if state is None:
            raise IntegrationError("OAuth state is invalid or expired.", status_code=400, code="invalid_state")
        verifier = state.code_verifier
        owner = state.owner
        state.delete()
    return owner, verifier


class ProviderStatusView(APIView):
    def get(self, request):
        return Response([provider().status() for provider in PROVIDERS.values()])


class OAuthConnectView(APIView):
    def get(self, request, platform):
        if platform not in PROVIDERS:
            return Response({"detail": "Unsupported social platform."}, status=404)
        try:
            OAuthState.objects.filter(
                created_at__lt=timezone.now() - timedelta(minutes=10)
            ).delete()
            provider = get_provider(platform)
            provider.check_configuration()
            state_value = secrets.token_urlsafe(32)
            code_verifier = secrets.token_urlsafe(64) if provider.uses_pkce else ""
            OAuthState.objects.create(
                owner=request.user,
                platform=platform,
                state_hash=hashlib.sha256(state_value.encode("utf-8")).hexdigest(),
                code_verifier=code_verifier,
            )
            return HttpResponseRedirect(
                provider.authorization_url(state=state_value, code_verifier=code_verifier)
            )
        except (IntegrationError, ImproperlyConfigured) as exc:
            status_code = exc.status_code if isinstance(exc, IntegrationError) else 503
            code = exc.code if isinstance(exc, IntegrationError) else "token_encryption_unavailable"
            return Response({"detail": str(exc), "code": code}, status=status_code)


class OAuthCallbackView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, platform):
        if platform not in PROVIDERS:
            return Response({"detail": "Unsupported social platform."}, status=404)
        try:
            owner, code_verifier = _consume_state(platform, request.query_params.get("state", ""))
            provider = get_provider(platform)
            if request.query_params.get("error"):
                return _redirect_result(platform=platform, result="denied")
            code = request.query_params.get("code")
            if not code:
                raise IntegrationError(
                    "The provider did not return an authorization code.",
                    status_code=400,
                    code="authorization_code_missing",
                )
            tokens = provider.exchange_code(code, code_verifier=code_verifier)
            discovered = provider.account_list(tokens)
            if not discovered:
                raise IntegrationError(
                    f"No eligible {provider.display_name} accounts were found.",
                    status_code=422,
                    code="no_eligible_accounts",
                )
            saved_accounts = []
            with transaction.atomic():
                for item in discovered:
                    account, _ = ConnectedAccount.objects.update_or_create(
                        owner=owner,
                        platform=item.platform,
                        external_account_id=item.external_account_id,
                        defaults={
                            "display_name": item.display_name[:255],
                            "configured": True,
                            "access_token": item.access_token,
                            "refresh_token": item.refresh_token,
                            "token_expires_at": token_expiration(item.expires_in),
                            "scopes": list(item.scopes),
                            "provider_data": item.provider_data or {},
                            "credential_ref": "",
                        },
                    )
                    saved_accounts.append(account)
            for account in saved_accounts:
                if account.platform not in {"facebook", "instagram"}:
                    continue
                try:
                    provider.subscribe_webhook(account)
                except IntegrationError as exc:
                    account.provider_data = {
                        **account.provider_data,
                        "webhook_status": "polling_only",
                        "webhook_error_code": exc.code,
                    }
                    logger.warning(
                        "Meta webhook subscription unavailable for account %s: %s",
                        account.pk,
                        exc.code,
                    )
                else:
                    account.provider_data = {
                        **account.provider_data,
                        "webhook_status": "subscribed",
                    }
                    account.provider_data.pop("webhook_error_code", None)
                account.save(update_fields=["provider_data"])
            return _redirect_result(platform=platform, result="connected")
        except (IntegrationError, ImproperlyConfigured) as exc:
            if isinstance(exc, IntegrationError):
                result = exc.code
                status_code = exc.status_code
            else:
                result = "token_encryption_unavailable"
                status_code = 503
            return _redirect_result(platform=platform, result=result) if status_code < 500 else Response(
                {"detail": str(exc), "code": result},
                status=status_code,
            )
