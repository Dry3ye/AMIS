---
title: ATOS Repository Structure
purpose: Define the ATOS monorepo layout.
category: Architecture
tags: [architecture, repository]
created: 2026-08-06
status: active
---

# ATOS Repository Structure

## Layout

```
ATOS/
├── backend/            # Python/FastAPI app (package: atos)
├── frontend/           # React app (Vite + TS), built to dist/ served by FastAPI
├── data/               # SQLite + historical data (gitignored)
├── prompts/            # Prompt Library
├── scripts/            # setup.bat, run_prod.bat, etc.
├── docs/               # Mirrors Obsidian knowledge
└── tests/              # Cross-package integration tests
```

## Deployment (Option A)

Single process: `uvicorn atos.main:app` serves API + built React static files. MT5 + LM Studio native on host. No Docker.

## References

- [[ATOS-Beta-Test-Plan]]