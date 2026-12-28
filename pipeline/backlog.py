"""Backlog calibration: CSV import, manifest ledger, router breakdown.

Incremental tooling — gather facts from the 800-link CSV before building
the full phased pipeline. Run import first; use the breakdown report to
prioritize extractors and prompt tuning.

Usage:
    python -m pipeline.backlog import     # CSV → manifest.json + report
    python -m pipeline.backlog stats      # print manifest summary
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import config
from pipeline.router import classify

MANIFEST_VERSION = 1

# CSV column aliases (lowercase header → canonical field)
_URL_COLUMNS = ("url", "link", "href", "uri")
_ID_COLUMNS = ("id", "raindrop_id")
_CREATED_COLUMNS = ("created", "created_at", "date", "saved_at")
_TITLE_COLUMNS = ("title", "name")
_TAGS_COLUMNS = ("tags", "tag")
_FOLDER_COLUMNS = ("folder", "collection")
_NOTES_COLUMNS = ("notes", "note", "description", "excerpt")


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def _normalize_url(url: str) -> str:
    url = url.strip()
    if not url:
        return ""
    parsed = urlparse(url)
    if not parsed.scheme:
        url = f"https://{url}"
    return url


def _pick(row: dict[str, str], aliases: tuple[str, ...]) -> str:
    for key in aliases:
        if key in row and row[key].strip():
            return row[key].strip()
    return ""


def _parse_tags(raw: str) -> list[str]:
    if not raw.strip():
        return []
    # Raindrop-style comma-separated or semicolon-separated
    sep = ";" if ";" in raw and "," not in raw else ","
    return [t.strip() for t in raw.split(sep) if t.strip()]


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError(f"No headers found in {path}")
        headers = [h.strip().lower() for h in reader.fieldnames]
        rows: list[dict[str, str]] = []
        for raw in reader:
            row = {k.strip().lower(): (v or "").strip() for k, v in raw.items()}
            rows.append(row)
        return headers, rows


def _url_column(headers: list[str]) -> str:
    for col in _URL_COLUMNS:
        if col in headers:
            return col
    raise ValueError(
        f"CSV must have a URL column ({', '.join(_URL_COLUMNS)}). Found: {headers}"
    )


_READY_SOURCES = config.EXTRACTOR_READY


def _entry_host(url: str) -> str:
    netloc = urlparse(url).netloc.lower()
    return netloc[4:] if netloc.startswith("www.") else netloc


def _host_matches(host: str, pattern: str) -> bool:
    return host == pattern or host.endswith(f".{pattern}")


def _classification_flag(url: str, source_type: str) -> str:
    """Heuristic flags for manual review — empty string if nothing suspicious."""
    host = _entry_host(url)
    url_lower = url.lower()
    path = urlparse(url).path.lower()

    checks = [
        (("github.com",), "github"),
        (("youtube.com", "youtu.be", "m.youtube.com"), "youtube"),
        (("arxiv.org", "export.arxiv.org"), "paper"),
        (("a.co",), "amazon"),
        (("docs.google.com",), "google-doc"),
        (("linkedin.com",), "linkedin"),
    ]
    for hosts, expected in checks:
        if not any(_host_matches(host, h) for h in hosts):
            continue
        # LinkedIn jobs are job-description, not linkedin
        if expected == "linkedin" and path.startswith("/jobs"):
            expected = "job-description"
        if source_type != expected:
            return f"host suggests {expected}, got {source_type}"

    if source_type == "github" and ("/blob/" in url_lower or "/tree/" in url_lower):
        return "github file/tree path — classified as repo"

    return ""


def export_classifications(
    manifest_path: Path | None = None,
    out_path: Path | None = None,
) -> Path:
    """Write manifest classifications to a review CSV."""
    manifest_path = manifest_path or config.BACKLOG_MANIFEST
    out_path = out_path or (config.BACKLOG_REPORTS_DIR / "classifications.csv")

    if not manifest_path.exists():
        raise FileNotFoundError(
            f"No manifest at {manifest_path}. Run: python -m pipeline.backlog import"
        )

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = manifest["entries"]

    fieldnames = [
        "id",
        "url",
        "host",
        "source_type",
        "extractor_ready",
        "review_flag",
        "csv_created",
        "status",
        "review_ok",
        "review_notes",
    ]

    config.BACKLOG_REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for e in sorted(entries, key=lambda x: (x["source_type"], x["url"])):
            source = e["source_type"]
            writer.writerow(
                {
                    "id": e["id"],
                    "url": e["url"],
                    "host": _entry_host(e["url"]),
                    "source_type": source,
                    "extractor_ready": "yes" if source in _READY_SOURCES else "no",
                    "review_flag": _classification_flag(e["url"], source),
                    "csv_created": e.get("csv_created", ""),
                    "status": e.get("status", ""),
                    "review_ok": "",
                    "review_notes": "",
                }
            )

    return out_path


def import_csv(
    csv_path: Path | None = None,
    manifest_path: Path | None = None,
) -> dict:
    """Import links.csv into manifest.json and write router breakdown report.

    Returns the manifest dict.
    """
    csv_path = csv_path or config.BACKLOG_SOURCE_CSV
    manifest_path = manifest_path or config.BACKLOG_MANIFEST

    if not csv_path.exists():
        raise FileNotFoundError(
            f"CSV not found: {csv_path}\n"
            f"Copy your export to backlog/source/links.csv"
        )

    headers, rows = _read_csv(csv_path)
    url_col = _url_column(headers)

    seen_urls: dict[str, str] = {}  # normalized url → first entry id
    entries: list[dict] = []
    skipped = 0
    duplicates = 0

    for i, row in enumerate(rows, start=1):
        url = _normalize_url(row.get(url_col, ""))
        if not url or not urlparse(url).netloc:
            skipped += 1
            continue

        if url in seen_urls:
            duplicates += 1
            continue

        entry_id = _pick(row, _ID_COLUMNS) or f"{i:06d}"
        source_type = classify(url)
        seen_urls[url] = entry_id

        entries.append(
            {
                "id": entry_id,
                "url": url,
                "source_type": source_type,
                "content_subtype": None,
                "status": "identified",
                "phase": "identify",
                "csv_id": _pick(row, _ID_COLUMNS),
                "csv_created": _pick(row, _CREATED_COLUMNS),
                "csv_title": _pick(row, _TITLE_COLUMNS),
                "csv_tags": _parse_tags(_pick(row, _TAGS_COLUMNS)),
                "csv_folder": _pick(row, _FOLDER_COLUMNS),
                "csv_notes": _pick(row, _NOTES_COLUMNS),
                "intent": "",
                "project": "",
                "user_tags": _parse_tags(_pick(row, _TAGS_COLUMNS)),
                "claude_tags": [],
                "use_case": [],
                "summary": "",
                "error": None,
                "reviewed": False,
                "raw_md_path": None,
                "processed_md_path": None,
                "identified_at": _utc_now(),
                "processed_at": None,
            }
        )

    by_source = Counter(e["source_type"] for e in entries)
    by_status = Counter(e["status"] for e in entries)

    manifest = {
        "version": MANIFEST_VERSION,
        "source_csv": str(csv_path.relative_to(config.PROJECT_ROOT)),
        "imported_at": _utc_now(),
        "stats": {
            "csv_rows": len(rows),
            "imported": len(entries),
            "skipped": skipped,
            "duplicates": duplicates,
            "by_source_type": dict(sorted(by_source.items())),
            "by_status": dict(sorted(by_status.items())),
        },
        "entries": entries,
    }

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    _write_breakdown_report(manifest)
    return manifest


def _write_breakdown_report(manifest: dict) -> None:
    config.BACKLOG_REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    stats = manifest["stats"]
    by_source = stats["by_source_type"]
    total = stats["imported"] or 1

    # JSON (machine-readable)
    breakdown = {
        "generated_at": _utc_now(),
        "imported_at": manifest["imported_at"],
        "stats": stats,
        "extractor_ready": {
            k: k in config.EXTRACTOR_READY for k in by_source
        },
        "pct_by_source": {
            k: round(v / total * 100, 1) for k, v in by_source.items()
        },
    }
    json_path = config.BACKLOG_REPORTS_DIR / "router-breakdown.json"
    json_path.write_text(
        json.dumps(breakdown, indent=2) + "\n",
        encoding="utf-8",
    )

    # Markdown (human-readable)
    lines = [
        "# Router breakdown",
        "",
        f"Generated: {breakdown['generated_at']}",
        f"Imported: {stats['imported']} unique URLs from {stats['csv_rows']} CSV rows",
        f"Skipped (empty/invalid): {stats['skipped']}",
        f"Duplicates dropped: {stats['duplicates']}",
        "",
        "## By source type",
        "",
        "| Source | Count | % | Extractor ready |",
        "|--------|------:|--:|:----------------|",
    ]

    ready_map = breakdown["extractor_ready"]
    for source, count in sorted(by_source.items(), key=lambda x: -x[1]):
        pct = breakdown["pct_by_source"][source]
        ready = "yes" if ready_map.get(source) else "**no — build later**"
        lines.append(f"| {source} | {count} | {pct}% | {ready} |")

    blocked = sum(c for s, c in by_source.items() if not ready_map.get(s))
    lines += [
        "",
        "## Implications",
        "",
        f"- **Ready now:** {total - blocked} URLs ({round((total - blocked) / total * 100, 1)}%)",
        f"- **Blocked (no extractor):** {blocked} URLs ({round(blocked / total * 100, 1)}%)",
        "- Next: calibrate `pipeline/prompts/understand/` on small batches per ready source type",
        "- Phase scaffold (identify → extract → understand) comes after we validate breakdown",
        "",
    ]

    md_path = config.BACKLOG_REPORTS_DIR / "router-breakdown.md"
    md_path.write_text("\n".join(lines), encoding="utf-8")


def print_stats(manifest_path: Path | None = None) -> None:
    manifest_path = manifest_path or config.BACKLOG_MANIFEST
    if not manifest_path.exists():
        print(f"[!] No manifest at {manifest_path}. Run: python -m pipeline.backlog import")
        return

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    stats = manifest["stats"]
    print(f"Manifest: {manifest_path}")
    print(f"Imported: {stats['imported']} URLs ({manifest['imported_at']})")
    print(f"CSV rows: {stats['csv_rows']} | skipped: {stats['skipped']} | dupes: {stats['duplicates']}")
    print("\nBy source type:")
    for source, count in sorted(
        stats["by_source_type"].items(), key=lambda x: -x[1]
    ):
        print(f"  {source:12} {count:4}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Holocron backlog calibration")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("import", help="Import links.csv → manifest.json + router report")
    sub.add_parser("stats", help="Print manifest summary")
    sub.add_parser("export", help="Export classifications CSV for manual review")

    args = parser.parse_args(argv)

    if args.command == "import":
        manifest = import_csv()
        stats = manifest["stats"]
        print(f"[ok] Imported {stats['imported']} URLs into {config.BACKLOG_MANIFEST}")
        print(f"     Skipped: {stats['skipped']} | Duplicates: {stats['duplicates']}")
        print("\nBy source type:")
        for source, count in sorted(
            stats["by_source_type"].items(), key=lambda x: -x[1]
        ):
            print(f"  {source:12} {count:4}")
        print(f"\n[ok] Report: {config.BACKLOG_REPORTS_DIR / 'router-breakdown.md'}")
        return 0

    if args.command == "stats":
        print_stats()
        return 0

    if args.command == "export":
        path = export_classifications()
        with path.open(encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
        flagged = sum(1 for row in rows if row.get("review_flag"))
        print(f"[ok] Wrote {path}")
        print(f"     {len(rows)} rows | {flagged} flagged for review")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
