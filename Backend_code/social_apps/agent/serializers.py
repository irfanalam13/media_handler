from rest_framework import serializers


class AgentControlSerializer(serializers.Serializer):
    paused = serializers.BooleanField()
