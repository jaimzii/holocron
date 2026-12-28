"""Write a processed note to the Obsidian vault inbox.

Renders YAML frontmatter + full extracted content + Claude Notes section
to VAULT_PATH/INBOX_SUBDIR/{slug}.md.
"""

import re
from pathlib import Path

import yaml

import config
from extractors.base import ExtractResult


def _slug(title: str, url: str) -> str:
    base = (title or url).lower()
    slug = re.sub(r"[^a-z0-9]+", "-", base).strip("-")
    return slug[:80]


def write(
    result: ExtractResult,
    frontmatter: dict,
    *,
    subdir: str | None = None,
) -> Path:
    """Render and write the .md file to the vault.

    Args:
        subdir: Vault subfolder (default: config.INBOX_SUBDIR).
                Use config.STAGING_SUBDIR for calibration drafts.

    Returns the path of the written file. Appends a counter suffix on slug
    collision rather than overwriting.
    """
    dest = config.VAULT_PATH / (subdir or config.INBOX_SUBDIR)
    dest.mkdir(parents=True, exist_ok=True)

    slug = _slug(frontmatter.get("title", ""), result.url)
    path = dest / f"{slug}.md"

    counter = 1
    while path.exists():
        path = dest / f"{slug}-{counter}.md"
        counter += 1

    # Body-only keys — not YAML frontmatter
    body_keys = {"claude_notes", "repo_profile"}
    fm = {k: v for k, v in frontmatter.items() if k not in body_keys}
    fm_yaml = yaml.dump(fm, allow_unicode=True, sort_keys=False, default_flow_style=False)

    title = frontmatter.get("title", "")
    claude_notes = frontmatter.get("claude_notes", "").strip()
    note_body = frontmatter.get("repo_profile") or result.content

    body = f"---\n{fm_yaml}---\n\n# {title}\n\n{note_body}\n"
    if claude_notes:
        body += f"\n---\n## Claude Notes\n\n{claude_notes}\n"

    path.write_text(body, encoding="utf-8")
    return path
