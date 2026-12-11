from rest_framework import serializers

from core.models import MetricSnapshot


class MetricSerializer(serializers.ModelSerializer):
    class Meta:
        model = MetricSnapshot
        fields = ["account", "collected_at", "payload"]


class AnalyticsReportRequestSerializer(serializers.Serializer):
    days = serializers.IntegerField(min_value=1, max_value=365, required=False, default=30)
