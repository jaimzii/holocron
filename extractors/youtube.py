"""YouTube extractor using yt-dlp.

Pulls video metadata and the transcript (subtitles or auto-captions) without
downloading the video itself.

URL shapes:
  - /watch?v=… and youtu.be/… — full video metadata + transcript when captions exist
  - /shorts/… — same as watch (Shorts are single videos)
  - /playlist?list=… — playlist metadata; transcript from the first video when
    captions are available (multi-video transcripts are not fetched)

Transcript formatting:
  Preferred track format is json3, flattened by concatenating segment ``utf8`` fields.
  json3 segments do not always include inter-word spaces at segment boundaries, so
  adjacent words can run together (e.g. ``witha dream`` instead of ``with a dream``).
  This is cosmetic; downstream reasoning handles it fine.
"""

from __future__ import annotations

import contextlib
import io
import re
from urllib.parse import urlparse

import yt_dlp

from .base import ExtractResult

JSON3_SPACING_NOTE = (
    "YouTube json3 captions concatenate segment text as-is; adjacent segments may "
    "omit spaces (e.g. 'witha dream'). Cosmetic only."
)

_YDL_OPTS = {
    "skip_download": True,
    "quiet": True,
    "no_warnings": True,
    "writesubtitles": True,
    "writeautomaticsub": True,
}


def _pick_subtitle_url(info: dict) -> tuple[str, str]:
    """Return (url, format) for a usable English transcript, or ('', '').

    Prefers human subtitles over auto-generated captions; falls back to any
    available track if no English one exists.
    """
    for store in (info.get("subtitles") or {}, info.get("automatic_captions") or {}):
        keys = [k for k in store if k.startswith("en")] or list(store)
        for key in keys:
            for track in store[key]:
                ext = track.get("ext")
                if ext in ("json3", "srv1", "vtt"):
                    return track.get("url", ""), ext or ""
    return "", ""


def _fetch_transcript_text(url: str, fmt: str, ydl: yt_dlp.YoutubeDL) -> str:
    """Download a json3/vtt subtitle track and flatten it to plain text."""
    import json

    raw = ""
    try:
        raw = ydl.urlopen(url).read().decode("utf-8", "replace")
    except Exception:
        with contextlib.suppress(Exception):
            import requests

            raw = requests.get(url, timeout=30).text

    if not raw or raw.lstrip().startswith("<") or "automated queries" in raw.lower():
        return ""

    if fmt == "json3" or raw.lstrip().startswith("{"):
        data = json.loads(raw)
        lines = []
        for event in data.get("events", []):
            for seg in event.get("segs", []) or []:
                text = seg.get("utf8", "")
                if text.strip():
                    lines.append(text)
        return "".join(lines).strip()

    cleaned = re.sub(r"<[^>]+>", "", raw)
    cleaned = re.sub(r"\d\d:\d\d:\d\d[.,]\d+ --> .*", "", cleaned)
    cleaned = re.sub(r"^WEBVTT.*$", "", cleaned, flags=re.MULTILINE)
    return "\n".join(line for line in cleaned.splitlines() if line.strip())


def _extract_info(url: str) -> tuple[dict, yt_dlp.YoutubeDL]:
    """Return (info, ydl) so subtitle fetches reuse the same yt-dlp session."""
    ydl = yt_dlp.YoutubeDL(_YDL_OPTS)
    with contextlib.redirect_stdout(io.StringIO()):
        info = ydl.extract_info(url, download=False)
    return info, ydl


def _classify_url_kind(url: str, info: dict) -> str:
    if info.get("_type") == "playlist":
        return "playlist"
    path = urlparse(url).path.lower()
    if "/shorts/" in path:
        return "short"
    return "video"


def _transcript_from_info(info: dict, ydl: yt_dlp.YoutubeDL) -> tuple[str, str, dict]:
    sub_url, fmt = _pick_subtitle_url(info)
    if not sub_url:
        return "", "", {}
    text = _fetch_transcript_text(sub_url, fmt, ydl)
    if text:
        return text, fmt, {}
    return "", fmt, {"subtitles_available": True, "transcript_fetch_failed": True}


def _transcript_extra(has_transcript: bool, transcript_format: str = "") -> dict:
    if not has_transcript:
        return {"has_transcript": False}
    extra = {"has_transcript": True}
    if transcript_format:
        extra["transcript_format"] = transcript_format
    if transcript_format == "json3":
        extra["transcript_spacing_note"] = JSON3_SPACING_NOTE
    return extra


def _video_result(
    url: str, info: dict, url_kind: str, ydl: yt_dlp.YoutubeDL
) -> ExtractResult:
    transcript, transcript_format, transcript_meta = _transcript_from_info(info, ydl)
    description = info.get("description") or ""
    content = transcript or description

    extra = {
        "url_kind": url_kind,
        "duration": info.get("duration"),
        "view_count": info.get("view_count"),
        "channel_url": info.get("channel_url") or "",
        "description": description,
        **_transcript_extra(bool(transcript), transcript_format),
        **transcript_meta,
    }

    return ExtractResult(
        url=url,
        type="youtube",
        title=info.get("title") or "",
        content=content,
        author=info.get("uploader") or info.get("channel") or "",
        published=info.get("upload_date") or "",
        extra=extra,
    )


def _playlist_result(url: str, info: dict, ydl: yt_dlp.YoutubeDL) -> ExtractResult:
    description = info.get("description") or ""
    entries = info.get("entries") or []
    playlist_count = info.get("playlist_count") or len(entries)

    transcript = ""
    transcript_format = ""
    transcript_meta: dict = {}
    first_video: dict | None = None

    if entries:
        first = entries[0]
        first_url = first.get("webpage_url") or first.get("url") or ""
        if first_url:
            first_video = {
                "url": first_url,
                "title": first.get("title") or "",
            }
            with contextlib.suppress(Exception):
                video_info, video_ydl = _extract_info(first_url)
                try:
                    transcript, transcript_format, transcript_meta = _transcript_from_info(
                        video_info, video_ydl
                    )
                finally:
                    video_ydl.close()
                if first_video["title"] == "":
                    first_video["title"] = video_info.get("title") or ""

    content = transcript or description
    has_transcript = bool(transcript)

    if has_transcript:
        extraction_scope = "playlist_metadata_plus_first_video_transcript"
        extraction_status = "playlist_first_video"
    else:
        extraction_scope = "playlist_metadata_only"
        extraction_status = "playlist_metadata_only"

    extra = {
        "url_kind": "playlist",
        "playlist_count": playlist_count,
        "limitation": (
            "Playlist URLs return collection metadata; only the first video's "
            "transcript is fetched when captions exist."
        ),
        "extraction_scope": extraction_scope,
        "extraction_status": extraction_status,
        "content_complete": False,
        "duration": None,
        "view_count": info.get("view_count"),
        "channel_url": info.get("channel_url") or "",
        "description": description,
        "first_video": first_video,
        **_transcript_extra(has_transcript, transcript_format),
        **transcript_meta,
    }

    return ExtractResult(
        url=url,
        type="youtube",
        title=info.get("title") or "",
        content=content,
        author=info.get("uploader") or info.get("channel") or "",
        published=info.get("modified_date") or info.get("upload_date") or "",
        extra=extra,
    )


def extract(url: str) -> ExtractResult:
    """Extract YouTube metadata + transcript."""
    info, ydl = _extract_info(url)
    try:
        url_kind = _classify_url_kind(url, info)
        if url_kind == "playlist":
            return _playlist_result(url, info, ydl)
        return _video_result(url, info, url_kind, ydl)
    finally:
        ydl.close()
