from datetime import datetime, timezone as datetime_timezone

from django.db import transaction
from django.utils.dateparse import parse_datetime

from core.integrations import get_provider
from core.models import ConnectedAccount, Draft, SocialInteraction


def _interaction_time(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return datetime.fromtimestamp(value, tz=datetime_timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str):
        return parse_datetime(value)
    return None


def upsert_interaction(account, data, *, interaction_type, post_id=""):
    external_id = str(data.get("id") or "").strip()
    if not external_id:
        return False

    raw_metrics = data.get("metrics")
    metrics = {}
    if isinstance(raw_metrics, dict):
        metrics = {
            str(key): value
            for key, value in raw_metrics.items()
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        }

    defaults = {}
    post_value = str(data.get("post_id") or post_id or "")[:255]
    author_value = data.get("author")
    text_value = data.get("text")
    occurred_at = _interaction_time(data.get("created_at"))
    if post_value:
        defaults["post_id"] = post_value
    if author_value:
        defaults["author"] = str(author_value)[:255]
    if isinstance(text_value, str):
        defaults["text"] = text_value
    if occurred_at is not None:
        defaults["occurred_at"] = occurred_at
    if isinstance(raw_metrics, dict):
        defaults["metrics"] = metrics

    with transaction.atomic():
        interaction, created = SocialInteraction.objects.select_for_update().get_or_create(
            account=account,
            interaction_type=interaction_type,
            external_id=external_id,
            defaults=defaults,
        )
        if created:
            return True

        updated_fields = []
        text_changed = (
            "text" in defaults
            and defaults["text"] != interaction.text
        )
        for field, value in defaults.items():
            if getattr(interaction, field) != value:
                setattr(interaction, field, value)
                updated_fields.append(field)
        if text_changed:
            interaction.analysis_status = "pending"
            interaction.analysis_result = {}
            interaction.analysis_model = ""
            interaction.analysis_error_code = ""
            interaction.analysis_started_at = None
            interaction.analyzed_at = None
            updated_fields.extend(
                [
                    "analysis_status",
                    "analysis_result",
                    "analysis_model",
                    "analysis_error_code",
                    "analysis_started_at",
                    "analyzed_at",
                ]
            )
        if updated_fields:
            interaction.save(update_fields=[*updated_fields, "updated_at"])
    return False


def sync_account_interactions(account):
    provider = get_provider(account.platform)
    collected = 0

    if account.platform == "x":
        for item in provider.list_comments(account):
            if upsert_interaction(
                account,
                item,
                interaction_type="mention",
                post_id=item.get("id", ""),
            ):
                collected += 1
        return collected

    recent_post_ids = (
        Draft.objects.filter(account=account, status="published")
        .exclude(external_post_id="")
        .order_by("-id")
        .values_list("external_post_id", flat=True)
        [:100]
    )
    post_ids = list(dict.fromkeys(recent_post_ids))[:25]
    for post_id in post_ids:
        for item in provider.list_comments(account, post_id):
            if upsert_interaction(
                account,
                item,
                interaction_type="comment",
                post_id=post_id,
            ):
                collected += 1
    return collected


def process_meta_webhook(payload):
    platform_by_object = {"page": "facebook", "instagram": "instagram"}
    platform = platform_by_object.get(payload.get("object"))
    entries = payload.get("entry")
    if platform is None or not isinstance(entries, list):
        return 0

    collected = 0
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("id"):
            continue
        accounts = ConnectedAccount.objects.filter(
            platform=platform,
            external_account_id=str(entry["id"]),
            configured=True,
        )

        changes = entry.get("changes")
        if not isinstance(changes, list):
            changes = [
                {"field": entry.get("field"), "value": entry.get("value")}
            ]
        for change in changes:
            if not isinstance(change, dict):
                continue
            expected_field = "feed" if platform == "facebook" else "comments"
            if change.get("field") != expected_field:
                continue
            value = change.get("value")
            if not isinstance(value, dict):
                continue
            if platform == "facebook" and (
                value.get("item") != "comment"
                or value.get("verb") not in {"add", "edited"}
            ):
                continue

            author = value.get("from")
            if isinstance(author, dict):
                author = author.get("name") or author.get("username") or author.get("id")
            media = value.get("media")
            if isinstance(media, dict):
                media = media.get("id")
            event = {
                "id": value.get("comment_id") or value.get("id"),
                "post_id": value.get("post_id") or media or "",
                "author": author or "",
                "text": value.get("message") or value.get("text") or "",
                "created_at": value.get("created_time") or entry.get("time"),
            }
            for account in accounts:
                if upsert_interaction(
                    account,
                    event,
                    interaction_type="comment",
                    post_id=event["post_id"],
                ):
                    collected += 1
    return collected
