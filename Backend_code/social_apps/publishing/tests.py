
from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from core.models import ConnectedAccount, Media


class PublishingCapabilitiesTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="publishing-owner",
            password="Strong-Local-Password-1!",
        )
        self.client = APIClient()
        self.client.force_login(self.owner)

    def test_api_lists_only_implemented_formats_per_platform(self):
        response = self.client.get("/api/publishing/capabilities/")

        self.assertEqual(response.status_code, 200)
        formats = {
            platform["platform"]: {item["format"] for item in platform["formats"]}
            for platform in response.data
        }
        self.assertEqual(formats["instagram"], {"feed", "story", "reel"})
        self.assertEqual(formats["facebook"], {"feed", "reel"})
        self.assertEqual(formats["youtube"], {"feed", "reel"})
        self.assertEqual(formats["tiktok"], {"feed", "reel"})
        self.assertEqual(formats["linkedin"], {"feed"})
        self.assertEqual(formats["x"], {"feed"})

    def test_content_creation_rejects_unsupported_story_format(self):
        account = ConnectedAccount.objects.create(
            owner=self.owner,
            platform="facebook",
            external_account_id="page-123",
            display_name="Owner Page",
            configured=True,
        )

        response = self.client.post(
            "/api/contents/",
            {
                "source_text": "Campaign copy",
                "variants": [
                    {
                        "account": account.pk,
                        "content_format": "story",
                        "text": "",
                    },
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("does not support story", str(response.data))

    def test_instagram_story_can_be_saved_with_image_media(self):
        account = ConnectedAccount.objects.create(
            owner=self.owner,
            platform="instagram",
            external_account_id="instagram-123",
            display_name="Owner Instagram",
            configured=True,
        )
        media = Media.objects.create(
            owner=self.owner,
            original_filename="story.jpg",
            content_type="image/jpeg",
            cloudinary_public_id="social_media_handler/story-image",
            cloudinary_resource_type="image",
            cloudinary_format="jpg",
        )

        response = self.client.post(
            "/api/contents/",
            {
                "source_text": "Campaign copy",
                "variants": [
                    {
                        "account": account.pk,
                        "content_format": "story",
                        "text": "",
                        "media": [media.pk],
                    },
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.data["platform_posts"][0]["content_format"],
            "story",
        )

    def test_incomplete_story_draft_can_be_saved_but_not_queued(self):
        account = ConnectedAccount.objects.create(
            owner=self.owner,
            platform="instagram",
            external_account_id="instagram-456",
            display_name="Owner Instagram",
            configured=True,
        )
        response = self.client.post(
            "/api/contents/",
            {
                "source_text": "Campaign copy",
                "variants": [
                    {
                        "account": account.pk,
                        "content_format": "story",
                        "text": "",
                    },
                ],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        draft_id = response.data["platform_posts"][0]["id"]

        publish_response = self.client.post(f"/api/drafts/{draft_id}/publish/", {}, format="json")

        self.assertEqual(publish_response.status_code, 400)
        self.assertIn("requires media", str(publish_response.data))
