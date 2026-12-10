from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase

from core.cloudinary_media import (
    CloudinaryMediaError,
    delete_from_cloudinary,
    fetch_from_cloudinary,
    signed_cloudinary_delivery_url,
    upload_to_cloudinary,
)


class CloudinaryMediaTests(SimpleTestCase):
    @patch(
        "core.cloudinary_media.cloudinary.config",
        return_value=SimpleNamespace(
            cloud_name="test-cloud",
            api_key="test-key",
            api_secret="test-secret",
        ),
    )
    @patch(
        "core.cloudinary_media.cloudinary.uploader.upload",
        return_value={
            "public_id": "social_media_handler/random-id",
            "resource_type": "image",
            "format": "jpg",
        },
    )
    def test_upload_uses_authenticated_cloudinary_assets(self, upload, _config):
        uploaded_file = SimpleUploadedFile(
            "photo.jpg",
            b"jpeg bytes",
            content_type="image/jpeg",
        )

        asset = upload_to_cloudinary(uploaded_file)

        self.assertEqual(
            asset,
            {
                "public_id": "social_media_handler/random-id",
                "resource_type": "image",
                "format": "jpg",
            },
        )
        self.assertTrue(upload.call_args.kwargs["public_id"].startswith("social_media_handler/"))
        self.assertEqual(upload.call_args.kwargs["resource_type"], "auto")
        self.assertEqual(upload.call_args.kwargs["type"], "authenticated")
        self.assertFalse(upload.call_args.kwargs["overwrite"])

    @patch(
        "core.cloudinary_media.cloudinary.config",
        return_value=SimpleNamespace(
            cloud_name="test-cloud",
            api_key="test-key",
            api_secret="test-secret",
        ),
    )
    @patch(
        "core.cloudinary_media.cloudinary.utils.cloudinary_url",
        return_value=("https://signed.cloudinary.test/media.jpg", {}),
    )
    @patch("core.cloudinary_media.httpx.get")
    def test_fetch_uses_a_signed_authenticated_delivery_url(self, get, url_builder, _config):
        get.return_value = Mock(content=b"jpeg bytes")
        media = SimpleNamespace(
            cloudinary_public_id="social_media_handler/random-id",
            cloudinary_resource_type="image",
            cloudinary_format="jpg",
        )

        content = fetch_from_cloudinary(media)

        self.assertEqual(content, b"jpeg bytes")
        url_builder.assert_called_once_with(
            "social_media_handler/random-id",
            format="jpg",
            resource_type="image",
            type="authenticated",
            sign_url=True,
            secure=True,
        )
        get.assert_called_once_with("https://signed.cloudinary.test/media.jpg", timeout=30.0)
        get.return_value.raise_for_status.assert_called_once()

    @patch(
        "core.cloudinary_media.cloudinary.config",
        return_value=SimpleNamespace(
            cloud_name="test-cloud",
            api_key="test-key",
            api_secret="test-secret",
        ),
    )
    @patch("core.cloudinary_media.cloudinary.uploader.destroy", return_value={"result": "ok"})
    def test_delete_uses_authenticated_cloudinary_asset_type(self, destroy, _config):
        media = SimpleNamespace(
            cloudinary_public_id="social_media_handler/random-id",
            cloudinary_resource_type="image",
        )

        delete_from_cloudinary(media)

        destroy.assert_called_once_with(
            "social_media_handler/random-id",
            resource_type="image",
            type="authenticated",
            invalidate=True,
        )

    @patch(
        "core.cloudinary_media.cloudinary.config",
        return_value=SimpleNamespace(
            cloud_name="test-cloud",
            api_key="test-key",
            api_secret="test-secret",
        ),
    )
    @patch(
        "core.cloudinary_media.cloudinary.utils.cloudinary_url",
        return_value=(
            "https://res.cloudinary.com/test-cloud/image/authenticated/s--signature--/v1/image.jpg",
            {},
        ),
    )
    def test_delivery_url_is_signed_and_validates_the_cloudinary_base(
        self,
        url_builder,
        _config,
    ):
        media = SimpleNamespace(
            cloudinary_public_id="social_media_handler/image",
            cloudinary_resource_type="image",
            cloudinary_format="jpg",
        )

        url = signed_cloudinary_delivery_url(
            media,
            "https://res.cloudinary.com/test-cloud",
        )

        self.assertTrue(url.endswith("/image.jpg"))
        url_builder.assert_called_once_with(
            "social_media_handler/image",
            format="jpg",
            resource_type="image",
            type="authenticated",
            sign_url=True,
            secure=True,
        )

    @patch(
        "core.cloudinary_media.cloudinary.config",
        return_value=SimpleNamespace(
            cloud_name="test-cloud",
            api_key="test-key",
            api_secret="test-secret",
        ),
    )
    def test_delivery_url_rejects_a_mismatched_cloud_name(self, _config):
        media = SimpleNamespace(cloudinary_public_id="social_media_handler/image")

        with self.assertRaises(CloudinaryMediaError):
            signed_cloudinary_delivery_url(
                media,
                "https://res.cloudinary.com/another-cloud",
            )
