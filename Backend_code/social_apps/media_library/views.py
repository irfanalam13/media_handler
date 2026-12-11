import logging

from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET
from rest_framework import viewsets
from rest_framework.exceptions import APIException

from social_apps.media_library.security import is_valid_public_media_token
from social_apps.media_library.services import (
    CloudinaryMediaError,
    cloudinary_is_configured,
    delete_from_cloudinary,
    fetch_from_cloudinary,
    upload_to_cloudinary,
)

from .models import Media
from .serializers import MediaSerializer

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
