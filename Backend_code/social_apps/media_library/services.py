import os
from urllib.parse import urlsplit
from uuid import uuid4

import cloudinary
import cloudinary.uploader
import cloudinary.utils
import httpx


class CloudinaryMediaError(Exception):
    pass


def cloudinary_is_configured():
    return bool(
        os.getenv("CLOUDINARY_URL", "").strip()
        or all(
            os.getenv(name, "").strip()
            for name in (
                "CLOUDINARY_CLOUD_NAME",
                "CLOUDINARY_API_KEY",
                "CLOUDINARY_API_SECRET",
            )
        )
    )


def _ensure_cloudinary_configuration():
    configuration = cloudinary.config(secure=True)
    if not all(
        (
            configuration.cloud_name,
            configuration.api_key,
            configuration.api_secret,
        )
    ):
        raise CloudinaryMediaError(
            "Cloudinary credentials are incomplete. Configure CLOUDINARY_URL."
        )
    return configuration


def upload_to_cloudinary(uploaded_file):
    _ensure_cloudinary_configuration()
    uploaded_file.seek(0)
    try:
        result = cloudinary.uploader.upload(
            uploaded_file,
            public_id=f"social_media_handler/{uuid4().hex}",
            resource_type="auto",
            type="authenticated",
            overwrite=False,
            use_filename=False,
            unique_filename=False,
        )
    except cloudinary.exceptions.Error as exc:
        raise CloudinaryMediaError(
            "Cloudinary rejected the upload. Check credentials, account permissions, and upload limits."
        ) from exc

    public_id = result.get("public_id")
    resource_type = result.get("resource_type")
    if not public_id or not resource_type:
        raise CloudinaryMediaError("Cloudinary returned incomplete media metadata.")

    return {
        "public_id": public_id,
        "resource_type": resource_type,
        "format": result.get("format", ""),
    }


def fetch_from_cloudinary(media):
    _ensure_cloudinary_configuration()
    url, _ = cloudinary.utils.cloudinary_url(
        media.cloudinary_public_id,
        format=media.cloudinary_format or None,
        resource_type=media.cloudinary_resource_type,
        type="authenticated",
        sign_url=True,
        secure=True,
    )
    try:
        response = httpx.get(url, timeout=30.0)
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise CloudinaryMediaError(
            f"Cloudinary media retrieval failed with HTTP {exc.response.status_code}."
        ) from exc
    except httpx.RequestError as exc:
        raise CloudinaryMediaError("Cloudinary media could not be reached.") from exc
    return response.content


def signed_cloudinary_delivery_url(media, public_base_url):
    configuration = _ensure_cloudinary_configuration()
    expected_base = f"https://res.cloudinary.com/{configuration.cloud_name}"
    parsed_base = urlsplit(public_base_url.rstrip("/"))
    if (
        parsed_base.scheme != "https"
        or parsed_base.hostname != "res.cloudinary.com"
        or parsed_base.path.rstrip("/") != f"/{configuration.cloud_name}"
        or parsed_base.query
        or parsed_base.fragment
    ):
        raise CloudinaryMediaError(
            "Set PUBLIC_MEDIA_BASE_URL to https://res.cloudinary.com/<cloud_name> using the cloud name in CLOUDINARY_URL."
        )

    url, _ = cloudinary.utils.cloudinary_url(
        media.cloudinary_public_id,
        format=media.cloudinary_format or None,
        resource_type=media.cloudinary_resource_type,
        type="authenticated",
        sign_url=True,
        secure=True,
    )
    if not url.startswith(expected_base + "/"):
        raise CloudinaryMediaError("Cloudinary generated a delivery URL for a different cloud.")
    return url


def delete_from_cloudinary(media):
    _ensure_cloudinary_configuration()
    try:
        result = cloudinary.uploader.destroy(
            media.cloudinary_public_id,
            resource_type=media.cloudinary_resource_type,
            type="authenticated",
            invalidate=True,
        )
    except cloudinary.exceptions.Error as exc:
        raise CloudinaryMediaError("Cloudinary could not delete this media asset.") from exc

    if result.get("result") not in {"ok", "not found"}:
        raise CloudinaryMediaError("Cloudinary did not confirm media deletion.")
