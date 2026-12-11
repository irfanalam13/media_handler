from rest_framework import serializers

from core.models import Media


class MediaSerializer(serializers.ModelSerializer):
    file = serializers.FileField(required=True)
    filename = serializers.SerializerMethodField()

    class Meta:
        model = Media
        fields = ["id", "file", "filename", "content_type", "created_at"]
        read_only_fields = ["owner", "filename", "created_at"]

    def get_filename(self, media):
        return media.original_filename or (media.file.name or "").rsplit("/", 1)[-1]
