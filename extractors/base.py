"""Shared extractor result type.

Every extractor returns an ExtractResult so the Claude reasoning layer and the
.md writer have a consistent shape to work with regardless of source.
"""

from dataclasses import dataclass, field


@dataclass
class ExtractResult:
    """Normalized output of any extractor."""

    url: str
    type: str  # one of config.SOURCE_TYPES
    title: str = ""
    content: str = ""  # full extracted text (transcript / article / README)
    author: str = ""
    published: str = ""  # source publish date if available (ISO or raw)
    extra: dict = field(default_factory=dict)  # source-specific metadata

    def __bool__(self) -> bool:
        """Truthy when we actually got usable content."""
        return bool(self.content.strip())

    @property
    def content_complete(self) -> bool:
        """False when extractors flag partial/truncated content (e.g. X Article preview)."""
        return self.extra.get("content_complete", True)
