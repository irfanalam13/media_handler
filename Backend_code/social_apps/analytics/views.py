from django.db import OperationalError
from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.models import ConnectedAccount
from core.throttling import AnalyticsRateThrottle
from social_apps.analytics.services import (
    AnalyticsError,
    build_analytics_report,
    generate_analytics_advice,
)
from social_apps.analytics.tasks import sync_view_analytics

from .models import MetricSnapshot
from .serializers import AnalyticsReportRequestSerializer, MetricSerializer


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


class AnalyticsSyncView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [AnalyticsRateThrottle]

    def post(self, request):
        if not ConnectedAccount.objects.filter(
            owner=request.user,
            configured=True,
        ).exists():
            return Response(
                {"detail": "Connect an account before syncing view analytics."},
                status=409,
            )
        try:
            task = sync_view_analytics.delay(request.user.pk)
        except OperationalError:
            return Response(
                {"detail": "The analytics sync could not be queued. Check the Celery broker and retry."},
                status=503,
            )
        return Response(
            {"queued": True, "task_id": task.id},
            status=202,
        )
