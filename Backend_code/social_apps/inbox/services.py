from datetime import datetime
from datetime import timezone as datetime_timezone

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from core.integrations import get_provider
from core.integrations.base import IntegrationError
from core.models import AccountSyncState, ConnectedAccount, SocialInteraction, SocialPost


def _page_cursor(page):
    if not isinstance(page, dict):
        raise IntegrationError("The provider returned an invalid paginated response.")
    cursor = page.get("next_cursor")
    if cursor in (None, ""):
        return ""
    if isinstance(cursor, bool) or not isinstance(cursor, (int, str)):
        raise IntegrationError("The provider returned an invalid pagination cursor.")
    cursor = str(cursor)
    if len(cursor) > 2048:
        raise IntegrationError("The provider returned an oversized pagination cursor.")
    return cursor


def _interaction_time(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            if abs(value) >= 100_000_000_000:
                value /= 1000
            return datetime.fromtimestamp(value, tz=datetime_timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str):
        parsed = parse_datetime(value)
        if parsed and timezone.is_naive(parsed):
            return timezone.make_aware(parsed, datetime_timezone.utc)
        return parsed
    return None


def upsert_discovered_post(account, data):
    external_id = str(data.get("id") or "").strip()
    if not external_id:
        return None, False
    defaults = {
        "title": str(data.get("title") or "")[:500],
        "text": str(data.get("text") or ""),
        "media_type": str(data.get("media_type") or "")[:50],
        "permalink": str(data.get("permalink") or "")[:2048],
    }
    published_at = _interaction_time(data.get("created_at"))
    if published_at is not None:
        defaults["published_at"] = published_at
    post, created = SocialPost.objects.update_or_create(
        account=account,
        external_id=external_id[:255],
        defaults=defaults,
    )
    return post, created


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
    sync_state, _ = AccountSyncState.objects.get_or_create(account=account)

    if account.platform == "x":
        page = provider.list_comments_page(
            account,
            "",
            cursor=sync_state.mentions_cursor or None,
        )
        if not isinstance(page, dict) or not isinstance(page.get("results"), list):
            raise IntegrationError("The provider returned an invalid mentions list.")
        for item in page["results"]:
            if upsert_interaction(
                account,
                item,
                interaction_type="mention",
                post_id=item.get("id", ""),
            ):
                collected += 1
        sync_state.mentions_cursor = _page_cursor(page)

    try:
        posts_page = provider.list_posts_page(
            account,
            cursor=sync_state.posts_cursor or None
            if not sync_state.posts_backfill_complete
            else None,
        )
        if not isinstance(posts_page, dict) or not isinstance(posts_page.get("results"), list):
            raise IntegrationError("The provider returned an invalid post list.")
        for item in posts_page["results"]:
            if isinstance(item, dict):
                upsert_discovered_post(account, item)
        if not sync_state.posts_backfill_complete:
            sync_state.posts_cursor = _page_cursor(posts_page)
            sync_state.posts_backfill_complete = not bool(sync_state.posts_cursor)
    except IntegrationError as exc:
        sync_state.error_code = exc.code
        sync_state.last_synced_at = timezone.now()
        sync_state.save()
        raise

    if account.platform != "x":
        recent_posts = list(
            SocialPost.objects.filter(account=account)
            .exclude(comments_error_code="capability_unavailable")
            .order_by("-published_at", "-id")[:5]
        )
        recent_ids = {post.pk for post in recent_posts}
        historical_posts = list(
            SocialPost.objects.filter(
                account=account,
                comments_backfill_complete=False,
            )
            .exclude(pk__in=recent_ids)
            .order_by("created_at", "id")[:2]
        )
        for post in [*recent_posts, *historical_posts]:
            cursor = post.comments_cursor if not post.comments_backfill_complete else None
            try:
                comments_page = provider.list_comments_page(
                    account,
                    post.external_id,
                    cursor=cursor or None,
                )
                if not isinstance(comments_page, dict) or not isinstance(
                    comments_page.get("results"), list
                ):
                    raise IntegrationError("The provider returned an invalid comment list.")
                for item in comments_page["results"]:
                    if upsert_interaction(
                        account,
                        item,
                        interaction_type="comment",
                        post_id=post.external_id,
                    ):
                        collected += 1
                if not post.comments_backfill_complete:
                    post.comments_cursor = _page_cursor(comments_page)
                    post.comments_backfill_complete = not bool(post.comments_cursor)
                post.comments_error_code = ""
                post.last_comments_synced_at = timezone.now()
                post.save(
                    update_fields=[
                        "comments_cursor",
                        "comments_backfill_complete",
                        "comments_error_code",
                        "last_comments_synced_at",
                        "updated_at",
                    ]
                )
            except IntegrationError as exc:
                post.comments_error_code = exc.code
                post.save(update_fields=["comments_error_code", "updated_at"])
                if exc.code == "capability_unavailable":
                    post.comments_backfill_complete = True
                    post.save(
                        update_fields=[
                            "comments_backfill_complete",
                            "updated_at",
                        ]
                    )
                    continue
                sync_state.error_code = exc.code
                sync_state.last_synced_at = timezone.now()
                sync_state.save()
                raise

    sync_state.error_code = ""
    sync_state.last_synced_at = timezone.now()
    sync_state.save()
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
