
from django.conf import settings
from django.db import models


class Media(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    file = models.FileField(upload_to="uploads/", blank=True)
    original_filename = models.CharField(max_length=255, blank=True)
    content_type = models.CharField(max_length=100, blank=True)
    cloudinary_public_id = models.CharField(max_length=255, blank=True)
    cloudinary_resource_type = models.CharField(max_length=20, blank=True)
    cloudinary_format = models.CharField(max_length=20, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "core"
