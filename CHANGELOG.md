# Changelog

All notable changes to the `sociahive` Python package are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.8.0] - 2026-12-28

### Added

- `sh.youtube.comments()`, `sh.youtube.moderate_comments()` and `sh.youtube.set_captions()` list and moderate the comments on a connected YouTube channel, and set a video's captions from an .srt or .vtt link.
- `sh.facebook.posts()`, `sh.facebook.update_post()`, `sh.facebook.delete_post()`, `sh.facebook.comments()`, `sh.facebook.moderate_comments()` and `sh.facebook.reply_to_comment()` manage what is already on a connected Facebook Page: list its posts, edit one SociaHive published, delete one, and read, hide, unhide, delete or answer comments.
- Facebook targets take the content type `reel`, and the `metadata` options `fb_cta_type`, `fb_cta_link` (a button on a link post) and `fb_target_countries` (who sees the post).
- YouTube targets take `yt_captions_url` and `yt_captions_language`.

## [0.7.0] - 2026-12-28

### Added

- `sh.youtube.videos()`, `sh.youtube.update_video(video_id, ...)`, `sh.youtube.playlists()` and `sh.youtube.add_to_playlist(video_id, ...)` manage what is already on a connected YouTube channel, including videos that were not posted through SociaHive. `update_video` changes the title, description, tags, category, privacy, embedding or license, and only the fields you pass. `add_to_playlist` takes `playlist_id` or `playlist_title`; a title no playlist has creates it. Up to 30 edits and 50 playlist additions a day.
- Post options for YouTube targets, in the target's `metadata`: `yt_playlist`, `yt_notify_subscribers`, `yt_embeddable` and `yt_license`.

### Changed

- A video's `cover_url` is also sent to Facebook video posts.

## [0.6.0] - 2026-12-27

### Added

- `sh.posts.set_youtube_thumbnail(post_id, thumbnail_url, account_id=None)` sets a new custom thumbnail on the YouTube video or Short a post already published. It returns `{"updated": [...]}`, the channels and videos that were changed. It raises `SociaHiveError` with `code == "NOT_PUBLISHED"` when the video is not live yet (set the `yt_thumbnail_url` option on the post instead), `"VIDEO_PROCESSING"` while YouTube is still processing the video, and `"THUMBNAIL_NOT_SET"` with YouTube's reason when YouTube refuses the image. Up to 20 thumbnail changes a day.

### Changed

- Types regenerated from the API's OpenAPI document: sequence steps list every step type (`message`, `delay`, `action`, `sms`, `email`, `condition`).

## [0.5.0] - 2026-12-12

### Fixed

- `sh.flows.generate()` works. It sent `description`, which the API refuses with HTTP 400, and expected a JSON flow, but the API answers with an event stream. It now sends `prompt`, reads the stream and returns the saved flow as `{"id", "name", "text"}` (`text` is what the AI said while it built the flow). Read the steps with `sh.flows.get(flow_id)`. It raises `SociaHiveError` with the stream's `code` when the AI reports an error, and with `code == "no_flow"` when the stream ends without a flow. It waits up to two minutes; pass `timeout=` (seconds) to change that. `description=` still works as the deprecated name of `prompt=` and emits a `DeprecationWarning`.
- `sociahive.api.ConnectedAccount` lists the fields the API returns: `username`, `name`, `profile_picture_url`, `account_type` and `status` are added; `platform_username`, `is_active` and `created_at` are removed, because the API never returned them. Use `status == "connected"` for `is_active` and `username` for `platform_username`.
- `sh.flows.add_node()`, `sh.flows.update_node()` and `sh.flows.add_edge()` return the node or edge. They returned the API's `{"node": ...}` or `{"edge": ...}` answer, so `result["id"]` raised `KeyError`. An answer without `node` or `edge` is returned as is. **Breaking** for code that read `["node"]` or `["edge"]` from the result.
- `sh.flows.delete()` returns the API's answer, `{"success", "message", "flow"}`, with the flow it moved to trash (status `archived`). It returned `None`.
- `sh.flows.add_edge()` works. It sent `source` and `target`, which the API refuses with HTTP 400; it now sends `source_id` and `target_id`, plus `label`, `condition` and `id` when given. `source=` and `target=` still work as deprecated names and emit a `DeprecationWarning`. It raises `ValueError` without both steps. A connection always leaves the source step's default output.
- `sh.flows.add_node()` and `sh.flows.update_node()` return the step's database id as `id`, the id `update_node()` and `add_edge()` take, as `sh.flows.get()` already did. `add_node()` returned the id the step was created with, which no route accepts; that id is now in `temp_id`. **Breaking** for code that kept the created-with id from `add_node()`.

### Added

- `sh.flows.collected_data()` takes the filters `page`, `limit`, `field_type`, `search_term`, `validation_status`, `date_from` and `date_to`.
- `sh.flows.generate()` takes `locale`, the language the AI writes in.
- `sh.accounts.list()` and `sh.flows.create()` document the fields the API returns and takes, including `selected_account_id`, `status` and `reconnect_to_publish` on accounts, and `seed_prompt` and `idempotency_key` on a new flow.

