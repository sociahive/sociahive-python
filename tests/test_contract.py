"""Contract test: each resource method sends the request the v1 spec describes,
against a mocked server, and returns the unwrapped ``data``.

Run: python -m unittest discover -s tests (from sdks/python, with httpx installed)
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import unittest
import warnings
from pathlib import Path
from typing import Any, Callable

import httpx

from sociahive import SociaHive, SociaHiveError, verify_webhook_signature

ID = "507f1f77bcf86cd799439011"
ID2 = "507f1f77bcf86cd799439012"


def make(respond: Callable[[httpx.Request], httpx.Response] | None = None):
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if respond:
            return respond(request)
        return httpx.Response(200, json={"success": True, "data": {"ok": True}})

    transport = httpx.MockTransport(handler)
    client = httpx.Client(base_url="https://api.test/api/v1", headers={"X-API-Key": "sk_test"}, transport=transport)
    upload = httpx.Client(transport=transport)
    sh = SociaHive(api_key="sk_test", client=client, upload_client=upload)
    return sh, calls


# (spec operation key, call, expected path, expected query, expected body)
CASES: list[tuple[str, Callable[[SociaHive], Any], str, dict[str, str], Any]] = [
    ("GET /connected-accounts", lambda sh: sh.accounts.list(platform="new-platform"), "/connected-accounts", {"platform": "new-platform"}, None),
    ("GET /posts", lambda sh: sh.posts.list(status="draft"), "/posts", {"status": "draft"}, None),
    ("POST /posts", lambda sh: sh.posts.create(text="hi", platforms=[]), "/posts", {}, {"platforms": [], "content": {"text": "hi"}}),
    ("GET /posts/{id}", lambda sh: sh.posts.get(ID), f"/posts/{ID}", {}, None),
    ("PUT /posts/{id}", lambda sh: sh.posts.update(ID, text="x"), f"/posts/{ID}", {}, {"content": {"text": "x"}}),
    ("DELETE /posts/{id}", lambda sh: sh.posts.delete(ID), f"/posts/{ID}", {}, None),
    ("POST /posts/{id}/schedule", lambda sh: sh.posts.schedule(ID, "2026-11-01T09:00:00Z"), f"/posts/{ID}/schedule", {}, {"scheduled_at": "2026-11-01T09:00:00Z", "timezone": "UTC"}),
    ("POST /posts/{id}/publish", lambda sh: sh.posts.publish(ID), f"/posts/{ID}/publish", {}, None),
    ("POST /posts/{id}/cancel", lambda sh: sh.posts.cancel(ID), f"/posts/{ID}/cancel", {}, None),
    ("POST /posts/{id}/youtube-thumbnail", lambda sh: sh.posts.set_youtube_thumbnail(ID, "https://cdn.example.com/cover.jpg"), f"/posts/{ID}/youtube-thumbnail", {}, {"thumbnail_url": "https://cdn.example.com/cover.jpg"}),
    ("POST /posts/bulk", lambda sh: sh.posts.bulk("schedule", [ID, ID2], scheduled_for="2026-11-01T09:00:00Z"), "/posts/bulk", {}, {"action": "schedule", "post_ids": [ID, ID2], "scheduled_for": "2026-11-01T09:00:00Z"}),
    ("POST /posts/{id}/duplicate", lambda sh: sh.calendar.duplicate(ID), f"/posts/{ID}/duplicate", {}, None),
    ("GET /calendar", lambda sh: sh.calendar.month(year=2026, month=11), "/calendar", {"year": "2026", "month": "11"}, None),
    ("GET /calendar-actions/posts/{id}/stats", lambda sh: sh.calendar.stats(ID), f"/calendar-actions/posts/{ID}/stats", {}, None),
    ("GET /analytics", lambda sh: sh.analytics.get(platform="instagram"), "/analytics", {"platform": "instagram"}, None),
    ("GET /analytics/export", lambda sh: sh.analytics.export(type="posts"), "/analytics/export", {"type": "posts", "format": "json"}, None),
    ("GET /analytics/content-insights", lambda sh: sh.analytics.content_insights(weeks=4), "/analytics/content-insights", {"weeks": "4"}, None),
    ("GET /media-library", lambda sh: sh.media.list(kind="video", limit=5), "/media-library", {"kind": "video", "limit": "5"}, None),
    ("POST /uploads/from-url", lambda sh: sh.media.upload_from_url("https://x.test/a.png"), "/uploads/from-url", {}, {"url": "https://x.test/a.png"}),
    ("POST /uploads/presign", lambda sh: sh.media.presign(filename="a.png", mime_type="image/png", size_bytes=3), "/uploads/presign", {}, {"filename": "a.png", "mime_type": "image/png", "size_bytes": 3}),
    ("POST /uploads/verify", lambda sh: sh.media.verify(key="k", purpose="scheduler"), "/uploads/verify", {}, {"key": "k", "purpose": "scheduler"}),
    ("POST /media/generate-image", lambda sh: sh.media.generate_image(aspect="square", prompt="a cat"), "/media/generate-image", {}, {"aspect": "square", "prompt": "a cat"}),
    ("GET /media/generate-image", lambda sh: sh.media.image_allowance(), "/media/generate-image", {}, None),
    ("GET /signatures", lambda sh: sh.signatures.list(), "/signatures", {}, None),
    ("POST /signatures", lambda sh: sh.signatures.create(name="S", text="-- us"), "/signatures", {}, {"name": "S", "text": "-- us"}),
    ("PATCH /signatures/{id}", lambda sh: sh.signatures.update(ID, is_default=True), f"/signatures/{ID}", {}, {"is_default": True}),
    ("DELETE /signatures/{id}", lambda sh: sh.signatures.delete(ID), f"/signatures/{ID}", {}, None),
    ("GET /posting-slots", lambda sh: sh.posting_slots.list(account_ids=[ID, ID2]), "/posting-slots", {"account_ids": f"{ID},{ID2}"}, None),
    ("POST /posting-slots", lambda sh: sh.posting_slots.create(account_ids=[ID], weekday=1, timezone="UTC", time="09:00"), "/posting-slots", {}, {"account_ids": [ID], "weekday": 1, "timezone": "UTC", "time": "09:00"}),
    ("PATCH /posting-slots/{id}", lambda sh: sh.posting_slots.update(ID, weekday=2), f"/posting-slots/{ID}", {}, {"weekday": 2}),
    ("DELETE /posting-slots/{id}", lambda sh: sh.posting_slots.delete(ID), f"/posting-slots/{ID}", {}, None),
    ("GET /posting-slots/occurrences", lambda sh: sh.posting_slots.occurrences(from_="2026-11-01", to="2026-11-07"), "/posting-slots/occurrences", {"from": "2026-11-01", "to": "2026-11-07"}, None),
    ("GET /find-slot", lambda sh: sh.posting_slots.find_slot(account_ids=[ID]), "/find-slot", {"account_ids": ID}, None),
    ("GET /posts/{id}/link-clicks", lambda sh: sh.link_clicks.get(ID), f"/posts/{ID}/link-clicks", {}, None),
    ("GET /posts/{id}/review-links", lambda sh: sh.review_links.list(ID), f"/posts/{ID}/review-links", {}, None),
    ("POST /posts/{id}/review-links", lambda sh: sh.review_links.create(ID, reviewer_name="Ana"), f"/posts/{ID}/review-links", {}, {"reviewer_name": "Ana"}),
    ("DELETE /posts/{id}/review-links", lambda sh: sh.review_links.revoke(ID, ID2), f"/posts/{ID}/review-links", {"link_id": ID2}, None),
    ("GET /posts/{id}/plugs", lambda sh: sh.plugs.list(ID), f"/posts/{ID}/plugs", {}, None),
    ("POST /posts/{id}/plugs", lambda sh: sh.plugs.arm(ID, account_id=ID2, trigger={"metric": "likes", "threshold": 10}, action={"kind": "repost"}), f"/posts/{ID}/plugs", {}, {"account_id": ID2, "trigger": {"metric": "likes", "threshold": 10}, "action": {"kind": "repost"}}),
    ("DELETE /posts/{id}/plugs", lambda sh: sh.plugs.delete(ID, ID2), f"/posts/{ID}/plugs", {"plug_id": ID2}, None),
    ("GET /client-invites", lambda sh: sh.client_invites.list(group_id=ID), "/client-invites", {"group_id": ID}, None),
    ("POST /client-invites", lambda sh: sh.client_invites.create(group_id=ID), "/client-invites", {}, {"group_id": ID}),
    ("DELETE /client-invites", lambda sh: sh.client_invites.revoke(ID2), "/client-invites", {"invite_id": ID2}, None),
    ("GET /rss-feeds", lambda sh: sh.rss_feeds.list(), "/rss-feeds", {}, None),
    ("POST /rss-feeds", lambda sh: sh.rss_feeds.create(url="https://b.test/feed"), "/rss-feeds", {}, {"url": "https://b.test/feed"}),
    ("PATCH /rss-feeds/{id}", lambda sh: sh.rss_feeds.update(ID, daily_cap=2), f"/rss-feeds/{ID}", {}, {"daily_cap": 2}),
    ("POST /rss-feeds/{id}/pause", lambda sh: sh.rss_feeds.pause(ID, False), f"/rss-feeds/{ID}/pause", {}, {"paused": False}),
    ("GET /flows/{id}/pending", lambda sh: sh.flows.pending(ID), f"/flows/{ID}/pending", {}, None),
    ("POST /flows/{id}/pending/publish", lambda sh: sh.flows.publish_changes(ID, expected_rev="f1:3"), f"/flows/{ID}/pending/publish", {}, {"expectedRev": "f1:3"}),
    ("POST /flows/{id}/pending/discard", lambda sh: sh.flows.discard_changes(ID, expected_rev="f1:3"), f"/flows/{ID}/pending/discard", {}, {"expectedRev": "f1:3"}),
    ("GET /webhooks", lambda sh: sh.webhooks.list(), "/webhooks", {}, None),
    ("POST /webhooks", lambda sh: sh.webhooks.create(target_url="https://n8n.test/h", events=["post.published"]), "/webhooks", {}, {"target_url": "https://n8n.test/h", "events": ["post.published"]}),
    ("PATCH /webhooks/{id}", lambda sh: sh.webhooks.update(ID, active=False), f"/webhooks/{ID}", {}, {"active": False}),
    ("DELETE /webhooks/{id}", lambda sh: sh.webhooks.delete(ID), f"/webhooks/{ID}", {}, None),
    ("GET /approvals", lambda sh: sh.approvals.list(scope="assigned", limit=20), "/approvals", {"scope": "assigned", "limit": "20"}, None),
    ("GET /approvals/{postId}", lambda sh: sh.approvals.get(ID), f"/approvals/{ID}", {}, None),
    ("POST /approvals/{postId}/decision", lambda sh: sh.approvals.approve(ID, content_hash="h1"), f"/approvals/{ID}/decision", {}, {"decision": "approved", "content_hash": "h1"}),
    ("POST /approvals/{postId}/request-changes", lambda sh: sh.approvals.request_changes(ID, comment="Shorter caption"), f"/approvals/{ID}/request-changes", {}, {"comment": "Shorter caption"}),
    ("POST /approvals/undo", lambda sh: sh.approvals.undo(ID2), "/approvals/undo", {}, {"batch_id": ID2}),
    ("GET /comments/{postId}", lambda sh: sh.comments.list(ID), f"/comments/{ID}", {}, None),
    ("POST /comments/{postId}", lambda sh: sh.comments.add(ID, body="Looks good", visibility="client"), f"/comments/{ID}", {}, {"body": "Looks good", "visibility": "client"}),
    ("POST /comments/{postId}/{commentId}/resolve", lambda sh: sh.comments.resolve(ID, ID2), f"/comments/{ID}/{ID2}/resolve", {}, None),
    ("GET /comments/inbox", lambda sh: sh.comments.inbox(limit=10), "/comments/inbox", {"limit": "10"}, None),
    ("POST /comments/inbox/seen", lambda sh: sh.comments.mark_seen(ID), "/comments/inbox/seen", {}, {"post_id": ID}),
    ("GET /youtube/videos", lambda sh: sh.youtube.videos(limit=5), "/youtube/videos", {"limit": "5"}, None),
    ("PATCH /youtube/videos/{id}", lambda sh: sh.youtube.update_video("dQw4w9WgXcQ", title="New title", tags=["a"]), "/youtube/videos/dQw4w9WgXcQ", {}, {"title": "New title", "tags": ["a"]}),
    ("GET /youtube/playlists", lambda sh: sh.youtube.playlists(account_id=ID), "/youtube/playlists", {"account_id": ID}, None),
    ("POST /youtube/playlists/items", lambda sh: sh.youtube.add_to_playlist("dQw4w9WgXcQ", playlist_title="Tutorials"), "/youtube/playlists/items", {}, {"video_id": "dQw4w9WgXcQ", "playlist_title": "Tutorials"}),
    ("GET /youtube/comments", lambda sh: sh.youtube.comments(status="held"), "/youtube/comments", {"status": "held"}, None),
    ("POST /youtube/comments/moderate", lambda sh: sh.youtube.moderate_comments(["c1"], "reject"), "/youtube/comments/moderate", {}, {"comment_ids": ["c1"], "action": "reject"}),
    ("POST /youtube/videos/{id}/captions", lambda sh: sh.youtube.set_captions("dQw4w9WgXcQ", "https://a.co/t.srt", "en", replace=True), "/youtube/videos/dQw4w9WgXcQ/captions", {}, {"captions_url": "https://a.co/t.srt", "language": "en", "replace": True}),
    ("GET /facebook/posts", lambda sh: sh.facebook.posts(limit=5), "/facebook/posts", {"limit": "5"}, None),
    ("PATCH /facebook/posts/{id}", lambda sh: sh.facebook.update_post("1_2", text="New"), "/facebook/posts/1_2", {}, {"text": "New"}),
    ("DELETE /facebook/posts/{id}", lambda sh: sh.facebook.delete_post("1_2", account_id=ID), "/facebook/posts/1_2", {"account_id": ID}, None),
    ("GET /facebook/posts/{id}/comments", lambda sh: sh.facebook.comments("1_2", limit=5), "/facebook/posts/1_2/comments", {"limit": "5"}, None),
    ("POST /facebook/comments/moderate", lambda sh: sh.facebook.moderate_comments(["2_3"], "hide"), "/facebook/comments/moderate", {}, {"comment_ids": ["2_3"], "action": "hide"}),
    ("POST /facebook/comments/{id}/reply", lambda sh: sh.facebook.reply_to_comment("2_3", "Thanks"), "/facebook/comments/2_3/reply", {}, {"text": "Thanks"}),
    ("GET /me/notification-matrix", lambda sh: sh.notifications.matrix(), "/me/notification-matrix", {}, None),
    ("PATCH /me/notification-matrix", lambda sh: sh.notifications.update_matrix(badge_scope="assigned"), "/me/notification-matrix", {}, {"badge_scope": "assigned"}),
    ("POST /me/notification-matrix/mutes", lambda sh: sh.notifications.mute_client(ID), "/me/notification-matrix/mutes", {}, {"group_id": ID}),
    ("DELETE /me/notification-matrix/mutes", lambda sh: sh.notifications.unmute_client(ID), "/me/notification-matrix/mutes", {"group_id": ID}, None),
]


def _default(request: httpx.Request) -> httpx.Response:
    if request.method == "GET" and request.url.path.endswith("/media/generate-image"):
        return httpx.Response(200, json={"allowance": {"used": 1, "limit": 50}})
    return httpx.Response(200, json={"success": True, "data": {"ok": True}})


class ContractTest(unittest.TestCase):
    def test_each_method_sends_the_spec_request(self) -> None:
        for key, invoke, path, query, body in CASES:
            with self.subTest(key):
                sh, calls = make(_default)
                invoke(sh)
                self.assertEqual(len(calls), 1)
                req = calls[0]
                self.assertEqual(req.method, key.split(" ")[0])
                self.assertEqual(req.url.path.replace("/api/v1", "", 1), path)
                self.assertEqual(dict(req.url.params), query)
                if body is not None:
                    self.assertEqual(json.loads(req.content), body)
                self.assertEqual(req.headers.get("x-api-key"), "sk_test")

    def test_unwraps_lists_and_keeps_pages(self) -> None:
        sh, _ = make(lambda r: httpx.Response(200, json={"success": True, "data": [{"_id": ID}]}))
        self.assertEqual(sh.posting_slots.list(), [{"_id": ID, "id": ID}])
        page = {"items": [], "next_cursor": None}
        sh, _ = make(lambda r: httpx.Response(200, json=page))
        self.assertEqual(sh.media.list(), page)

    def test_error_code_prefers_code(self) -> None:
        sh, _ = make(lambda r: httpx.Response(404, json={"error": "No posting slots", "code": "no_slots"}))
        with self.assertRaises(SociaHiveError) as ctx:
            sh.posting_slots.find_slot(account_ids=[ID])
        self.assertEqual(ctx.exception.status, 404)
        self.assertEqual(ctx.exception.code, "no_slots")

    def test_retry_after_from_header(self) -> None:
        sh, _ = make(lambda r: httpx.Response(429, json={"error": "rate_limited"}, headers={"Retry-After": "12"}))
        with self.assertRaises(SociaHiveError) as ctx:
            sh.signatures.list()
        self.assertTrue(ctx.exception.is_rate_limited)
        self.assertEqual(ctx.exception.retry_after, 12.0)
        sh, _ = make(lambda r: httpx.Response(429, json={"error": "rate_limited"}))
        with self.assertRaises(SociaHiveError) as ctx:
            sh.signatures.list()
        self.assertIsNone(ctx.exception.retry_after)

    def test_flows_list_sends_only_the_account(self) -> None:
        sh, calls = make(lambda r: httpx.Response(200, json={"flows": [{"_id": ID, "name": "Price DM"}]}))
        out = sh.flows.list(platform_user_id="17841400000000000")
        self.assertEqual(dict(calls[0].url.params), {"platform_user_id": "17841400000000000"})
        self.assertEqual(out["data"][0]["id"], ID)

    def test_flows_list_marks_unpublished_changes(self) -> None:
        sh, _ = make(lambda r: httpx.Response(200, json={"flows": [
            {"_id": ID, "status": "published", "pending_meta": {"rev": 3}},
            {"_id": ID2, "status": "published"},
        ]}))
        out = sh.flows.list(platform_user_id="17841400000000000")
        self.assertEqual([f["hasPendingChanges"] for f in out["data"]], [True, False])

    def test_flows_get_pending_version(self) -> None:
        pending = {"rev": "f1:3", "base_v": 2, "updatedAt": "2026-11-05T10:00:00.000Z",
                   "by": {"kind": "api", "surface": "api", "userId": "u1"}, "liveChanged": False}
        sh, calls = make(lambda r: httpx.Response(200, json={
            "flow": {"_id": ID, "status": "published"}, "nodes": [{"_id": "n1", "type": "message"}],
            "edges": [], "pending": pending, "target": "pending",
        }))
        out = sh.flows.get(ID, version="pending")
        self.assertEqual(calls[0].method, "GET")
        self.assertEqual(calls[0].url.path, f"/api/v1/flows/{ID}")
        self.assertEqual(dict(calls[0].url.params), {"version": "pending"})
        self.assertEqual(out["id"], ID)
        self.assertEqual(out["nodes"][0]["id"], "n1")
        self.assertEqual(out["pending"], pending)
        self.assertEqual(out["target"], "pending")

    def test_flows_get_live_version_unchanged(self) -> None:
        sh, calls = make(lambda r: httpx.Response(200, json={"flow": {"_id": ID}, "nodes": [], "edges": []}))
        out = sh.flows.get(ID)
        self.assertEqual(dict(calls[0].url.params), {})
        self.assertNotIn("pending", out)
        sh, _ = make(lambda r: httpx.Response(200, json={"flow": {"_id": ID}, "nodes": [], "edges": [], "pending": None}))
        self.assertIsNone(sh.flows.get(ID, version="pending")["pending"])

    def test_flows_pending_returns_the_preview(self) -> None:
        preview = {
            "rev": "f1:3", "token": "f1:3", "baseV": 2, "liveChanged": False,
            "added": [{"id": "n2", "name": "Send link", "type": "message"}], "removed": [], "changed": [],
            "edgesChanged": True, "triggerChanged": False, "midFlowInRemovedSteps": 0,
            "createdBy": {"kind": "api", "surface": "api", "userId": "u1"},
            "createdAt": "2026-11-05T09:00:00.000Z", "updatedAt": "2026-11-05T10:00:00.000Z",
        }
        sh, _ = make(lambda r: httpx.Response(200, json=preview))
        self.assertEqual(sh.flows.pending(ID), preview)

    def test_flows_publish_changes(self) -> None:
        sh, calls = make(lambda r: httpx.Response(200, json={
            "flow": {"_id": ID, "status": "published"}, "undo": {"token": "u1", "expiresAtMs": 1793000000000},
        }))
        out = sh.flows.publish_changes(ID, expected_rev="f1:3")
        self.assertEqual(calls[0].method, "POST")
        self.assertEqual(out["flow"]["id"], ID)
        self.assertEqual(out["undo"], {"token": "u1", "expiresAtMs": 1793000000000})
        sh, calls = make()
        with self.assertRaises(ValueError):
            sh.flows.publish_changes(ID, expected_rev="")
        self.assertEqual(calls, [])
        sh, _ = make(lambda r: httpx.Response(409, json={"error": "The unpublished changes changed", "code": "pending_changed"}))
        with self.assertRaises(SociaHiveError) as ctx:
            sh.flows.publish_changes(ID, expected_rev="f1:2")
        self.assertEqual((ctx.exception.status, ctx.exception.code), (409, "pending_changed"))

    def test_flows_discard_changes_without_rev(self) -> None:
        sh, calls = make(lambda r: httpx.Response(200, json={"discarded": True, "revisionId": ID2}))
        out = sh.flows.discard_changes(ID)
        self.assertEqual(calls[0].method, "POST")
        self.assertEqual(calls[0].url.path, f"/api/v1/flows/{ID}/pending/discard")
        self.assertEqual(json.loads(calls[0].content), {})
        self.assertEqual(out, {"discarded": True, "revisionId": ID2})

    def test_flows_collected_data_sends_the_filters(self) -> None:
        page = {"success": True, "data": [{"_id": ID2, "fieldType": "email"}], "pagination": {"page": 2, "limit": 20, "total": 21, "pages": 2}, "filters": {}}
        sh, calls = make(lambda r: httpx.Response(200, json=page))
        out = sh.flows.collected_data(ID, page=2, limit=20, field_type="email", search_term="ana", validation_status="valid", date_from="2027-01-01")
        self.assertEqual(calls[0].url.path, f"/api/v1/flows/{ID}/collected-data")
        self.assertEqual(dict(calls[0].url.params), {
            "page": "2", "limit": "20", "fieldType": "email", "searchTerm": "ana",
            "validationStatus": "valid", "dateFrom": "2027-01-01",
        })
        self.assertEqual(out["pagination"]["pages"], 2)

    # The node and edge routes answer {"node": ...} / {"edge": ...} and find steps
    # by their database id (``_id``). POST /flows/{id}/edges reads ``source_id``
    # and ``target_id``; POST /flows/{id}/nodes requires ``position``.
    def test_flows_add_node_returns_the_step_with_its_database_id_as_id(self) -> None:
        node = {"_id": ID2, "id": "node_1", "type": "message", "position": {"x": 0, "y": 0}, "data": {"name": "Message Node", "text": "Hi"}}
        sh, calls = make(lambda r: httpx.Response(200, json={"node": node}))
        out = sh.flows.add_node(ID, type="message", data={"text": "Hi"}, position={"x": 0, "y": 0})
        self.assertEqual(calls[0].method, "POST")
        self.assertEqual(calls[0].url.path, f"/api/v1/flows/{ID}/nodes")
        self.assertEqual(json.loads(calls[0].content), {"type": "message", "data": {"text": "Hi"}, "position": {"x": 0, "y": 0}})
        self.assertEqual(out, {**node, "id": ID2, "temp_id": "node_1"})

    def test_flows_add_node_sends_name_and_id_and_data_is_optional(self) -> None:
        node = {"_id": ID2, "id": "welcome", "type": "message", "position": {"x": 1, "y": 2}, "data": {"name": "Welcome"}}
        sh, calls = make(lambda r: httpx.Response(200, json={"node": node}))
        out = sh.flows.add_node(ID, type="message", position={"x": 1, "y": 2}, name="Welcome", id="welcome")
        self.assertEqual(json.loads(calls[0].content), {"type": "message", "position": {"x": 1, "y": 2}, "name": "Welcome", "id": "welcome"})
        self.assertEqual(out["id"], ID2)
        self.assertEqual(out["temp_id"], "welcome")

    def test_flows_add_node_accepts_a_bare_step(self) -> None:
        node = {"_id": ID2, "id": "node_1", "type": "message", "data": {"text": "Hi"}}
        sh, _ = make(lambda r: httpx.Response(200, json=node))
        self.assertEqual(sh.flows.add_node(ID, type="message", position={"x": 0, "y": 0}), {**node, "id": ID2, "temp_id": "node_1"})

    def test_flows_update_node_returns_the_stored_step_with_id_set_to_its_database_id(self) -> None:
        node = {"_id": ID2, "temp_id": "node_1", "type": "message", "data": {"text": "Bye"}}
        sh, calls = make(lambda r: httpx.Response(200, json={"node": node, "updatedAt": "2026-12-11T10:00:00.000Z"}))
        out = sh.flows.update_node(ID, ID2, {"text": "Bye"})
        self.assertEqual(calls[0].method, "PUT")
        self.assertEqual(calls[0].url.path, f"/api/v1/flows/{ID}/nodes/{ID2}")
        self.assertEqual(json.loads(calls[0].content), {"data": {"text": "Bye"}})
        self.assertEqual(out, {**node, "id": ID2})

    def test_flows_update_node_returns_the_database_id_when_the_step_has_another_id(self) -> None:
        sh, _ = make(lambda r: httpx.Response(200, json={"node": {"_id": ID2, "id": "node_1", "type": "message", "data": {}}}))
        out = sh.flows.update_node(ID, ID2, {})
        self.assertEqual(out["id"], ID2)
        self.assertEqual(out["temp_id"], "node_1")

    def test_flows_add_edge_sends_source_id_and_target_id_and_returns_the_edge(self) -> None:
        edge = {"_id": "edge_1", "id": "edge_1", "source": ID, "target": ID2, "type": "custom", "data": {"label": "Yes", "condition": {"type": "default"}}}
        sh, calls = make(lambda r: httpx.Response(200, json={"edge": edge}))
        out = sh.flows.add_edge(ID, source_id=ID, target_id=ID2, label="Yes")
        self.assertEqual(calls[0].method, "POST")
        self.assertEqual(calls[0].url.path, f"/api/v1/flows/{ID}/edges")
        self.assertEqual(json.loads(calls[0].content), {"source_id": ID, "target_id": ID2, "label": "Yes"})
        self.assertEqual(out, edge)

    def test_flows_add_edge_sends_condition_and_id(self) -> None:
        sh, calls = make(lambda r: httpx.Response(200, json={"edge": {"_id": "e1", "id": "e1"}}))
        sh.flows.add_edge(ID, source_id=ID, target_id=ID2, condition={"type": "default"}, id="e1")
        self.assertEqual(json.loads(calls[0].content), {"source_id": ID, "target_id": ID2, "condition": {"type": "default"}, "id": "e1"})

    def test_flows_add_edge_maps_the_deprecated_names_and_drops_unread_fields(self) -> None:
        edge = {"_id": ID2, "source": "a", "target": "b", "type": "custom", "data": {"label": ""}}
        sh, calls = make(lambda r: httpx.Response(200, json={"edge": edge}))
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            out = sh.flows.add_edge(ID, source="a", target="b", source_handle="btn_1", target_handle="in", type="custom", data={"x": 1})
        self.assertEqual(json.loads(calls[0].content), {"source_id": "a", "target_id": "b"})
        self.assertEqual(out, {**edge, "id": ID2})
        self.assertEqual([w.category for w in caught], [DeprecationWarning, DeprecationWarning])

    def test_flows_add_edge_needs_both_steps(self) -> None:
        sh, calls = make()
        with self.assertRaises(ValueError):
            sh.flows.add_edge(ID, source_id=ID)
        self.assertEqual(calls, [])

    def test_flows_graph_writes_keep_an_answer_without_the_key(self) -> None:
        node = {"id": "node_1", "type": "message", "data": {"text": "Hi"}}
        sh, _ = make(lambda r: httpx.Response(200, json=node))
        self.assertEqual(sh.flows.add_node(ID, type="message", position={"x": 0, "y": 0}, data={"text": "Hi"}), node)
        sh, _ = make(lambda r: httpx.Response(200, json={"ok": True}))
        self.assertEqual(sh.flows.add_edge(ID, source_id="a", target_id="b"), {"ok": True})

    def test_flows_delete_returns_the_answer(self) -> None:
        sh, calls = make(lambda r: httpx.Response(200, json={
            "success": True, "message": "Flow moved to trash", "flow": {"_id": ID, "status": "archived"},
        }))
        out = sh.flows.delete(ID)
        self.assertEqual(calls[0].method, "DELETE")
        self.assertEqual(calls[0].url.path, f"/api/v1/flows/{ID}")
        self.assertEqual(out, {
            "success": True, "message": "Flow moved to trash",
            "flow": {"_id": ID, "id": ID, "status": "archived"},
        })

    def test_bulk_checks_its_input_before_sending(self) -> None:
        sh, calls = make()
        with self.assertRaises(ValueError):
            sh.posts.bulk("delete", [])
        with self.assertRaises(ValueError):
            sh.posts.bulk("delete", [ID] * 51)
        with self.assertRaises(ValueError):
            sh.posts.bulk("schedule", [ID])
        with self.assertRaises(ValueError):
            sh.posts.bulk("update_status", [ID])
        self.assertEqual(calls, [])
        sh.posts.bulk("update_status", [ID], status="draft")
        self.assertEqual(json.loads(calls[0].content), {"action": "update_status", "post_ids": [ID], "status": "draft"})

    def test_upload_presigns_puts_without_key_and_verifies(self) -> None:
        def respond(r: httpx.Request) -> httpx.Response:
            if r.url.path.endswith("/uploads/presign"):
                return httpx.Response(200, json={"key": "k1", "upload_url": "https://r2.test/put", "public_url": "https://cdn.test/k1", "expires_at": "x"})
            if r.url.host == "r2.test":
                return httpx.Response(200)
            return httpx.Response(200, json={"verified": True, "size_bytes": 3, "asset_id": ID})

        sh, calls = make(respond)
        out = sh.media.upload(b"abc", filename="a.png", mime_type="image/png")
        self.assertEqual([f"{c.method} {c.url.host}{c.url.path}" for c in calls], [
            "POST api.test/api/v1/uploads/presign", "PUT r2.test/put", "POST api.test/api/v1/uploads/verify",
        ])
        self.assertIsNone(calls[1].headers.get("x-api-key"))
        self.assertEqual(calls[1].content, b"abc")
        self.assertEqual(out["public_url"], "https://cdn.test/k1")

    def test_upload_failure_raises(self) -> None:
        def respond(r: httpx.Request) -> httpx.Response:
            if r.url.path.endswith("/uploads/presign"):
                return httpx.Response(200, json={"key": "k", "upload_url": "https://r2.test/put", "public_url": "p", "expires_at": "x"})
            return httpx.Response(403)

        sh, _ = make(respond)
        with self.assertRaises(SociaHiveError) as ctx:
            sh.media.upload(b"a", filename="a.png", mime_type="image/png")
        self.assertEqual(ctx.exception.code, "upload_failed")

    def test_every_program_operation_is_covered(self) -> None:
        generated = Path(__file__).resolve().parents[2] / "node" / "src" / "generated.ts"
        if not generated.exists():
            self.skipTest("run inside the monorepo")
        keys = re.findall(r'^  "((?:GET|POST|PUT|PATCH|DELETE) /[^"]*)": \{', generated.read_text(), re.M)
        program = re.compile(r"^(GET|POST|PUT|PATCH|DELETE) /(media-library|media/|uploads/|signatures|posting-slots|find-slot|client-invites|rss-feeds|calendar|webhooks|approvals|comments|me/notification-matrix|connected-accounts$|analytics|posts(/bulk|/\{id\}(/(schedule|publish|cancel|duplicate|link-clicks|review-links|plugs))?)?$|flows/\{id\}/pending)")
        covered = {c[0] for c in CASES}
        self.assertEqual([k for k in keys if program.match(k) and k not in covered], [])


def sse(*events: dict[str, Any]) -> str:
    """One server-sent event per dict, the way POST /flows/generate writes them."""
    return "".join(f"data: {json.dumps(e)}\n\n" for e in events)


def stream(text: str, status: int = 200) -> Callable[[httpx.Request], httpx.Response]:
    return lambda r: httpx.Response(status, text=text, headers={"Content-Type": "text/event-stream"})


class FlowGenerateTest(unittest.TestCase):
    ARGS = {"account_id": ID, "platform_user_id": "17841400000000000"}

    def test_sends_prompt_and_returns_the_saved_flow(self) -> None:
        sh, calls = make(stream(sse(
            {"type": "progress", "message": "Reading your request"},
            {"type": "text", "content": "Here is a flow "},
            {"type": "text", "content": "for price questions."},
            {"type": "flow", "id": ID2, "name": "Price replies"},
            {"type": "done"},
        )))
        out = sh.flows.generate(prompt="Reply to price comments", locale="en", **self.ARGS)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].method, "POST")
        self.assertEqual(calls[0].url.path, "/api/v1/flows/generate")
        self.assertEqual(json.loads(calls[0].content), {"prompt": "Reply to price comments", "locale": "en", **self.ARGS})
        self.assertEqual(out, {"id": ID2, "name": "Price replies", "text": "Here is a flow for price questions."})

    def test_description_is_sent_as_prompt(self) -> None:
        sh, calls = make(stream(sse({"type": "flow", "id": ID2, "name": "Price replies"}, {"type": "done"})))
        with self.assertWarns(DeprecationWarning):
            out = sh.flows.generate(description="Reply to price comments", **self.ARGS)
        self.assertEqual(json.loads(calls[0].content), {"prompt": "Reply to price comments", **self.ARGS})
        self.assertEqual(out["id"], ID2)

    def test_reads_crlf_and_multi_line_data(self) -> None:
        raw = 'data: {"type":"progress","message":"x"}\r\n\r\n: keep-alive\r\n\r\ndata: {"type":"flow",\r\ndata: "id":"' + ID2 + '","name":"P"}\r\n\r\ndata: {"type":"done"}'
        sh, _ = make(stream(raw))
        self.assertEqual(sh.flows.generate(prompt="p", **self.ARGS)["id"], ID2)

    def test_error_event_raises(self) -> None:
        sh, _ = make(stream(sse(
            {"type": "error", "message": "AI credit limit reached. Upgrade your plan or add more credits.", "code": "CREDITS_EXHAUSTED"},
            {"type": "done"},
        )))
        with self.assertRaises(SociaHiveError) as ctx:
            sh.flows.generate(prompt="p", **self.ARGS)
        self.assertEqual(ctx.exception.code, "CREDITS_EXHAUSTED")
        self.assertEqual(str(ctx.exception), "AI credit limit reached. Upgrade your plan or add more credits.")
        self.assertEqual(ctx.exception.status, 200)

    def test_saved_flow_wins_over_an_earlier_error(self) -> None:
        sh, _ = make(stream(sse({"type": "error", "message": "Retrying", "code": "RETRY"}, {"type": "flow", "id": ID2, "name": "P"}, {"type": "done"})))
        self.assertEqual(sh.flows.generate(prompt="p", **self.ARGS)["id"], ID2)

    def test_stream_without_a_flow_raises_no_flow(self) -> None:
        sh, _ = make(stream(sse({"type": "text", "content": "Which post should this run on?"}, {"type": "done"})))
        with self.assertRaises(SociaHiveError) as ctx:
            sh.flows.generate(prompt="p", **self.ARGS)
        self.assertEqual(ctx.exception.code, "no_flow")
        self.assertIn("Which post should this run on?", str(ctx.exception))
        sh, _ = make(stream(""))
        with self.assertRaises(SociaHiveError) as ctx:
            sh.flows.generate(prompt="p", **self.ARGS)
        self.assertEqual(ctx.exception.code, "no_flow")

    def test_non_2xx_raises(self) -> None:
        sh, _ = make(lambda r: httpx.Response(403, json={"error": "feature_disabled"}))
        with self.assertRaises(SociaHiveError) as ctx:
            sh.flows.generate(prompt="p", **self.ARGS)
        self.assertEqual(ctx.exception.status, 403)
        self.assertEqual(ctx.exception.code, "feature_disabled")

    def test_needs_a_prompt(self) -> None:
        sh, calls = make()
        with self.assertRaises(ValueError):
            sh.flows.generate(prompt="  ", **self.ARGS)
        self.assertEqual(calls, [])


class WebhookSignatureTest(unittest.TestCase):
    def test_verify(self) -> None:
        secret, body, t = "s" * 64, '{"event":"post.failed"}', 1791532800
        sig = hmac.new(secret.encode(), f"{t}.{body}".encode(), hashlib.sha256).hexdigest()
        header = f"t={t},v1={sig}"
        self.assertTrue(verify_webhook_signature(body=body, signature=header, secret=secret, now=t))
        self.assertFalse(verify_webhook_signature(body=body + "x", signature=header, secret=secret, now=t))
        self.assertFalse(verify_webhook_signature(body=body, signature=header, secret=secret, now=t + 301))


class GeneratedTypesTest(unittest.TestCase):
    def test_generated_module_imports(self) -> None:
        from sociahive import api

        self.assertIn("next_cursor", api.MediaLibraryPage.__annotations__)
        self.assertIn("slot_id", api.FreeSlot.__annotations__)
        self.assertIn("midFlowInRemovedSteps", api.FlowPendingChanges.__annotations__)
        self.assertIn("pending", api.FlowGraphEnvelope.__annotations__)


if __name__ == "__main__":
    unittest.main()
