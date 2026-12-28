"""Holocron configuration: paths, tag taxonomy, and pipeline settings.

Local dev defaults are used until the iCloud/Obsidian paths are wired up
(Week 3). Override any value with an environment variable of the same name,
e.g. HOLOCRON_VAULT_PATH.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
load_dotenv(PROJECT_ROOT / ".env")

# --- Paths --------------------------------------------------------------

# Where captured .md files are written. In production this is the Obsidian
# vault; in local dev it's the repo's ./vault dir.
OBSIDIAN_VAULT = Path(
    os.environ.get("HOLOCRON_OBSIDIAN_VAULT", str(Path.home() / "ObsidianVault"))
)
LOCAL_VAULT = PROJECT_ROOT / "vault"

VAULT_PATH = Path(
    os.environ.get(
        "HOLOCRON_VAULT_PATH",
        str(LOCAL_VAULT),  # default to local dev until pipeline is proven
    )
)

# Notes land in an inbox subfolder; Dataview queries handle retrieval, so no
# deeper folder hierarchy is needed.
INBOX_SUBDIR = "Holocron/inbox"

# Calibration drafts — review in Obsidian before promoting to inbox.
STAGING_SUBDIR = "Holocron/staging"

# Backlog calibration (800-link CSV migration + prompt tuning).
BACKLOG_DIR = PROJECT_ROOT / "backlog"
BACKLOG_SOURCE_DIR = BACKLOG_DIR / "source"
BACKLOG_SOURCE_CSV = BACKLOG_SOURCE_DIR / "links.csv"
BACKLOG_MANIFEST = BACKLOG_DIR / "manifest.json"
BACKLOG_QA_DIR = BACKLOG_DIR / "qa"
BACKLOG_REPORTS_DIR = BACKLOG_DIR / "reports"

# Mobile -> desktop bridge. iCloud queue used in production; local ./queue for
# dev. The Shortcut writes {timestamp}.json stubs here.
ICLOUD_QUEUE = Path(
    os.environ.get("HOLOCRON_ICLOUD_QUEUE", str(Path.home() / "HolocronQueue"))
)
LOCAL_QUEUE = PROJECT_ROOT / "queue"

QUEUE_PATH = Path(os.environ.get("HOLOCRON_QUEUE_PATH", str(LOCAL_QUEUE)))


# --- Content types ------------------------------------------------------

# Canonical source types the router can emit.
SOURCE_TYPES = (
    "youtube",
    "paper",
    "github",
    "amazon",
    "linkedin",
    "job-description",
    "google-doc",
    "website",
)

# Source types with a working extractor in the pipeline today.
EXTRACTOR_READY = frozenset(
    {"website", "youtube", "github", "paper"}
)


# --- Tag taxonomy -------------------------------------------------------

# Seed use-case categories. Claude classifies each note into one or more.
USE_CASES = (
    "agent-training",
    "build-reference",
    "reading-list",
    "general",
)

# Seed claude-tags vocabulary. Not exhaustive — Claude may introduce new tags,
# but it should prefer these when they fit to keep the vault consistent.
SEED_TAGS = (
    "ai",
    "agents",
    "llm",
    "prompt-engineering",
    "seo",
    "content-strategy",
    "marketing",
    "productivity",
    "software-engineering",
    "python",
    "design",
    "business",
    "research",
)
