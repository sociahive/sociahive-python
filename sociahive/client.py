"""SociaHive client: a thin ergonomic wrapper over httpx.

Mirrors the resource grouping in @sociahive/sdk (Node): ``sh.accounts``,
``sh.posts``, ``sh.flows``, ``sh.analytics`` and the scheduler resources in
``resources.py`` (``sh.media``, ``sh.signatures``, ``sh.posting_slots``,
``sh.review_links``, ``sh.plugs``, ``sh.link_clicks``, ``sh.calendar``,
``sh.client_invites``, ``sh.rss_feeds``, ``sh.webhooks``).

Auth: pass exactly one of ``api_key`` (long-lived) or ``oauth_token`` (per-user OAuth).
"""

from __future__ import annotations

import warnings
from typing import Any, Iterable, Literal, Sequence

import httpx

from ._flow_generate import flow_from_stream
from .errors import SociaHiveError
from .resources import (
    Approvals,
    Calendar,
    ClientInvites,
    Comments,
    LinkClicks,
    Media,
    Notifications,
    Plugs,
    PostingSlots,
    ReviewLinks,
    RssFeeds,
    Signatures,
    Facebook,
    Webhooks,
    YouTube,
)

DEFAULT_BASE_URL = "https://www.sociahive.com/api/v1"
DEFAULT_TIMEOUT = 30.0
# flows.generate waits for the AI to build and save the flow, which takes longer than a plain request.
GENERATE_TIMEOUT = 120.0

# Platform ids are plain strings: the public spec lists only public platforms,
# and a new platform must not need an SDK release.
Platform = str


class _Resource:
    """Base for nested resource accessors (sh.posts, sh.flows, etc.)."""

    def __init__(self, client: "SociaHive") -> None:
        self._client = client


class _Accounts(_Resource):
    def list(self, *, platform: Platform | None = None) -> dict[str, Any]:
        """Your connected accounts: ``{"data": [...], "selected_account_id": ...}``.

        Each account has ``id``, ``platform``, ``platform_user_id`` and
        ``status``, and when known ``username``, ``name``, ``display_name``,
        ``profile_picture_url``, ``account_type``, ``text_limit`` and
        ``reconnect_to_publish``. Disconnected accounts are not listed.
        """
        return self._client._request(
            "GET", "/connected-accounts",
            params={"platform": platform} if platform else None,
        )


def _lift_content(payload: dict[str, Any]) -> dict[str, Any]:
    """The v1 ``POST /posts`` endpoint expects ``{ content: { text, media }, ... }``.
    We let SDK callers pass ``text`` and ``media`` at the top level for ergonomics
    and lift them into the ``content`` envelope here. Idempotent: if the caller
    already passed ``content``, we leave their payload alone.
    """
    if "content" in payload:
        return payload
    out = dict(payload)
    text = out.pop("text", None)
    media = out.pop("media", None)
    if text is not None or media is not None:
        content: dict[str, Any] = {}
        if text is not None:
            content["text"] = text
        if media is not None:
            content["media"] = media
        out["content"] = content
    return out


