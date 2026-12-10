import hashlib
import hmac
import json
import os

from django.http import HttpResponse
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from kombu.exceptions import OperationalError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from core.tasks import process_meta_webhook


@method_decorator(csrf_exempt, name="dispatch")
class MetaWebhookView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        verify_token = os.getenv("META_WEBHOOK_VERIFY_TOKEN", "").strip()
        if not verify_token:
            return Response(
                {"detail": "META_WEBHOOK_VERIFY_TOKEN is not configured."},
                status=503,
            )
        supplied_token = request.query_params.get("hub.verify_token", "")
        challenge = request.query_params.get("hub.challenge", "")
        if (
            request.query_params.get("hub.mode") != "subscribe"
            or not challenge
            or not hmac.compare_digest(
                supplied_token.encode("utf-8"),
                verify_token.encode("utf-8"),
            )
        ):
            return Response({"detail": "Invalid webhook verification request."}, status=403)
        return HttpResponse(challenge, content_type="text/plain")

    def post(self, request):
        app_secret = os.getenv("META_APP_SECRET", "").strip()
        if not app_secret:
            return Response({"detail": "Meta webhook signing is not configured."}, status=503)

        signature = request.headers.get("X-Hub-Signature-256", "")
        expected = "sha256=" + hmac.new(
            app_secret.encode("utf-8"),
            request.body,
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(
            signature.encode("utf-8"),
            expected.encode("ascii"),
        ):
            return Response({"detail": "Invalid webhook signature."}, status=403)

        try:
            payload = json.loads(request.body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return Response({"detail": "Webhook body must be valid JSON."}, status=400)
        if (
            not isinstance(payload, dict)
            or not isinstance(payload.get("object"), str)
            or not isinstance(payload.get("entry"), list)
        ):
            return Response({"detail": "Webhook payload has an invalid shape."}, status=400)

        try:
            process_meta_webhook.apply_async(args=[payload])
        except OperationalError:
            return Response(
                {"detail": "Webhook processing is temporarily unavailable."},
                status=503,
            )
        return Response(status=200)
