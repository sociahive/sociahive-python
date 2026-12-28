"""Scheduler resources: media, signatures, posting slots, review links, plugs,
link clicks, calendar, client invites, RSS feeds and webhooks.

Return types are the TypedDicts in ``_generated.py``, generated from the v1
OpenAPI spec. Each method returns the ``data`` of the response envelope.

Several features roll out per account: until a feature reaches your account its
endpoints raise ``SociaHiveError`` with ``status == 403`` and
``code == "feature_disabled"``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Iterable, Literal, Union
from urllib.parse import quote

from . import _generated as api
from .errors import SociaHiveError

if TYPE_CHECKING:
    from .client import SociaHive

MimeType = Literal["image/jpeg", "image/png", "image/webp", "video/mp4", "video/quicktime"]


def _ids(account_ids: Iterable[str] | None) -> str | None:
    if account_ids is None:
        return None
    return ",".join(account_ids)


def _seg(value: str) -> str:
    return quote(value, safe="")


class _Base:
    def __init__(self, client: "SociaHive") -> None:
        self._client = client

    def _data(self, method: str, path: str, *, params: dict[str, Any] | None = None, json: Any = None) -> Any:
        return self._client._request_data(method, path, params=params, json=json)


class Media(_Base):
    def list(
        self, *,
        kind: Literal["image", "video"] | None = None,
        tag: str | None = None,
        q: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> api.MediaLibraryPage:
        """Your media library, newest first. Pass ``next_cursor`` as ``cursor`` for the next page."""
        return self._data("GET", "/media-library", params={
            "kind": kind, "tag": tag, "q": q, "limit": limit, "cursor": cursor,
        })

    def upload_from_url(self, url: str) -> api.UploadFromUrlResponse:
        """Copy a public image or video URL into SociaHive storage."""
        return self._data("POST", "/uploads/from-url", json={"url": url})

    def presign(self, *, filename: str, mime_type: MimeType, size_bytes: int) -> api.PresignUploadResponse:
        return self._data("POST", "/uploads/presign", json={
            "filename": filename, "mime_type": mime_type, "size_bytes": size_bytes,
        })

    def verify(self, *, key: str, purpose: Literal["scheduler"] | None = None, filename: str | None = None) -> api.VerifyUploadResponse:
        body: dict[str, Any] = {"key": key}
        if purpose is not None:
            body["purpose"] = purpose
        if filename is not None:
            body["filename"] = filename
        return self._data("POST", "/uploads/verify", json=body)

    def upload(self, data: bytes, *, filename: str, mime_type: MimeType) -> dict[str, Any]:
        """Upload bytes in one call (presign, PUT, verify). The file is added to
        the media library. Returns the verify result plus ``key`` and ``public_url``."""
        presigned = self.presign(filename=filename, mime_type=mime_type, size_bytes=len(data))
        headers = {"Content-Type": mime_type, **(presigned.get("required_headers") or {})}
        put = self._client._put_bytes(presigned["upload_url"], data, headers)
        if not 200 <= put < 300:
            raise SociaHiveError(f"Upload failed with HTTP {put}", status=put, code="upload_failed")
        verified = dict(self.verify(key=presigned["key"], purpose="scheduler", filename=filename))
        verified["key"] = presigned["key"]
        verified["public_url"] = verified.get("public_url") or presigned["public_url"]
        return verified

    def generate_image(self, *, aspect: Literal["square", "portrait", "landscape"], **kwargs: Any) -> api.GenerateImageResponse:
        """Up to 4 AI images from ``prompt`` or ``caption``. Added to the media library."""
        return self._data("POST", "/media/generate-image", json={"aspect": aspect, **kwargs})

    def image_allowance(self) -> api.AiImageAllowance:
        return self._data("GET", "/media/generate-image")["allowance"]


class Signatures(_Base):
    def list(self) -> api.SignatureList:
        return self._data("GET", "/signatures")

    def create(self, *, name: str, text: str, **kwargs: Any) -> api.Signature:
        return self._data("POST", "/signatures", json={"name": name, "text": text, **kwargs})

    def update(self, signature_id: str, **patch: Any) -> api.Signature:
        return self._data("PATCH", f"/signatures/{_seg(signature_id)}", json=patch)

    def delete(self, signature_id: str) -> dict[str, Any]:
        return self._data("DELETE", f"/signatures/{_seg(signature_id)}")


class PostingSlots(_Base):
    def list(self, *, account_ids: Iterable[str] | None = None) -> list[api.PostingSlot]:
        return self._data("GET", "/posting-slots", params={"account_ids": _ids(account_ids)})

    def create(self, *, account_ids: list[str], weekday: int, timezone: str, **kwargs: Any) -> api.PostingSlot:
        """A weekly posting time. Pass ``time="09:00"`` or ``minutes=540``."""
        return self._data("POST", "/posting-slots", json={
            "account_ids": account_ids, "weekday": weekday, "timezone": timezone, **kwargs,
        })

    def update(self, slot_id: str, **patch: Any) -> api.PostingSlot:
        return self._data("PATCH", f"/posting-slots/{_seg(slot_id)}", json=patch)

    def delete(self, slot_id: str) -> dict[str, Any]:
        return self._data("DELETE", f"/posting-slots/{_seg(slot_id)}")

    def occurrences(
        self, *, from_: str, to: str, timezone: str | None = None, account_ids: Iterable[str] | None = None,
    ) -> list[api.SlotOccurrence]:
        return self._data("GET", "/posting-slots/occurrences", params={
            "from": from_, "to": to, "timezone": timezone, "account_ids": _ids(account_ids),
        })

    def find_slot(self, *, account_ids: Iterable[str], after: str | None = None) -> api.FreeSlot:
        """The next free slot of these accounts, held for you for 10 minutes.
        Create the post with ``scheduled_at`` = ``at`` to keep it."""
        return self._data("GET", "/find-slot", params={"account_ids": _ids(account_ids), "after": after})


class ReviewLinks(_Base):
    def list(self, post_id: str) -> api.ReviewSummary:
        return self._data("GET", f"/posts/{_seg(post_id)}/review-links")

    def create(self, post_id: str, *, reviewer_name: str | None = None) -> api.ReviewLink:
        """Make a client review link. The URL is returned once; store it."""
        body = {"reviewer_name": reviewer_name} if reviewer_name else {}
        return self._data("POST", f"/posts/{_seg(post_id)}/review-links", json=body)

    def revoke(self, post_id: str, link_id: str) -> api.ReviewLink:
        return self._data("DELETE", f"/posts/{_seg(post_id)}/review-links", params={"link_id": link_id})


class Plugs(_Base):
    def list(self, post_id: str) -> api.PostPlugs:
        return self._data("GET", f"/posts/{_seg(post_id)}/plugs")

    def arm(self, post_id: str, *, account_id: str, trigger: dict[str, Any], action: dict[str, Any]) -> api.Plug:
        """Repost or comment once when the metric reaches the threshold. This acts on a real audience."""
        return self._data("POST", f"/posts/{_seg(post_id)}/plugs", json={
            "account_id": account_id, "trigger": trigger, "action": action,
        })

    def delete(self, post_id: str, plug_id: str) -> dict[str, Any]:
        return self._data("DELETE", f"/posts/{_seg(post_id)}/plugs", params={"plug_id": plug_id})


class LinkClicks(_Base):
    def get(self, post_id: str) -> api.LinkClicks:
        return self._data("GET", f"/posts/{_seg(post_id)}/link-clicks")


class Calendar(_Base):
    def month(self, *, year: int | None = None, month: int | None = None, timezone: str | None = None, **kwargs: Any) -> dict[str, Any]:
        return self._data("GET", "/calendar", params={"year": year, "month": month, "timezone": timezone, **kwargs})

    def duplicate(self, post_id: str) -> api.Post:
        return self._data("POST", f"/posts/{_seg(post_id)}/duplicate")

    def stats(self, post_id: str) -> dict[str, Any]:
        return self._data("GET", f"/calendar-actions/posts/{_seg(post_id)}/stats")


class ClientInvites(_Base):
    def list(self, *, group_id: str | None = None) -> list[api.ClientInvite]:
        return self._data("GET", "/client-invites", params={"group_id": group_id})

    def create(self, *, group_id: str, **kwargs: Any) -> api.ClientInvite:
        """Invite a client to connect accounts to an account group. The URL is returned once."""
        return self._data("POST", "/client-invites", json={"group_id": group_id, **kwargs})

    def revoke(self, invite_id: str) -> api.ClientInvite:
        return self._data("DELETE", "/client-invites", params={"invite_id": invite_id})


class RssFeeds(_Base):
    def list(self) -> list[api.RssFeed]:
        return self._data("GET", "/rss-feeds")

    def create(self, *, url: str, **kwargs: Any) -> api.RssFeed:
        return self._data("POST", "/rss-feeds", json={"url": url, **kwargs})

    def update(self, feed_id: str, **patch: Any) -> api.RssFeed:
        return self._data("PATCH", f"/rss-feeds/{_seg(feed_id)}", json=patch)

    def pause(self, feed_id: str, paused: bool = True) -> api.RssFeed:
        return self._data("POST", f"/rss-feeds/{_seg(feed_id)}/pause", json={"paused": paused})


WebhookEvent = Union[
    Literal[
        "post.published", "post.failed", "post.review_decision", "post.plug_fired",
        "flow.triggered", "flow.completed", "flow.error", "message.received",
        "comment.received", "account.disconnected", "whatsapp.template_status",
    ],
    str,
]


class Webhooks(_Base):
    """Outbound webhook subscriptions. ``create`` returns ``signing_secret`` once."""

    def list(self) -> list[dict[str, Any]]:
        return self._data("GET", "/webhooks")

    def create(
        self, *,
        target_url: str,
        events: list[WebhookEvent],
        integration_type: str | None = None,
        account_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"target_url": target_url, "events": events}
        if integration_type is not None:
            body["integration_type"] = integration_type
        if account_ids is not None:
            body["account_ids"] = account_ids
        return self._data("POST", "/webhooks", json=body)

    def update(self, webhook_id: str, **patch: Any) -> dict[str, Any]:
        return self._data("PATCH", f"/webhooks/{_seg(webhook_id)}", json=patch)

    def delete(self, webhook_id: str) -> None:
        self._data("DELETE", f"/webhooks/{_seg(webhook_id)}")


def _drop_none(body: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in body.items() if v is not None}


class Approvals(_Base):
    """Approval steps: posts waiting for you, and the decision on the current step.
    An approved post goes out at its scheduled time."""

    def list(
        self, *,
        scope: Literal["assigned", "managed"] | None = None,
        group_id: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        """Posts waiting for your approval: ``items``, ``next_cursor``, ``truncated``."""
        return self._data("GET", "/approvals", params={"scope": scope, "group_id": group_id, "limit": limit, "cursor": cursor})

    def get(self, post_id: str) -> api.ApprovalView:
        return self._data("GET", f"/approvals/{_seg(post_id)}")

    def approve(
        self, post_id: str, *,
        comment: str | None = None,
        content_hash: str | None = None,
        step_index: int | None = None,
    ) -> dict[str, Any]:
        """Approve the current step. Send ``content_hash`` (from ``list`` or ``get``) so a post
        edited since is refused. Returns the whole body: ``undo`` (a ``batch_id``, valid
        30 seconds) sits next to ``data`` when Approve can be undone."""
        return self._client._request("POST", f"/approvals/{_seg(post_id)}/decision", json=_drop_none({
            "decision": "approved", "comment": comment, "content_hash": content_hash, "step_index": step_index,
        }))

    def request_changes(self, post_id: str, *, comment: str, content_hash: str | None = None) -> api.ApprovalView:
        return self._data("POST", f"/approvals/{_seg(post_id)}/request-changes", json=_drop_none({
            "comment": comment, "content_hash": content_hash,
        }))

    def undo(self, batch_id: str) -> dict[str, Any]:
        """Undo an Approve within 30 seconds, with the ``batch_id`` from its ``undo``."""
        return self._data("POST", "/approvals/undo", json={"batch_id": batch_id})


class Comments(_Base):
    """Comments on a post, for your team or visible to your client."""

    def list(self, post_id: str) -> api.PostCommentThreads:
        return self._data("GET", f"/comments/{_seg(post_id)}")

    def add(
        self, post_id: str, *,
        body: str,
        visibility: Literal["team", "client"] | None = None,
        parent_id: str | None = None,
        **kwargs: Any,
    ) -> api.PostComment:
        """Add a comment, or a reply with ``parent_id``. ``visibility="client"`` shows it on the review page."""
        return self._data("POST", f"/comments/{_seg(post_id)}", json=_drop_none({
            "body": body, "visibility": visibility, "parent_id": parent_id, **kwargs,
        }))

    def resolve(self, post_id: str, comment_id: str) -> dict[str, Any]:
        return self._data("POST", f"/comments/{_seg(post_id)}/{_seg(comment_id)}/resolve")

    def inbox(self, *, limit: int | None = None, cursor: str | None = None) -> dict[str, Any]:
        """Open threads on posts you own, review or are mentioned in: ``items``, ``next_cursor``."""
        return self._data("GET", "/comments/inbox", params={"limit": limit, "cursor": cursor})

    def mark_seen(self, post_id: str, thread_id: str | None = None) -> dict[str, Any]:
        return self._data("POST", "/comments/inbox/seen", json=_drop_none({"post_id": post_id, "thread_id": thread_id}))


class YouTube(_Base):
    """Videos, playlists, comments and captions on a YouTube channel, whether or
    not SociaHive posted them. ``account_id`` may be left out when one YouTube
    channel is connected."""

    def videos(
        self, *,
        account_id: str | None = None,
        limit: int | None = None,
        page_token: str | None = None,
    ) -> dict[str, Any]:
        """The channel's videos and Shorts, newest first: ``videos``, ``next_page_token``."""
        return self._data("GET", "/youtube/videos", params={
            "account_id": account_id, "limit": limit, "page_token": page_token,
        })

    def update_video(
        self, video_id: str, *,
        account_id: str | None = None,
        title: str | None = None,
        description: str | None = None,
        tags: Iterable[str] | None = None,
        category_id: str | None = None,
        privacy: Literal["public", "unlisted", "private"] | None = None,
        embeddable: bool | None = None,
        license: Literal["youtube", "creativeCommon"] | None = None,
    ) -> api.YouTubeVideo:
        """Change the fields you pass; the rest stay as they are. Up to 30 edits a day."""
        return self._data("PATCH", f"/youtube/videos/{_seg(video_id)}", json=_drop_none({
            "account_id": account_id,
            "title": title,
            "description": description,
            "tags": None if tags is None else [*tags],
            "category_id": category_id,
            "privacy": privacy,
            "embeddable": embeddable,
            "license": license,
        }))

    def playlists(self, *, account_id: str | None = None) -> dict[str, Any]:
        return self._data("GET", "/youtube/playlists", params={"account_id": account_id})

    def add_to_playlist(
        self, video_id: str, *,
        playlist_id: str | None = None,
        playlist_title: str | None = None,
        privacy: Literal["public", "unlisted", "private"] | None = None,
        account_id: str | None = None,
    ) -> dict[str, Any]:
        """Add a video to a playlist, by id or title. A title no playlist has creates it."""
        return self._data("POST", "/youtube/playlists/items", json=_drop_none({
            "account_id": account_id,
            "video_id": video_id,
            "playlist_id": playlist_id,
            "playlist_title": playlist_title,
            "privacy": privacy,
        }))

    def comments(
        self, *,
        account_id: str | None = None,
        video_id: str | None = None,
        status: Literal["published", "held"] | None = None,
        limit: int | None = None,
        page_token: str | None = None,
    ) -> dict[str, Any]:
        """Comments on the channel or one video, newest first. ``status="held"`` returns the ones waiting for review."""
        return self._data("GET", "/youtube/comments", params={
            "account_id": account_id, "video_id": video_id, "status": status, "limit": limit, "page_token": page_token,
        })

    def moderate_comments(
        self, comment_ids: Iterable[str], action: Literal["hold", "publish", "reject", "delete"], *,
        account_id: str | None = None,
    ) -> dict[str, Any]:
        """Up to 50 comments at once. A rejected comment cannot be published again."""
        return self._data("POST", "/youtube/comments/moderate", json=_drop_none({
            "account_id": account_id, "comment_ids": [*comment_ids], "action": action,
        }))

    def set_captions(
        self, video_id: str, captions_url: str, language: str, *,
        name: str | None = None,
        replace: bool | None = None,
        account_id: str | None = None,
    ) -> dict[str, Any]:
        """Captions from an .srt or .vtt link. ``replace=True`` replaces the ones the video has in that language."""
        return self._data("POST", f"/youtube/videos/{_seg(video_id)}/captions", json=_drop_none({
            "account_id": account_id, "captions_url": captions_url, "language": language, "name": name, "replace": replace,
        }))


