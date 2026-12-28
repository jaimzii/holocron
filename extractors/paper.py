"""Research-paper extractor (arXiv).

Pulls the abstract and metadata for an arXiv paper. We deliberately do not
download or parse the full PDF here — the abstract plus a link to the PDF is
enough for the Claude reasoning layer to tag and summarize, and keeps the
pipeline fast. Full-text PDF parsing can be added later if a paper warrants it.
"""

import re

import arxiv

from .base import ExtractResult

# Matches the arXiv identifier in /abs/<id>, /pdf/<id>, /pdf/<id>.pdf, with an
# optional version suffix. Covers both new (2401.12345) and old (cs/0301001)
# style IDs.
_ARXIV_ID = re.compile(
    r"(?:abs|pdf)/(?P<id>(?:[a-z\-]+(?:\.[A-Z]{2})?/\d{7})|(?:\d{4}\.\d{4,5}))(?:v\d+)?",
    re.IGNORECASE,
)

_client = arxiv.Client()


def _arxiv_id(url: str) -> str | None:
    """Extract the arXiv identifier from an abs/ or pdf/ URL."""
    match = _ARXIV_ID.search(url)
    return match.group("id") if match else None


def extract(url: str) -> ExtractResult:
    """Fetch an arXiv paper's title, authors, and abstract."""
    paper_id = _arxiv_id(url)
    if not paper_id:
        return ExtractResult(url=url, type="paper")

    try:
        result = next(_client.results(arxiv.Search(id_list=[paper_id])))
    except (StopIteration, arxiv.ArxivError):
        return ExtractResult(url=url, type="paper")

    # The abstract is the extracted "content"; reasoning layer summarizes it.
    abstract = (result.summary or "").strip().replace("\n", " ")

    return ExtractResult(
        url=url,
        type="paper",
        title=(result.title or "").strip().replace("\n", " "),
        content=abstract,
        author=", ".join(a.name for a in result.authors),
        published=result.published.date().isoformat() if result.published else "",
        extra={
            "arxiv_id": paper_id,
            "pdf_url": result.pdf_url or "",
            "primary_category": result.primary_category or "",
            "categories": result.categories or [],
            "doi": result.doi or "",
            "comment": result.comment or "",
        },
    )
