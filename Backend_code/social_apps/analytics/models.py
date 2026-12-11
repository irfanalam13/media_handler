
from django.db import models


class MetricSnapshot(models.Model):
    account = models.ForeignKey("core.ConnectedAccount", on_delete=models.CASCADE)
    collected_at = models.DateTimeField(auto_now_add=True)
    payload = models.JSONField(default=dict)

    class Meta:
        app_label = "core"