class Facebook(_Base):
    """Posts on a connected Facebook Page, whether or not SociaHive published
    them, and their comments. ``account_id`` may be left out when one Page is
    connected."""

    def posts(
        self, *,
        account_id: str | None = None,
        limit: int | None = None,
        page_token: str | None = None,
    ) -> dict[str, Any]:
        """The Page's posts, newest first: ``posts``, ``next_page_token``."""
        return self._data("GET", "/facebook/posts", params={"account_id": account_id, "limit": limit, "page_token": page_token})

    def update_post(
        self, post_id: str, *,
        text: str | None = None,
        title: str | None = None,
        account_id: str | None = None,
    ) -> dict[str, Any]:
        """Edit a published post. Facebook only allows this for posts made through SociaHive. Up to 50 edits a day."""
        return self._data("PATCH", f"/facebook/posts/{_seg(post_id)}", json=_drop_none({"account_id": account_id, "text": text, "title": title}))

    def delete_post(self, post_id: str, *, account_id: str | None = None) -> dict[str, Any]:
        """Delete a post from the Page. This cannot be undone."""
        return self._data("DELETE", f"/facebook/posts/{_seg(post_id)}", params={"account_id": account_id})

    def comments(
        self, post_id: str, *,
        account_id: str | None = None,
        limit: int | None = None,
        page_token: str | None = None,
    ) -> dict[str, Any]:
        """Comments and replies on a post, newest first, hidden ones included."""
        return self._data("GET", f"/facebook/posts/{_seg(post_id)}/comments", params={
            "account_id": account_id, "limit": limit, "page_token": page_token,
        })

    def moderate_comments(
        self, comment_ids: Iterable[str], action: Literal["hide", "unhide", "delete"], *,
        account_id: str | None = None,
    ) -> dict[str, Any]:
        """Hide, unhide or delete up to 25 comments."""
        return self._data("POST", "/facebook/comments/moderate", json=_drop_none({
            "account_id": account_id, "comment_ids": [*comment_ids], "action": action,
        }))

    def reply_to_comment(self, comment_id: str, text: str, *, account_id: str | None = None) -> dict[str, Any]:
        """Post a public reply under a comment, as the Page."""
        return self._data("POST", f"/facebook/comments/{_seg(comment_id)}/reply", json=_drop_none({"account_id": account_id, "text": text}))


class Notifications(_Base):
    """Which notices reach you on which channel, and muted clients."""

    def matrix(self) -> dict[str, Any]:
        return self._data("GET", "/me/notification-matrix")

    def update_matrix(self, **patch: Any) -> dict[str, Any]:
        """Change some cells; the rest stay as they are."""
        return self._data("PATCH", "/me/notification-matrix", json=patch)

    def mute_client(self, group_id: str, *, until: str | None = None) -> dict[str, Any]:
        """No notices about one client (an account group) until ``until``, or until unmuted."""
        return self._data("POST", "/me/notification-matrix/mutes", json=_drop_none({"group_id": group_id, "until": until}))

    def unmute_client(self, group_id: str) -> dict[str, Any]:
        return self._data("DELETE", "/me/notification-matrix/mutes", params={"group_id": group_id})