class _Posts(_Resource):
    def list(
        self, *,
        status: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> dict[str, Any]:
        return self._client._request("GET", "/posts", params={
            "status": status, "limit": limit, "offset": offset,
        })

    def get(self, post_id: str) -> dict[str, Any]:
        return self._client._request("GET", f"/posts/{post_id}")

    def create(self, **kwargs: Any) -> dict[str, Any]:
        """Create a post. Accepts ``text`` and ``media`` at top level for
        ergonomics; lifts them into the wire format's ``content`` envelope
        before sending. See https://www.sociahive.com/api/v1/docs#tag/Posts.
        """
        return self._client._request("POST", "/posts", json=_lift_content(kwargs))

    def update(self, post_id: str, **patch: Any) -> dict[str, Any]:
        return self._client._request("PUT", f"/posts/{post_id}", json=_lift_content(patch))

    def schedule(self, post_id: str, scheduled_at: str, timezone: str = "UTC") -> dict[str, Any]:
        return self._client._request(
            "POST", f"/posts/{post_id}/schedule",
            json={"scheduled_at": scheduled_at, "timezone": timezone},
        )

    def publish(self, post_id: str) -> dict[str, Any]:
        return self._client._request("POST", f"/posts/{post_id}/publish")

    def cancel(self, post_id: str) -> dict[str, Any]:
        return self._client._request("POST", f"/posts/{post_id}/cancel")

    def delete(self, post_id: str) -> None:
        self._client._request("DELETE", f"/posts/{post_id}")

    def duplicate(self, post_id: str) -> dict[str, Any]:
        """Copy a post as a new draft."""
        return self._client._request("POST", f"/posts/{post_id}/duplicate")

    def set_youtube_thumbnail(
        self, post_id: str, thumbnail_url: str, *, account_id: str | None = None
    ) -> dict[str, Any]:
        """Set a new custom thumbnail on the YouTube video or Short a post
        already published. ``thumbnail_url`` is an https image URL;
        ``account_id`` picks one channel when the post went to several.
        Returns ``{"updated": [{"account_id", "video_id"}]}``. For a post that
        is not live yet, set the ``yt_thumbnail_url`` option on the post.
        """
        body: dict[str, Any] = {"thumbnail_url": thumbnail_url}
        if account_id is not None:
            body["account_id"] = account_id
        return self._client._request("POST", f"/posts/{post_id}/youtube-thumbnail", json=body)

    def bulk(
        self,
        action: Literal["schedule", "delete", "update_status"],
        post_ids: Sequence[str],
        *,
        scheduled_for: str | None = None,
        timezone: str | None = None,
        status: Literal["draft", "scheduled"] | None = None,
    ) -> dict[str, Any]:
        """Apply one action to up to 50 existing posts.

        - ``action="schedule"`` needs ``scheduled_for`` (ISO 8601); ``timezone``
          is optional (the API defaults to UTC).
        - ``action="delete"`` deletes the posts.
        - ``action="update_status"`` needs ``status`` (``"draft"`` or ``"scheduled"``).

        It does not create posts; call :meth:`create` for each one. Returns
        ``{"total", "succeeded", "failed", "errors": [{"post_id", "error"}]}``.
        """
        ids = list(post_ids)
        if not 1 <= len(ids) <= 50:
            raise ValueError("posts.bulk takes 1 to 50 post_ids")
        if action == "schedule" and not scheduled_for:
            raise ValueError('action="schedule" needs scheduled_for')
        if action == "update_status" and not status:
            raise ValueError('action="update_status" needs status')
        body: dict[str, Any] = {"action": action, "post_ids": ids}
        if action == "schedule":
            body["scheduled_for"] = scheduled_for
            if timezone:
                body["timezone"] = timezone
        if action == "update_status":
            body["status"] = status
        return self._client._request("POST", "/posts/bulk", json=body)


class _Flows(_Resource):
    def list(self, *, platform_user_id: str) -> dict[str, Any]:
        """List the flows of one connected account. ``platform_user_id`` is
        required: take it from ``sh.accounts.list()``.
        """
        # v1 quirk: this endpoint returns `{"flows": [...]}` not `{"data": [...]}`.
        # Normalize so every SDK list call exposes the same `.data` key.
        raw = self._client._request(
            "GET", "/flows",
            params={"platform_user_id": platform_user_id},
        )
        if isinstance(raw, dict) and "flows" in raw and "data" not in raw:
            items = [_with_pending_flag(_normalize_id(f)) for f in (raw.get("flows") or [])]
            return {"data": items, "pagination": raw.get("pagination") or {
                "limit": len(items), "offset": 0, "total": len(items),
            }}
        # Paginated lists already auto-unwrapped won't reach here normally,
        # but if the response is `{data: [...], pagination: ...}` we still
        # want to normalize each item's id.
        if isinstance(raw, dict) and isinstance(raw.get("data"), list):
            raw = dict(raw)
            raw["data"] = [_with_pending_flag(_normalize_id(f)) for f in raw["data"]]
        return raw

    def get(self, flow_id: str, *, version: Literal["pending"] | None = None) -> dict[str, Any]:
        """A flow with its nodes and edges. By default the live version; with
        ``version="pending"``, the unpublished changes of a live flow (the live
        version when there are none), plus ``pending`` (``None`` when there are
        none) and ``target``.
        """
        # v1 quirk: this endpoint returns `{"flow": {...}, "nodes": [...], "edges": [...]}`
        # instead of the standard envelope. Merge into one object so callers see
        # `result["id"]`, `result["nodes"]`, etc. like every other resource.
        raw = self._client._request(
            "GET", f"/flows/{flow_id}",
            params={"version": version} if version else None,
        )
        if isinstance(raw, dict) and "flow" in raw and isinstance(raw.get("flow"), dict):
            flow = _normalize_id(raw["flow"])
            out = {
                **flow,
                "nodes": [_normalize_id(n) for n in (raw.get("nodes") or [])],
                "edges": [_normalize_id(e) for e in (raw.get("edges") or [])],
            }
            for key in ("pending", "target", "legacyFormat"):
                if key in raw:
                    out[key] = raw[key]
            return out
        return raw

    def pending(self, flow_id: str) -> dict[str, Any]:
        """What publishing a live flow's unpublished changes would change: steps
        added, removed and changed, and how many people are partway through a
        removed step. Raises ``SociaHiveError`` 404 ``no_pending_changes`` when
        there are none.
        """
        return self._client._request("GET", f"/flows/{flow_id}/pending")

    def publish_changes(self, flow_id: str, *, expected_rev: str) -> dict[str, Any]:
        """Publish a live flow's unpublished changes, with the same checks as
        turning a flow on. ``expected_rev`` is the ``rev`` from :meth:`pending`:
        newer edits raise 409 ``pending_changed``, a live version that changed
        since 409 ``live_changed``. A failed check is a 400 with the check's
        ``code`` and the step's ``nodeId`` in ``err.body``.

        Returns ``{"flow": {...}, "undo": {"token", "expiresAtMs"} | None}``.
        """
        if not expected_rev:
            raise ValueError("flows.publish_changes needs expected_rev (the `rev` from flows.pending)")
        out = self._client._request(
            "POST", f"/flows/{flow_id}/pending/publish",
            json={"expectedRev": expected_rev},
        )
        if isinstance(out, dict) and isinstance(out.get("flow"), dict):
            out = {**out, "flow": _normalize_id(out["flow"])}
        return out

    def discard_changes(self, flow_id: str, *, expected_rev: str | None = None) -> dict[str, Any]:
        """Drop a live flow's unpublished changes; the live version is unchanged.
        With ``expected_rev``, newer edits raise 409 ``pending_changed``.

        Returns ``{"discarded": True, "revisionId": str | None}``.
        """
        return self._client._request(
            "POST", f"/flows/{flow_id}/pending/discard",
            json={"expectedRev": expected_rev} if expected_rev else {},
        )

    def create(self, **kwargs: Any) -> dict[str, Any]:
        """Create a draft flow: ``name``, ``account_id``, ``platform_user_id`` and
        optionally ``description``, ``platform``, ``trigger``, ``seed_prompt``
        (the steps are built from it in the background) and ``idempotency_key``.
        """
        return self._client._request("POST", "/flows", json=kwargs)

    def update(self, flow_id: str, **patch: Any) -> dict[str, Any]:
        return self._client._request("PATCH", f"/flows/{flow_id}", json=patch)

    def delete(self, flow_id: str) -> dict[str, Any]:
        """Move the flow to trash (status ``archived``).

        Returns ``{"success": True, "message": str, "flow": {...}}``.
        """
        out = self._client._request("DELETE", f"/flows/{flow_id}")
        if isinstance(out, dict) and isinstance(out.get("flow"), dict):
            out = {**out, "flow": _normalize_id(out["flow"])}
        return out

    def activate(self, flow_id: str) -> dict[str, Any]:
        return self.update(flow_id, status="published")

    def deactivate(self, flow_id: str) -> dict[str, Any]:
        return self.update(flow_id, status="draft")

    def add_node(
        self, flow_id: str, *,
        type: str,
        position: dict[str, float],
        data: dict[str, Any] | None = None,
        name: str | None = None,
        id: str | None = None,
    ) -> dict[str, Any]:
        """Add a step. ``position`` (``{"x": ..., "y": ...}``) is required.

        Returns the step with ``id`` set to its database id (the API's ``_id``),
        the one ``update_node`` and ``add_edge`` take. The ``id`` it was created
        with (yours, or the API's ``node_<time>``) is in ``temp_id``.
        """
        body: dict[str, Any] = {"type": type, "position": position}
        if data is not None:
            body["data"] = data
        if name is not None:
            body["name"] = name
        if id is not None:
            body["id"] = id
        # v1 quirk: node and edge writes answer `{"node": ...}` / `{"edge": ...}`; return the object itself.
        return _step_with_database_id(_unwrap_key(self._client._request_raw("POST", f"/flows/{flow_id}/nodes", json=body), "node"))

    def update_node(self, flow_id: str, node_id: str, data: dict[str, Any]) -> dict[str, Any]:
        """Replace a step's whole ``data`` with ``data``, its ``name`` included.

        ``node_id`` is the step's ``id`` (its database id). Returns the stored step.
        """
        return _step_with_database_id(_unwrap_key(self._client._request_raw(
            "PUT", f"/flows/{flow_id}/nodes/{node_id}",
            json={"data": data},
        ), "node"))

    def add_edge(
        self, flow_id: str, *,
        source_id: str | None = None,
        target_id: str | None = None,
        label: str | None = None,
        condition: dict[str, Any] | None = None,
        id: str | None = None,
        source: str | None = None,
        target: str | None = None,
        source_handle: str | None = None,
        target_handle: str | None = None,
        type: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Connect two steps, named by their ``id`` (database id). Returns the edge.

        The connection leaves the source step's default output. ``source`` and
        ``target`` are deprecated names for ``source_id`` and ``target_id``.
        ``source_handle``, ``target_handle``, ``type`` and ``data`` are
        deprecated: the API does not read them, so they are not sent.
        """
        if source is not None or target is not None:
            warnings.warn(
                "flows.add_edge(source=..., target=...) is deprecated; use source_id=..., target_id=...",
                DeprecationWarning, stacklevel=2,
            )
        if any(v is not None for v in (source_handle, target_handle, type, data)):
            warnings.warn(
                "flows.add_edge: source_handle, target_handle, type and data are not read by the API and are not sent",
                DeprecationWarning, stacklevel=2,
            )
        source_id = source_id if source_id is not None else source
        target_id = target_id if target_id is not None else target
        if not source_id or not target_id:
            raise ValueError("flows.add_edge needs source_id and target_id")
        body: dict[str, Any] = {"source_id": source_id, "target_id": target_id}
        if label is not None:
            body["label"] = label
        if condition is not None:
            body["condition"] = condition
        if id is not None:
            body["id"] = id
        return _unwrap_key(self._client._request_raw("POST", f"/flows/{flow_id}/edges", json=body), "edge")

    def stats(self, flow_id: str) -> dict[str, Any]:
        return self._client._request("GET", f"/flows/{flow_id}/stats")

    def collected_data(
        self, flow_id: str, *,
        page: int | None = None,
        limit: int | None = None,
        field_type: str | None = None,
        search_term: str | None = None,
        validation_status: Literal["valid", "invalid"] | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict[str, Any]:
        """Answers the flow's data collection steps gathered, newest first:
        ``{"data", "pagination": {"page", "limit", "total", "pages"}, "filters"}``.
        ``limit`` reads up to 100 a page.
        """
        return self._client._request("GET", f"/flows/{flow_id}/collected-data", params={
            "page": page,
            "limit": limit,
            "fieldType": field_type,
            "searchTerm": search_term,
            "validationStatus": validation_status,
            "dateFrom": date_from,
            "dateTo": date_to,
        })

    def generate(
        self, *,
        prompt: str | None = None,
        account_id: str,
        platform_user_id: str,
        platform: Platform | None = None,
        locale: str | None = None,
        description: str | None = None,
        timeout: float = GENERATE_TIMEOUT,
    ) -> dict[str, Any]:
        """AI builds a flow from ``prompt`` and saves it as a draft on the account.

        Returns ``{"id", "name", "text"}`` once the flow is saved (``text`` is
        what the AI said); read the steps with :meth:`get`. Raises
        ``SociaHiveError`` when the AI reports an error, or with
        ``code == "no_flow"`` when it ends without a flow. ``description`` is
        the old name of ``prompt`` and is sent as ``prompt``. Waits up to
        ``timeout`` seconds (two minutes by default).
        """
        if prompt is None and description is not None:
            warnings.warn("flows.generate(description=...) is deprecated; use prompt=...", DeprecationWarning, stacklevel=2)
            prompt = description
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("flows.generate needs a prompt")
        body: dict[str, Any] = {
            "prompt": prompt,
            "account_id": account_id,
            "platform_user_id": platform_user_id,
        }
        if platform is not None:
            body["platform"] = platform
        if locale is not None:
            body["locale"] = locale
        text = self._client._request_text("POST", "/flows/generate", json=body, timeout=timeout)
        return flow_from_stream(text)


class _Analytics(_Resource):
    def get(
        self, *,
        post_id: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        platform: Platform | None = None,
    ) -> dict[str, Any]:
        return self._client._request("GET", "/analytics", params={
            "post_id": post_id,
            "start_date": start_date,
            "end_date": end_date,
            "platform": platform,
        })

    def export(
        self, *,
        type: Literal["posts", "flows", "accounts"],
        format: Literal["json", "csv"] = "json",
        from_: str | None = None,
        to: str | None = None,
    ) -> Any:
        return self._client._request("GET", "/analytics/export", params={
            "type": type, "format": format, "from": from_, "to": to,
        })

    def content_insights(self, *, weeks: int | None = None) -> dict[str, Any]:
        """What has worked on your published posts over the last ``weeks`` (1 to 12)."""
        return self._client._request_data("GET", "/analytics/content-insights", params={"weeks": weeks})


class SociaHive:
    """Main entry point. Construct once, reuse for many calls.

    Pass exactly one of ``api_key`` or ``oauth_token``::

        sh = SociaHive(api_key="sk_...")
        sh = SociaHive(oauth_token="sh_at_...")
    """

    def __init__(
        self, *,
        api_key: str | None = None,
        oauth_token: str | None = None,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        client: httpx.Client | None = None,
        upload_client: httpx.Client | None = None,
    ) -> None:
        if not (bool(api_key) ^ bool(oauth_token)):
            raise ValueError("Pass exactly one of `api_key` or `oauth_token`")
        if api_key:
            headers = {"X-API-Key": api_key}
        else:
            headers = {"Authorization": f"Bearer {oauth_token}"}
        headers["Content-Type"] = "application/json"

        self._http = client or httpx.Client(
            base_url=base_url.rstrip("/"),
            headers=headers,
            timeout=timeout,
        )
        # A separate client without the auth headers, for presigned storage URLs.
        self._upload_http = upload_client or httpx.Client(timeout=timeout)
        self.accounts = _Accounts(self)
        self.posts = _Posts(self)
        self.flows = _Flows(self)
        self.analytics = _Analytics(self)
        self.media = Media(self)
        self.signatures = Signatures(self)
        self.posting_slots = PostingSlots(self)
        self.review_links = ReviewLinks(self)
        self.plugs = Plugs(self)
        self.link_clicks = LinkClicks(self)
        self.calendar = Calendar(self)
        self.client_invites = ClientInvites(self)
        self.rss_feeds = RssFeeds(self)
        self.webhooks = Webhooks(self)
        self.approvals = Approvals(self)
        self.comments = Comments(self)
        self.youtube = YouTube(self)
        self.facebook = Facebook(self)
        self.notifications = Notifications(self)

    def close(self) -> None:
        self._http.close()
        self._upload_http.close()

    def __enter__(self) -> "SociaHive":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # ── internal ────────────────────────────────────────────────────

    def _request_data(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any = None,
    ) -> Any:
        """Like ``_request`` but also unwraps ``{"data": [...]}`` lists."""
        body = self._request(method, path, params=params, json=json)
        if isinstance(body, dict) and "data" in body and "pagination" not in body:
            return _normalize_id(body["data"])
        return body

    def _put_bytes(self, url: str, data: bytes, headers: dict[str, str]) -> int:
        """PUT to a presigned storage URL. The API key is never sent there."""
        try:
            resp = self._upload_http.put(url, content=data, headers=headers)
        except httpx.RequestError as exc:
            raise SociaHiveError(f"Upload failed: {exc}", status=0, code="upload_failed") from exc
        return resp.status_code

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any = None,
    ) -> Any:
        return _unwrap_envelope(self._request_raw(method, path, params=params, json=json))

    def _request_raw(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any = None,
    ) -> Any:
        """Like ``_request`` but returns the parsed body as sent, ``data`` included."""
        resp = self._send(method, path, params=params, json=json)
        try:
            return resp.json() if resp.text else None
        except ValueError:
            return resp.text

    def _request_text(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        timeout: float | None = None,
    ) -> str:
        """Like ``_request`` but returns the body as text, for answers that are
        not JSON (the event stream of ``POST /flows/generate``)."""
        return self._send(method, path, json=json, timeout=timeout).text

    def _send(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any = None,
        timeout: float | None = None,
    ) -> httpx.Response:
        """Send a request; raise ``SociaHiveError`` on a network error or a non-2xx answer."""
        # Drop None query params so they don't render as "key="
        clean_params = (
            {k: v for k, v in params.items() if v is not None}
            if params else None
        )
        extra: dict[str, Any] = {"timeout": timeout} if timeout is not None else {}
        try:
            resp = self._http.request(method, path, params=clean_params, json=json, **extra)
        except httpx.TimeoutException as exc:
            raise SociaHiveError(
                f"Request timed out: {exc}", status=0, code="timeout",
            ) from exc
        except httpx.RequestError as exc:
            raise SociaHiveError(
                f"Network error: {exc}", status=0, code="network_error",
            ) from exc

        if not resp.is_success:
            try:
                body = resp.json() if resp.text else None
            except ValueError:
                body = resp.text
            err = body if isinstance(body, dict) else {"error": body}
            retry_after: float | None = None
            try:
                parsed = float(resp.headers.get("retry-after", ""))
                retry_after = parsed if parsed > 0 else None
            except ValueError:
                retry_after = None
            raise SociaHiveError(
                err.get("error_description") or err.get("error") or f"HTTP {resp.status_code}",
                status=resp.status_code,
                body=body,
                code=err.get("code") or err.get("error"),
                retry_after=retry_after,
            )
        return resp


def _unwrap_envelope(body: Any) -> Any:
    """Strip the v1 single-resource ``{"data": {...}}`` envelope so callers see
    the object directly. Paginated lists ``{"data": [...], "pagination": {...}}``
    are left alone; callers expect both fields. Mirrors Node SDK behaviour.
    """
    if (
        isinstance(body, dict)
        and "data" in body
        and "pagination" not in body
        and isinstance(body["data"], dict)
    ):
        return _normalize_id(body["data"])
    if isinstance(body, dict):
        return _normalize_id(body)
    return body


def _unwrap_key(body: Any, key: str) -> Any:
    """``{"node": {...}}`` → the node, for answers that name the one object they
    carry. A body without ``key`` stays whole. Unlike ``_unwrap_envelope``, the
    object's own ``data`` is kept.
    """
    if isinstance(body, dict) and isinstance(body.get(key), dict):
        return _normalize_id(body[key])
    return _normalize_id(body)


def _step_with_database_id(step: Any) -> Any:
    """The node routes answer a step whose ``id`` is the one it was created with
    (or ``node_<time>``), which no route accepts; ``_id`` is its database id.
    Return ``_id`` as ``id``, as ``flows.get()`` does, and a different
    created-with id as ``temp_id``, the name the API stores it under.
    """
    if not isinstance(step, dict) or not isinstance(step.get("_id"), str):
        return step
    out = dict(step)
    created_with = out.pop("id", None)
    out["id"] = step["_id"]
    if isinstance(created_with, str) and created_with != step["_id"] and "temp_id" not in out:
        out["temp_id"] = created_with
    return out


def _with_pending_flag(flow: Any) -> Any:
    """Add ``hasPendingChanges`` to a listed flow: the server marks a live flow
    that has unpublished changes with ``pending_meta``.
    """
    if not isinstance(flow, dict):
        return flow
    return {**flow, "hasPendingChanges": flow.get("pending_meta") is not None}


def _normalize_id(value: Any) -> Any:
    """Surface Mongo's ``_id`` under ``id`` when callers expect ``id``.
    Some v1 list endpoints (notably ``/flows``) return raw ``_id`` only.
    """
    if isinstance(value, list):
        return [_normalize_id(v) for v in value]
    if isinstance(value, dict):
        if value.get("id") is None and isinstance(value.get("_id"), str):
            out = dict(value)
            out["id"] = value["_id"]
            return out
    return value
