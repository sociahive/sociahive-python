"""Reads the answer of ``POST /flows/generate``.

The endpoint answers with a server-sent event stream, not a JSON flow: each
event is one ``data:`` line holding a JSON object with a ``type``:

- ``progress`` (``message``): what the AI is doing
- ``text`` (``content``): the AI's own words, in pieces
- ``flow`` (``id``, ``name``): the flow it saved as a draft
- ``error`` (``message``, ``code``)
- ``done``: the last event
"""

from __future__ import annotations

import json
import re
from typing import Any

from .errors import SociaHiveError


def parse_event_stream(text: str) -> list[dict[str, Any]]:
    """The ``data`` of each event in an event stream, parsed as JSON. Lines that are not JSON are skipped."""
    events: list[dict[str, Any]] = []
    data: list[str] = []

    def flush() -> None:
        if data:
            try:
                parsed = json.loads("\n".join(data))
            except ValueError:
                parsed = None
            if isinstance(parsed, dict):
                events.append(parsed)
        data.clear()

    for line in re.split(r"\r\n|\r|\n", text):
        if line == "":
            flush()
        elif line.startswith("data:"):
            value = line[5:]
            data.append(value[1:] if value.startswith(" ") else value)
    flush()
    return events


def flow_from_stream(text: str) -> dict[str, Any]:
    """The saved flow of a generate stream: ``{"id", "name", "text"}``.

    A ``flow`` event means the flow was saved, so it is returned even when an
    ``error`` event came before it. Without one, the first ``error`` event is
    raised; a stream with neither raises ``no_flow`` with the AI's text as the
    message. Both errors carry status 200: the stream itself was answered with 200.
    """
    flow: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    said = ""
    for event in parse_event_stream(text):
        kind = event.get("type")
        if kind == "text" and isinstance(event.get("content"), str):
            said += event["content"]
        elif kind == "flow" and isinstance(event.get("id"), str) and event["id"]:
            name = event.get("name")
            flow = {"id": event["id"], "name": name if isinstance(name, str) else ""}
        elif kind == "error" and error is None:
            message = event.get("message")
            code = event.get("code")
            error = {
                "message": message if isinstance(message, str) and message else "The flow could not be generated",
                "code": code if isinstance(code, str) else "generation_failed",
            }
    if flow is not None:
        return {**flow, "text": said}
    if error is not None:
        raise SociaHiveError(error["message"], status=200, body=text, code=error["code"])
    reply = said.strip()
    raise SociaHiveError(
        f"No flow was generated. The AI answered: {reply}" if reply else "No flow was generated",
        status=200, body=text, code="no_flow",
    )