### Changed

- `sh.flows.add_node()`: `position=` is required, as the API requires it, and `data=` is optional; `name=` and `id=` can be sent too. **Breaking** for code that left out `position=`; the API refused those calls.
- `sh.flows.add_edge()`: `source_handle=`, `target_handle=`, `type=` and `data=` are deprecated, emit a `DeprecationWarning` and are no longer sent, because the API never read them. Use `label=` and `condition=`.
- `sh.flows.update_node()` is documented as what it does: the `data` you send replaces the step's whole `data`, its `name` included.

## [0.4.0] - 2026-11-07

### Added

- `sh.approvals`: `list` (posts waiting for your approval), `get`, `approve`, `request_changes` and `undo`. `approve` returns the whole response, because `undo` (a `batch_id`, valid 30 seconds) sits next to `data`. Send `content_hash` from `list` or `get` so a post edited since is refused instead of approved.
- `sh.comments`: `list`, `add` (team or client visibility, replies with `parent_id`), `resolve`, `inbox` and `mark_seen`.
- `sh.notifications`: `matrix`, `update_matrix`, `mute_client` and `unmute_client`.
- TypedDicts for these endpoints in `sociahive.api` (`WaitingApproval`, `ApprovalView`, `PostComment`, `PostCommentThreads`, `CommentsInboxItem`, `NotificationMatrixPatch` and others).

## [0.3.0] - 2026-11-05

### Added

- Unpublished changes of a live flow. Edits to a published or paused flow wait as unpublished changes while people keep getting the live version.
  - `sh.flows.pending(flow_id)` previews what publishing them would change: steps added, removed and changed, and how many people are partway through a removed step.
  - `sh.flows.publish_changes(flow_id, expected_rev=...)` publishes them with the same checks as turning a flow on, and returns the flow and an `undo` token.
  - `sh.flows.discard_changes(flow_id, expected_rev=None)` drops them; the live version is unchanged.
  - `sh.flows.get(flow_id, version="pending")` returns the unpublished version of the graph, with `pending` (its `rev`, or `None` when there are none) and `target`.
  - `sh.flows.list()` items carry `hasPendingChanges`.
- Generated types: `FlowPendingChanges`, `FlowPendingPublished`, `FlowPendingDiscarded`, `FlowPendingSummary`, and the other fields the API added since 0.2.1 (for example `reconnect_to_publish` on connected accounts and PDF uploads for flow messages).

## [0.2.1] - 2026-10-26

### Changed

- Releases are published from GitHub Actions through PyPI trusted publishing. No code changes.

## [0.2.0] - 2026-10-20

### Added

- New resources: `media` (media library, uploads, AI images), `signatures`, `posting_slots` (with `find_slot`), `link_clicks`, `review_links`, `plugs`, `calendar`, `client_invites`, `rss_feeds` and `webhooks`.
- `posts.delete`, `posts.duplicate` and `analytics.content_insights`.
- `TypedDict` types generated from the OpenAPI spec, in `sociahive.api`.
- `verify_webhook_signature` checks the `X-SociaHive-Signature` header of a webhook delivery.
- `SociaHiveError.retry_after`: seconds from the `Retry-After` header on a 429.

### Changed

- Platform ids are plain `str`, so a platform added later needs no SDK release.
- The documented platform ids cover every public platform, including Telegram channels, Discord, Slack, Mastodon, Lemmy, Tumblr, Dev.to, Hashnode, WordPress, Listmonk, Dribbble, Twitch and Kick.
- `SociaHiveError.code` prefers the server's `code` field and falls back to `error`.
- Package contact is support@sociahive.com.

### Fixed

- `sh.posts.bulk` now matches `POST /posts/bulk`: `bulk(action, post_ids, *, scheduled_for=, timezone=, status=)` runs schedule, delete or update_status on up to 50 existing posts and returns the counts. It used to send `{"posts": [...]}`, which the API refuses. **Breaking** for anyone calling the old signature; create posts with `sh.posts.create` instead.
- `sh.flows.list` requires `platform_user_id`, as the API does.

## [0.1.0] - 2026-05-20

First release on PyPI.

### Added

- `SociaHive` client with API key (`X-API-Key`) or OAuth bearer token auth, built on `httpx`, usable as a context manager.
- `sh.accounts.list`.
- `sh.posts`: `list`, `get`, `create`, `update`, `schedule`, `publish`, `cancel`, `bulk`.
- `sh.flows`: `list`, `get`, `create`, `update`, `delete`, `activate`, `deactivate`, `add_node`, `update_node`, `add_edge`, `stats`, `collected_data`, `generate`.
- `sh.analytics`: `get`, `export`.
- `SociaHiveError` with `status`, `is_auth_error` and `is_rate_limited`.
- Python 3.9 or later.

[0.1.0]: https://pypi.org/project/sociahive/0.1.0/
[0.2.0]: https://pypi.org/project/sociahive/0.2.0/
[0.3.0]: https://pypi.org/project/sociahive/0.3.0/
[0.4.0]: https://pypi.org/project/sociahive/0.4.0/
[0.5.0]: https://pypi.org/project/sociahive/0.5.0/
