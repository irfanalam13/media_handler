from datetime import timedelta
from unittest.mock import call, patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from core.models import ConnectedAccount, Draft
from core.tasks import publish_due_posts


class PublishDuePostsTests(TestCase):
    def test_due_posts_for_each_platform_are_processed_once(self):
        owner = User.objects.create_user(
            username="scheduled-post-owner",
            email="scheduled-post-owner@example.com",
            password="Strong-Local-Password-1!",
        )
        due_at = timezone.now() - timedelta(minutes=1)
        due_draft_ids = []

        for platform in ("facebook", "instagram", "linkedin", "youtube", "x", "tiktok"):
            account = ConnectedAccount.objects.create(
                owner=owner,
                platform=platform,
                external_account_id=f"scheduled-{platform}",
                display_name=f"Scheduled {platform}",
                configured=True,
            )
            draft = Draft.objects.create(
                owner=owner,
                account=account,
                text=f"Scheduled post for {platform}",
                status="scheduled",
                scheduled_for=due_at,
            )
            due_draft_ids.append(draft.id)

        future_account = ConnectedAccount.objects.create(
            owner=owner,
            platform="facebook",
            external_account_id="scheduled-future",
            display_name="Future Scheduled Page",
            configured=True,
        )
        Draft.objects.create(
            owner=owner,
            account=future_account,
            text="Not due yet",
            status="scheduled",
            scheduled_for=timezone.now() + timedelta(hours=1),
        )

        with patch("social_apps.publishing.tasks.publish_one") as publish_one:
            result = publish_due_posts.run()

        self.assertEqual(result, {"processed": len(due_draft_ids)})
        self.assertCountEqual(
            publish_one.call_args_list,
            [call(draft_id) for draft_id in due_draft_ids],
        )
