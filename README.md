# Holocron

> **What this is:** A pipeline that turns a shared link into a tagged markdown note · **Created:** 2026-12-28 · **Status:** portfolio extract

This is a copy prepared for a portfolio. It is disconnected from live systems and ships with blank or placeholder config.

## Problem

Saved links pile up across apps and are never found again.

## Architecture

```
URL -> router (classify) -> extractor (per source type) -> model (summary, tags, wikilinks) -> markdown writer
```

- `extractors/`: article, YouTube (captions as the transcript), GitHub, paper
- `pipeline/`: router, reasoning layer, prompts, markdown writer, backlog calibration
- `main.py`: command-line entry point
- `config.py`: paths and tag taxonomy

The reasoning layer uses an OpenAI-compatible client (NVIDIA NIM by default). Incomplete extractions skip the model step instead of summarizing partial text.

## What it proves

A working ingestion design with per-source extraction, fallbacks, and prompts kept in files so they can be tuned without code changes.

## What it does not claim

- The phone shortcut and folder watcher that feed it are not in this repo.
- Semantic search is not part of this code.
- There are no extractors for social posts. Logged-in scrapers in the private original are not included.
- It does not transcribe audio. YouTube transcripts come from the video's captions.
- No tests in this extract.

## Status

Personal tool, last changed July 2026 in the original.

## Run locally

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python main.py "https://github.com/owner/repo" --extract-only
```
