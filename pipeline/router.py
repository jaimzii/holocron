"""URL type router: classify a URL into one of config.SOURCE_TYPES.

Pure domain/regex matching — no network calls. Unrecognized hosts default to
"website" (generic readable page). Extraction may still route website → article
extractor in main.py until per-type extractors exist.
"""

import re
from urllib.parse import urlparse


def _host(url: str) -> str:
    """Return the lowercased hostname without a leading 'www.'."""
    netloc = urlparse(url).netloc.lower()
    return netloc[4:] if netloc.startswith("www.") else netloc


def classify(url: str) -> str:
    """Classify a URL into a source type.

    Returns one of config.SOURCE_TYPES. Defaults to "website" for unknown hosts.
    """
    host = _host(url)
    path = urlparse(url).path.lower()

    # YouTube — full and short links
    if host in ("youtube.com", "m.youtube.com", "youtu.be") or host.endswith(
        ".youtube.com"
    ):
        return "youtube"

    # Research papers — arXiv (and common mirrors)
    if host in ("arxiv.org", "export.arxiv.org") or host.endswith(".arxiv.org"):
        return "paper"

    # GitHub repos
    if host == "github.com":
        return "github"

    # Amazon short links (product pages)
    if host == "a.co":
        return "amazon"

    # Google Docs
    if host == "docs.google.com":
        return "google-doc"

    # LinkedIn — jobs vs everything else
    if host == "linkedin.com" or host.endswith(".linkedin.com"):
        if path.startswith("/jobs"):
            return "job-description"
        return "linkedin"

    # Default: generic website (not a known platform)
    return "website"
