# GitHub addendum

Source is a GitHub repository: API metadata (stars, language, topics, description)
plus README text (HTML/badges already stripped). Treat as a **tool/library reference**,
not a narrative article.

Return the standard JSON fields **plus** these GitHub-specific fields:

{
  "repo_kind": "library | cli | template | demo | app | framework | monorepo | other",
  "adoption_verdict": "adopt | evaluate | bookmark | skip",
  "problem_solved": "1-3 sentences — what problem this solves for a builder using AI agents, automation, or personal tooling",
  "key_commands": ["command or integration step", "..."],
  "repo_profile": "markdown string — see structure below"
}

## Field rules

- **use_case**: almost always `build-reference`; add `agent-training` when the repo
  documents patterns, skills, or workflows worth giving agents.
- **summary**: what the repo is and why it might matter — not a README paraphrase.
- **repo_kind**: pick the best single label; use `other` only when none fit.
- **adoption_verdict**:
  - `adopt` — clear fit, mature enough to integrate now
  - `evaluate` — promising but needs a spike, docs review, or dependency check
  - `bookmark` — interesting reference, not installing soon
  - `skip` — redundant, unmaintained, or poor fit
- **problem_solved**: answer "What problem does this solve for me?" from a builder's
  perspective. Be specific; say "unknown" only if README/metadata give nothing usable.
- **key_commands**: 0-6 concrete install commands, CLI invocations, env vars, API
  endpoints, or integration hooks. Empty array if none are documented.
- **claude_notes**: 3-6 bullets for gotchas, alternatives, prerequisites, or
  non-obvious details not covered in repo_profile.
- **repo_profile**: the main note body. Use exactly these H2 sections in order
  (omit a section only if truly no signal):

## What problem does this solve?

## What is it?

One short paragraph: repo_kind, primary language/stack, and core capability.

## Key commands & integration

Markdown bullet list from key_commands, expanded with brief context where helpful.

## Adoption verdict

State the verdict (`adopt`, `evaluate`, `bookmark`, or `skip`) in bold and 2-4
sentences on why — maintenance signals, overlap with tools you likely already use,
and effort to integrate.

Ignore README badge HTML, sponsor banners, and star-count flexing unless relevant
to maintenance assessment.
