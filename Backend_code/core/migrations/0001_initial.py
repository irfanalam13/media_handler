from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    initial=True
    dependencies=[migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[
        migrations.CreateModel(
            name="ConnectedAccount",
            fields=[
                ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
                ("platform",models.CharField(choices=[("instagram","Instagram"),("facebook","Facebook Pages"),("x","X"),("linkedin","LinkedIn"),("tiktok","TikTok")],max_length=20)),
                ("external_account_id",models.CharField(max_length=255)),
                ("display_name",models.CharField(max_length=255)),
                ("credential_ref",models.CharField(blank=True,help_text="Reference to server-side credentials; never store a raw token",max_length=255)),
                ("configured",models.BooleanField(default=False)),
                ("created_at",models.DateTimeField(auto_now_add=True)),
                ("owner",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to=settings.AUTH_USER_MODEL)),
            ],
            options={"unique_together":{("owner","platform","external_account_id")}},
        ),
        migrations.CreateModel(
            name="Media",
            fields=[
                ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
                ("file",models.FileField(upload_to="uploads/")),
                ("content_type",models.CharField(blank=True,max_length=100)),
                ("created_at",models.DateTimeField(auto_now_add=True)),
                ("owner",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name="Draft",
            fields=[
                ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
                ("text",models.TextField(blank=True)),
                ("status",models.CharField(choices=[("draft","Draft"),("scheduled","Scheduled"),("published","Published"),("failed","Failed")],default="draft",max_length=20)),
                ("scheduled_for",models.DateTimeField(blank=True,null=True)),
                ("external_post_id",models.CharField(blank=True,max_length=255)),
                ("account",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to="core.connectedaccount")),
                ("owner",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to=settings.AUTH_USER_MODEL)),
                ("media",models.ManyToManyField(blank=True,to="core.media")),
            ],
        ),
        migrations.CreateModel(
            name="MetricSnapshot",
            fields=[
                ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
                ("collected_at",models.DateTimeField(auto_now_add=True)),
                ("payload",models.JSONField(default=dict)),
                ("account",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to="core.connectedaccount")),
            ],
        ),
    ]
