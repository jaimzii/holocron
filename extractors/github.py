"""GitHub extractor using the public REST API.

Pulls repo metadata + the rendered README. Unauthenticated calls are rate
limited to 60/hour; set ``GITHUB_TOKEN`` for 5,000/hour batch runs.
"""

from __future__ import annotations

import base64
import os
import re
from urllib.parse import unquote, urlparse

import requests

from .base import ExtractResult

API = "https://api.github.com"

# github.com path prefixes that are never owner/repo links.
_RESERVED_TOP = frozenset(
    {
        "about",
        "collections",
        "contact",
        "customer-stories",
        "enterprise",
        "events",
        "explore",
        "features",
        "join",
        "login",
        "logout",
        "marketplace",
        "organizations",
        "orgs",
        "pricing",
        "search",
        "security",
        "settings",
        "signup",
        "sponsors",
        "team",
        "topics",
        "trending",
        "users",
    }
)

# Segments after owner/repo that we normalize away (still extract repo root).
_REPO_SUBPATHS = frozenset(
    {
        "actions",
        "activity",
        "blob",
        "branches",
        "codespaces",
        "commit",
        "commits",
        "community",
        "compare",
        "contributors",
        "discussions",
        "find",
        "forks",
        "graphs",
        "issues",
        "labels",
        "milestones",
        "network",
        "packages",
        "projects",
        "pull",
        "pulls",
        "pulse",
        "releases",
        "security",
        "stargazers",
        "tags",
        "tree",
        "watchers",
        "wiki",
    }
)


def _api_headers() -> dict[str, str]:
    headers = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _unsupported_shape(url: str) -> str | None:
    """Return a human-readable reason when the URL is not a repo link."""
    parsed = urlparse(url)
    host = parsed.netloc.lower().removeprefix("www.")
    if host != "github.com":
        return None

    parts = [unquote(part) for part in parsed.path.split("/") if part]
    if not parts:
        return "Not a repository URL — need github.com/owner/repo"
    if len(parts) < 2:
        return "Not a repository URL — need github.com/owner/repo"
    if parts[0].lower() in _RESERVED_TOP:
        return f"'{parts[0]}' URL — not a repository link"
    return None


def _owner_repo(url: str) -> tuple[str, str, str | None]:
    """Extract (owner, repo, url_note) from a github.com URL."""
    parts = [unquote(part) for part in urlparse(url).path.split("/") if part]
    if len(parts) < 2:
        raise ValueError(f"Not a repo URL: {url}")

    owner, repo = parts[0], parts[1]
    if repo.endswith(".git"):
        repo = repo[:-4]

    url_note = None
    if len(parts) >= 3 and parts[2].lower() in _REPO_SUBPATHS:
        url_note = (
            f"Normalized from /{parts[2]}/… path — extracted repo README, "
            "not the linked file or release page"
        )

    return owner, repo, url_note


def _rate_limit_extra(resp: requests.Response) -> dict:
    extra: dict = {}
    remaining = resp.headers.get("X-RateLimit-Remaining")
    limit = resp.headers.get("X-RateLimit-Limit")
    if remaining is not None:
        extra["rate_limit_remaining"] = int(remaining)
    if limit is not None:
        extra["rate_limit_limit"] = int(limit)
    return extra


def _clean_readme(text: str) -> str:
    """Strip HTML/badge noise from README markdown before AI or display."""
    if not text:
        return ""
    cleaned = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    cleaned = re.sub(
        r"<picture>.*?</picture>", "", cleaned, flags=re.DOTALL | re.IGNORECASE
    )
    cleaned = re.sub(
        r'<img[^>]*alt="([^"]*)"[^>]*>',
        r"\1",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"<[^>]+>", "", cleaned)
    cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _failure(url: str, title: str, error: str, **extra) -> ExtractResult:
    return ExtractResult(
        url=url,
        type="github",
        title=title,
        content="",
        extra={"extractor": "github-api", "error": error, **extra},
    )


def _api_error(
    url: str, owner: str, repo: str, resp: requests.Response
) -> ExtractResult:
    rate_extra = _rate_limit_extra(resp)

    if resp.status_code == 404:
        return _failure(
            url,
            f"{owner}/{repo}",
            "Repository not found (private, deleted, or misspelled owner/repo).",
            **rate_extra,
        )

    if resp.status_code == 403:
        if resp.headers.get("X-RateLimit-Remaining") == "0":
            msg = "GitHub API rate limit exceeded (60/hr unauthenticated)."
            if not os.environ.get("GITHUB_TOKEN", "").strip():
                msg += " Set GITHUB_TOKEN for 5,000/hr."
            reset = resp.headers.get("X-RateLimit-Reset")
            if reset:
                rate_extra["rate_limit_reset"] = reset
            return _failure(url, f"{owner}/{repo}", msg, **rate_extra)
        return _failure(
            url,
            f"{owner}/{repo}",
            "GitHub API access forbidden (private repo or blocked).",
            **rate_extra,
        )

    if resp.status_code == 401:
        return _failure(
            url,
            f"{owner}/{repo}",
            "GitHub API authentication failed — check GITHUB_TOKEN.",
            auth_required=True,
            **rate_extra,
        )

    return _failure(
        url,
        f"{owner}/{repo}",
        f"GitHub API error {resp.status_code}: {resp.reason}.",
        **rate_extra,
    )


def extract(url: str) -> ExtractResult:
    """Extract GitHub repo metadata + README text."""
    shape_error = _unsupported_shape(url)
    if shape_error:
        return _failure(url, "Unsupported GitHub URL", shape_error)

    try:
        owner, repo, url_note = _owner_repo(url)
    except ValueError as exc:
        return _failure(url, "Unsupported GitHub URL", str(exc))

    headers = _api_headers()

    try:
        meta = requests.get(
            f"{API}/repos/{owner}/{repo}", headers=headers, timeout=30
        )
    except requests.RequestException as exc:
        return _failure(
            url,
            f"{owner}/{repo}",
            f"Network error talking to GitHub API: {exc}",
        )

    if not meta.ok:
        return _api_error(url, owner, repo, meta)

    m = meta.json()

    readme_text = ""
    try:
        readme = requests.get(
            f"{API}/repos/{owner}/{repo}/readme", headers=headers, timeout=30
        )
    except requests.RequestException:
        readme = None

    if readme is not None and readme.ok:
        payload = readme.json()
        if payload.get("encoding") == "base64":
            readme_text = base64.b64decode(payload["content"]).decode(
                "utf-8", errors="replace"
            )

    description = m.get("description") or ""
    readme_clean = _clean_readme(readme_text)
    content = readme_clean or description

    extra = {
        "description": description,
        "stars": m.get("stargazers_count"),
        "language": m.get("language") or "",
        "topics": m.get("topics") or [],
        "homepage": m.get("homepage") or "",
        "repo": f"{owner}/{repo}",
        "extractor": "github-api",
        **_rate_limit_extra(meta),
    }
    if url_note:
        extra["url_note"] = url_note
    if os.environ.get("GITHUB_TOKEN", "").strip():
        extra["authenticated"] = True
    elif extra.get("rate_limit_limit") == 60:
        extra["rate_limit_note"] = (
            "Unauthenticated: 60 req/hr. Set GITHUB_TOKEN for batch backlog runs."
        )

    return ExtractResult(
        url=url,
        type="github",
        title=m.get("full_name") or f"{owner}/{repo}",
        content=content,
        author=owner,
        published=m.get("created_at") or "",
        extra=extra,
    )
