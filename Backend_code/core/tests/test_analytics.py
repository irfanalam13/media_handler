import json
import os
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APITestCase

from core.analytics import AnalyticsError, build_analytics_report, generate_analytics_advice
from core.models import ConnectedAccount, MetricSnapshot


class AnalyticsReportTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="analytics-owner",
            password="Strong-Local-Password-1!",
        )
        self.other_owner = User.objects.create_user(
            username="analytics-other-owner",
            password="Strong-Local-Password-1!",
        )
        self.account = ConnectedAccount.objects.create(
            owner=self.owner,
            platform="x",
            external_account_id="analytics-x",
            display_name="Owner X",
        )
        self.other_account = ConnectedAccount.objects.create(
            owner=self.other_owner,
            platform="youtube",
            external_account_id="private-channel",
            display_name="Private channel",
        )

    def add_snapshot(self, account, collected_at, payload):
        snapshot = MetricSnapshot.objects.create(account=account, payload=payload)
        MetricSnapshot.objects.filter(id=snapshot.id).update(collected_at=collected_at)

    def test_report_normalizes_provider_metrics_and_computes_snapshot_changes(self):
        now = timezone.now()
        self.add_snapshot(
            self.account,
            now - timedelta(days=10),
            {"supported": True, "public_metrics": {"followers_count": 100, "tweet_count": 20}},
        )
        self.add_snapshot(
            self.account,
            now,
            {"supported": True, "public_metrics": {"followers_count": 125, "tweet_count": 27}},
        )
        self.add_snapshot(
            self.other_account,
            now,
            {"supported": True, "subscriberCount": 999},
        )

        report = build_analytics_report(self.owner, days=30)

        self.assertEqual(len(report["accounts"]), 1)
        self.assertEqual(report["accounts"][0]["metrics"]["audience_count"], 125)
        self.assertEqual(report["accounts"][0]["changes"]["audience_count"], 25)
        self.assertEqual(report["accounts"][0]["changes"]["published_content_count"], 7)
        self.assertEqual(
            report["comparisons"]["audience_count"],
            [
                {
                    "account_id": self.account.id,
                    "account_name": "Owner X",
                    "platform": "x",
                    "value": 125,
                }
            ],
        )
        self.assertFalse(report["content_performance"]["available"])
        self.assertNotIn("Private channel", str(report))

    def test_report_does_not_infer_growth_without_two_snapshots(self):
        self.add_snapshot(
            self.account,
            timezone.now(),
            {"supported": True, "public_metrics": {"followers_count": 100}},
        )

        report = build_analytics_report(self.owner, days=30)

        self.assertEqual(report["accounts"][0]["metrics"], {"audience_count": 100})
        self.assertEqual(report["accounts"][0]["changes"], {})

    def test_ai_recommendations_must_reference_report_evidence(self):
        snapshot = MetricSnapshot.objects.create(
            account=self.account,
            payload={"public_metrics": {"followers_count": 100}},
        )
        report = build_analytics_report(self.owner, days=30)
        response = SimpleNamespace(
            text=json.dumps(
                {
                    "summary": "Use the available audience data.",
                    "recommendations": [
                        {
                            "title": "Track growth",
                            "detail": "Review audience changes after more snapshots.",
                            "evidence_keys": ["not-in-this-report"],
                            "confidence": "low",
                        }
                    ],
                }
            )
        )

        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=False),
            patch("google.generativeai.configure"),
            patch(
                "google.generativeai.GenerativeModel",
                return_value=SimpleNamespace(
                    generate_content=lambda *args, **kwargs: response
                ),
            ),
        ):
            with self.assertRaises(AnalyticsError) as raised:
                generate_analytics_advice(report)

        self.assertEqual(raised.exception.code, "analytics_ai_invalid_evidence")
        self.assertTrue(MetricSnapshot.objects.filter(id=snapshot.id).exists())


class AnalyticsReportApiTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="analytics-api-owner",
            password="Strong-Local-Password-1!",
        )
        self.client.force_authenticate(self.owner)

    def test_report_rejects_out_of_range_window(self):
        response = self.client.get("/api/analytics/report/?days=0")

        self.assertEqual(response.status_code, 400)
