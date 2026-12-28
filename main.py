"""Holocron CLI entrypoint.

Usage:
    python main.py <url>                  # full pipeline: extract → reason → write
    python main.py <url> --extract-only   # print raw extraction, skip AI
    python main.py <url> --dry-run        # extract + reason, print result, skip write
"""

import sys

from extractors import article, github, paper, youtube
from extractors.base import ExtractResult
from pipeline.router import classify

EXTRACTORS = {
    "website": article.extract,  # Trafilatura/Readability for generic pages
    "youtube": youtube.extract,
    "github": github.extract,
    "paper": paper.extract,
    "amazon": None,
    "linkedin": None,
    "job-description": None,
    "google-doc": None,
}


def run(url: str, extract_only: bool = False, dry_run: bool = False) -> ExtractResult | None:
    source_type = classify(url)
    extractor = EXTRACTORS.get(source_type)

    print(f"URL:   {url}")
    print(f"TYPE:  {source_type}")
    print("-" * 70)

    if extractor is None:
        print(f"[!] No extractor wired up for '{source_type}' yet.")
        return None

    result = extractor(url)
    if result is None or not result.content.strip():
        if result is not None:
            if result.title:
                print(f"TITLE:     {result.title}")
            if result.extra.get("error"):
                print(f"[!] {result.extra['error']}")
            elif result.extra:
                print(f"EXTRA:     {result.extra}")
            if result.extra.get("auth_required"):
                print("[!] Authentication/session may be required.")
        print("[!] Extraction returned no content.")
        return result

    print(f"TITLE:     {result.title}")
    print(f"AUTHOR:    {result.author}")
    print(f"PUBLISHED: {result.published}")
    if result.extra:
        print(f"EXTRA:     {result.extra}")
    if not result.content_complete:
        status = result.extra.get("extraction_status", "partial")
        print(f"STATUS:    {status} — content may be truncated; inference will be skipped.")
    print(f"[ok] {len(result.content)} chars extracted.")

    if extract_only:
        print("-" * 70)
        print(result.content)
        if source_type == "github":
            print("-" * 70)
            print(
                "[i] Raw cleaned README above. Run without --extract-only "
                "(or use --dry-run) for structured repo profile."
            )
        return result

    if not result.content_complete:
        status = result.extra.get("extraction_status", "partial")
        preview = result.extra.get("article_preview_chars")
        detail = f" (preview ~{preview} chars)" if preview else ""
        print("-" * 70)
        print(
            f"[!] Extraction incomplete ({status}{detail}) — skipping reasoning layer."
        )
        print("    Use --extract-only to inspect raw text. Retry or use auth for full article.")
        return result

    print("-" * 70)
    print("[*] Running reasoning layer...")

    from pipeline.claude_layer import reason
    frontmatter = reason(result)

    print(f"TAGS:      {frontmatter['claude-tags']}")
    print(f"USE-CASE:  {frontmatter['use-case']}")
    print(f"SUMMARY:   {frontmatter['summary']}")
    print(f"WIKILINKS: {frontmatter['wikilinks']}")
    if source_type == "github":
        print(f"KIND:      {frontmatter.get('repo-kind', '')}")
        print(f"VERDICT:   {frontmatter.get('adoption-verdict', '')}")

    if dry_run:
        print("-" * 70)
        if frontmatter.get("repo_profile"):
            print("--- REPO PROFILE ---")
            print(frontmatter["repo_profile"])
        print("--- CLAUDE NOTES ---")
        print(frontmatter.get("claude_notes", ""))
        print("-" * 70)
        print("[dry-run] No file written.")
        return result

    from pipeline.md_writer import write
    path = write(result, frontmatter)
    print(f"[ok] Written to: {path}")
    return result


def main() -> int:
    args = sys.argv[1:]
    if not args or args[0].startswith("-"):
        print("Usage: python main.py <url> [--extract-only|--dry-run]", file=sys.stderr)
        return 2

    url = args[0]
    extract_only = "--extract-only" in args
    dry_run = "--dry-run" in args

    run(url, extract_only=extract_only, dry_run=dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
