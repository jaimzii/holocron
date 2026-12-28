"""Prompt loader for the reasoning layer.

Loads system.md (with taxonomy placeholders) and optional per-source addenda
from pipeline/prompts/. Edit those files during backlog calibration; changes
apply on the next pipeline run without touching claude_layer.py.
"""

from pathlib import Path

import config

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"


def _substitute_taxonomy(text: str) -> str:
    return (
        text.replace("{{SEED_TAGS}}", ", ".join(config.SEED_TAGS))
        .replace("{{USE_CASES}}", ", ".join(config.USE_CASES))
    )


def load_system_prompt(source_type: str | None = None) -> str:
    """Build the full system prompt: core instructions + optional source addendum."""
    system_path = PROMPTS_DIR / "system.md"
    if not system_path.exists():
        raise FileNotFoundError(f"Missing prompt file: {system_path}")

    parts = [_substitute_taxonomy(system_path.read_text(encoding="utf-8").strip())]

    if source_type:
        addendum_path = PROMPTS_DIR / "source" / f"{source_type}.md"
        if addendum_path.exists():
            parts.append(addendum_path.read_text(encoding="utf-8").strip())

    return "\n\n".join(parts)
