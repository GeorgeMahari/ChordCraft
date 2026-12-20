"""YouTube integration: URL parsing and metadata lookup.

Only the official embedded player, oEmbed and Data API metadata are used. This module never
downloads, extracts or processes YouTube audio/video — a video URL is not an audio
source for chord analysis.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

import httpx

from app.core.config import get_settings

VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com"}
_API = "https://www.googleapis.com/youtube/v3"


def parse_video_id(url_or_id: str) -> str | None:
    """Extract and validate an 11-character video ID from common URL forms.

    Supports watch?v=, youtu.be/, /embed/, /shorts/, /live/, /v/ and mobile hosts.
    Returns None for anything malformed.
    """
    value = url_or_id.strip()
    if VIDEO_ID_RE.match(value):
        return value
    if not re.match(r"^https?://", value, re.IGNORECASE):
        value = "https://" + value
    try:
        parsed = urlparse(value)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    host = (parsed.hostname or "").lower()
    candidate: str | None = None
    if host in ("youtu.be", "www.youtu.be"):
        candidate = parsed.path.lstrip("/").split("/")[0]
    elif host in _HOSTS:
        if parsed.path == "/watch":
            candidate = (parse_qs(parsed.query).get("v") or [None])[0]
        else:
            match = re.match(r"^/(embed|shorts|live|v)/([^/?#]+)", parsed.path)
            candidate = match.group(2) if match else None
    if candidate and VIDEO_ID_RE.match(candidate):
        return candidate
    return None


@dataclass
class VideoMetadata:
    video_id: str
    title: str
    channel: str
    thumbnail_url: str | None
    duration_iso: str | None
    embeddable: bool


class YouTubeNotConfigured(Exception):
    pass


class YouTubeApiError(Exception):
    pass


def _api_get(path: str, params: dict[str, object], client: httpx.Client | None) -> dict:
    try:
        if client is not None:
            response = client.get(f"{_API}/{path}", params=params)
        else:
            with httpx.Client(timeout=8.0) as http:
                response = http.get(f"{_API}/{path}", params=params)
    except httpx.HTTPError as exc:
        raise YouTubeApiError("Serviciul YouTube nu poate fi contactat.") from exc
    if response.status_code != 200:
        raise YouTubeApiError(f"YouTube Data API a răspuns cu codul {response.status_code}.")
    return response.json()


def fetch_video_metadata(video_id: str, client: httpx.Client | None = None) -> VideoMetadata | None:
    """Look up a video via the Data API. Raises YouTubeNotConfigured without an API key."""
    settings = get_settings()
    if not settings.youtube_configured:
        raise YouTubeNotConfigured()
    params = {"part": "snippet,contentDetails,status", "id": video_id, "key": settings.youtube_api_key}
    items = _api_get("videos", params, client).get("items", [])
    if not items:
        return None
    item = items[0]
    snippet = item.get("snippet", {})
    thumbs = snippet.get("thumbnails", {})
    thumb = (thumbs.get("medium") or thumbs.get("default") or {}).get("url")
    return VideoMetadata(
        video_id=video_id,
        title=snippet.get("title", ""),
        channel=snippet.get("channelTitle", ""),
        thumbnail_url=thumb,
        duration_iso=item.get("contentDetails", {}).get("duration"),
        embeddable=bool(item.get("status", {}).get("embeddable", True)),
    )


def fetch_oembed(video_id: str, client: httpx.Client | None = None) -> VideoMetadata | None:
    """Title, channel and thumbnail from YouTube's public oEmbed endpoint (no API key needed).

    Returns None when YouTube gives no details: missing, private or non-embeddable video.
    """
    params: dict[str, object] = {"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"}
    try:
        if client is not None:
            response = client.get("https://www.youtube.com/oembed", params=params)
        else:
            with httpx.Client(timeout=8.0) as http:
                response = http.get("https://www.youtube.com/oembed", params=params)
    except httpx.HTTPError as exc:
        raise YouTubeApiError("Serviciul YouTube nu poate fi contactat.") from exc
    if response.status_code != 200:
        return None
    data = response.json()
    return VideoMetadata(video_id, data.get("title", ""), data.get("author_name", ""), data.get("thumbnail_url"), None, True)


def search_videos(query: str, max_results: int = 8, client: httpx.Client | None = None) -> list[VideoMetadata]:
    settings = get_settings()
    if not settings.youtube_configured:
        raise YouTubeNotConfigured()
    params = {
        "part": "snippet",
        "q": query,
        "type": "video",
        "videoEmbeddable": "true",
        "maxResults": max(1, min(max_results, 15)),
        "key": settings.youtube_api_key,
    }
    results = []
    for item in _api_get("search", params, client).get("items", []):
        video_id = item.get("id", {}).get("videoId")
        if not video_id:
            continue
        snippet = item.get("snippet", {})
        thumbs = snippet.get("thumbnails", {})
        results.append(
            VideoMetadata(
                video_id=video_id,
                title=snippet.get("title", ""),
                channel=snippet.get("channelTitle", ""),
                thumbnail_url=(thumbs.get("medium") or thumbs.get("default") or {}).get("url"),
                duration_iso=None,
                embeddable=True,
            )
        )
    return results
