"""Reasoning layer: ExtractResult → structured frontmatter dict + Claude Notes.

Provider: NVIDIA NIM (OpenAI-compatible endpoint, DeepSeek V4 Pro).
To swap providers, change _BASE_URL, _MODEL, and _API_KEY_ENV — nothing else.
"""

import json
import os
from datetime import datetime, timezone

from openai import OpenAI

import config
from extractors.base import ExtractResult

# ---------------------------------------------------------------------------
# Provider config
# ---------------------------------------------------------------------------
_BASE_URL = "https://integrate.api.nvidia.com/v1"
_MODEL = "deepseek-ai/deepseek-v4-pro"
_API_KEY_ENV = "NVIDIA_API_KEY"

# First 24K chars sent to the model (~6K tokens). Enough for any content type;
# avoids bloating the call on long YouTube transcripts.
CONTENT_LIMIT = 24_000

from pipeline.prompts import load_system_prompt
def _user_message(
    result: ExtractResult,
    intent: str,
    project: str,
    user_tags: list[str],
) -> str:
    lines = [
        f"URL: {result.url}",
        f"Type: {result.type}",
    ]
    if result.title:
        lines.append(f"Title: {result.title}")
    if result.author:
        lines.append(f"Author: {result.author}")
    if result.published:
        lines.append(f"Published: {result.published}")
    if intent:
        lines.append(f"User intent: {intent}")
    if project:
        lines.append(f"Project: {project}")
    if user_tags:
        lines.append(f"User tags: {', '.join(user_tags)}")
    for k, v in result.extra.items():
        if k != "extractor":
            lines.append(f"{k}: {v}")

    content = result.content[:CONTENT_LIMIT]
    if len(result.content) > CONTENT_LIMIT:
        content += "\n\n[... content truncated ...]"

    lines += ["", "--- CONTENT ---", content]
    return "\n".join(lines)


def _parse_json(raw: str) -> dict:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        inner = lines[1:-1] if lines[-1].strip() == "```" else lines[1:]
        text = "\n".join(inner).strip()
        if text.startswith("json"):
            text = text[4:].strip()
    return json.loads(text)


def reason(
    result: ExtractResult,
    intent: str = "",
    project: str = "",
    user_tags: list[str] | None = None,
) -> dict:
    """Run the reasoning model on an ExtractResult.

    Returns a complete frontmatter dict (all fields), with 'claude_notes'
    included as a key (rendered as a body section by md_writer, not YAML).

    Raises EnvironmentError if the API key env var is missing.
    Raises json.JSONDecodeError if the model returns unparseable output.
    """
    user_tags = user_tags or []

    api_key = os.environ.get(_API_KEY_ENV)
    if not api_key:
        raise EnvironmentError(
            f"{_API_KEY_ENV} is not set. Run via "
            "your environment or .env ("
            "`your .env file --nvidia-only`)."
        )

    client = OpenAI(base_url=_BASE_URL, api_key=api_key)

    response = client.chat.completions.create(
        model=_MODEL,
        messages=[
            {"role": "system", "content": load_system_prompt(result.type)},
            {"role": "user", "content": _user_message(result, intent, project, user_tags)},
        ],
        temperature=0.4,
        top_p=0.95,
        max_tokens=2048,
        extra_body={"chat_template_kwargs": {"thinking": False}},
    )

    raw = response.choices[0].message.content
    model_out = _parse_json(raw)

    captured = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    frontmatter = {
        "title": model_out.get("title") or result.title or result.url,
        "source": result.url,
        "type": result.type,
        "captured": captured,
        "intent": intent,
        "project": project,
        "user-tags": user_tags,
        "claude-tags": model_out.get("claude_tags", []),
        "use-case": model_out.get("use_case", ["general"]),
        "summary": model_out.get("summary", ""),
        "wikilinks": model_out.get("wikilinks", []),
        "status": "processed",
        "claude_notes": model_out.get("claude_notes", ""),
    }

    if result.type == "github":
        if result.extra.get("repo"):
            frontmatter["repo"] = result.extra["repo"]
        if result.extra.get("stars") is not None:
            frontmatter["stars"] = result.extra["stars"]
        if result.extra.get("language"):
            frontmatter["language"] = result.extra["language"]
        if model_out.get("repo_kind"):
            frontmatter["repo-kind"] = model_out["repo_kind"]
        if model_out.get("adoption_verdict"):
            frontmatter["adoption-verdict"] = model_out["adoption_verdict"]
        if model_out.get("problem_solved"):
            frontmatter["problem-solved"] = model_out["problem_solved"]
        if model_out.get("key_commands"):
            frontmatter["key-commands"] = model_out["key_commands"]
        if model_out.get("repo_profile"):
            frontmatter["repo_profile"] = model_out["repo_profile"]

    return frontmatter
