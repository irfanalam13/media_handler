import os
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from core.ai import generate_draft


class GenerateDraftTests(SimpleTestCase):
    def test_requires_api_key(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            result = generate_draft("Write a post.")

        self.assertFalse(result["available"])
        self.assertIn("GEMINI_API_KEY", result["reason"])

    @patch.dict(os.environ, {"GEMINI_API_KEY": "test-key", "GEMINI_MODEL": ""})
    @patch("google.genai.Client")
    def test_uses_current_default_model_and_returns_generated_text(self, client_class):
        client = client_class.return_value
        client.interactions.create.return_value = SimpleNamespace(
            output_text="A useful social post."
        )

        result = generate_draft("Write about a new product.")

        self.assertEqual(result["draft"], "A useful social post.")
        self.assertTrue(result["available"])
        client_class.assert_called_once_with(api_key="test-key")
        client.interactions.create.assert_called_once_with(
            model="gemini-3.6-flash",
            input=(
                "Write an original social media draft. Return only the post copy:\n\n"
                "Write about a new product."
            ),
        )

    @patch.dict(
        os.environ,
        {"GEMINI_API_KEY": "test-key", "GEMINI_MODEL": "gemini-2.0-flash"},
    )
    @patch("google.genai.Client")
    def test_replaces_retired_model_with_supported_model(self, client_class):
        client = client_class.return_value
        client.interactions.create.return_value = SimpleNamespace(output_text="Draft.")

        result = generate_draft("Write a post.")

        self.assertTrue(result["available"])
        client.interactions.create.assert_called_once_with(
            model="gemini-3.6-flash",
            input="Write an original social media draft. Return only the post copy:\n\nWrite a post.",
        )

    @patch.dict(os.environ, {"GEMINI_API_KEY": "test-key", "GEMINI_MODEL": "custom-model"})
    @patch("google.genai.Client")
    def test_reports_provider_failure_without_exposing_credentials(self, client_class):
        client_class.return_value.interactions.create.side_effect = RuntimeError("request failed")

        result = generate_draft("Write a post.")

        self.assertFalse(result["available"])
        self.assertIn("RuntimeError", result["reason"])
        self.assertIn("GEMINI_MODEL", result["reason"])
        self.assertNotIn("test-key", result["reason"])
