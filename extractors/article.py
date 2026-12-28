"""Article extractor.

Primary extractor for generic web pages and the fallback for anything the
router couldn't classify more specifically.

Trafilatura is tried first. On the pages where it returns nothing (e.g.
blog.samaltman.com — HTML fetches fine but extraction yields empty), we fall
back to a Mozilla Readability port (readabilipy). When Node is available
readabilipy runs the real Readability.js; otherwise it uses its pure-Python
parser.
"""

import json

import requests
import trafilatura
from readabilipy import simple_json_from_html_string

try:
    from readabilipy.simple_json import have_node
except Exception:  # pragma: no cover - defensive against API drift

    def have_node() -> bool:
        return False


from .base import ExtractResult

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Safari/537.36"
    )
}


def extract(url: str) -> ExtractResult:
    """Fetch a URL and extract its main article text + metadata."""
    downloaded = trafilatura.fetch_url(url)
    if downloaded:
        result = _extract_with_trafilatura(url, downloaded)
        if result:
            return result

    # Trafilatura got nothing usable — fall back to Readability.
    return _extract_with_readability(url)


def _extract_with_trafilatura(url: str, downloaded: str) -> ExtractResult | None:
    """Run Trafilatura. Returns None when it yields no usable content."""
    extracted = trafilatura.extract(
        downloaded,
        output_format="json",
        include_comments=False,
        include_tables=True,
        with_metadata=True,
        favor_recall=True,
    )
    if not extracted:
        return None

    data = json.loads(extracted)
    result = ExtractResult(
        url=url,
        type="article",
        title=data.get("title") or "",
        content=data.get("text") or "",
        author=data.get("author") or "",
        published=data.get("date") or "",
        extra={
            "sitename": data.get("sitename") or "",
            "description": data.get("description") or "",
            "extractor": "trafilatura",
        },
    )
    return result if result else None


def _extract_with_readability(url: str) -> ExtractResult:
    """Fetch HTML ourselves and extract via a Mozilla Readability port."""
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=20)
        resp.raise_for_status()
    except requests.RequestException:
        return ExtractResult(url=url, type="article")

    parsed = simple_json_from_html_string(resp.text, use_readability=have_node())
    blocks = parsed.get("plain_text") or []
    content = "\n\n".join(b.get("text", "") for b in blocks).strip()

    return ExtractResult(
        url=url,
        type="article",
        title=parsed.get("title") or "",
        content=content,
        author=parsed.get("byline") or "",
        extra={"extractor": "readability"},
    )
