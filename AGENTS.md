# AGENTS.md

Guidance for coding agents modifying this repository.

## Project purpose

`git-review-web` is a local browser-based Git diff reviewer with:

- deterministic per-hunk thread IDs
- on-disk JSON thread persistence
- hunk reattachment across diff drift
- optional hunk actions (stage/discard)
- untracked file actions (view/add/remove/ignore)
  - ignore target supports `repo` (`.gitignore`) and `local` (`.git/info/exclude`)

Run locally via `python -m git_review_web`.

## High-level architecture

- `git_review_web/__main__.py` — CLI entrypoint, port selection, browser launch, uvicorn startup
- `git_review_web/server.py` — FastAPI app, API endpoints, session-token enforcement
- `git_review_web/git_ops.py` — all Git subprocess interactions
- `git_review_web/diff_parse.py` — parse unified diff hunks/lines; render patch for single hunk
- `git_review_web/identity.py` — location key + deterministic `thread_id`
- `git_review_web/store.py` — read/write thread JSON in branch-scoped review storage
- `git_review_web/models.py` — Pydantic models for API/data
- `git_review_web/static/*` — no-build frontend (`index.html`, `app.js`, `styles.css`)

## Core invariants (do not break)

1. **Thread identity is stable** and derived from location key, not hunk text.
2. **Binding is mutable** (`hunk_fingerprint`, coords, header) and updated as diffs change.
3. Thread files live at:
   `<primary-repo-root>/.review/branches/<branch_sanitized>/threads/<scope>/<file_sanitized>/<thread_id>.json`
4. Mutating endpoints require `X-Session-Token`.
5. Server binds to `127.0.0.1` only.

## Current API surface

- `GET /api/meta`
- `GET /api/files?scope=...`
- `GET /api/diff?scope=...&file=...`
- `GET /api/diffs?scope=...` (all files)
- `GET /api/untracked`
- `GET /api/untracked/content?file_path=...`
- `GET /api/threads?scope=...&file=...`
- `PATCH /api/thread/{thread_id}`
- `PATCH /api/thread/{thread_id}/comment/{comment_id}`
- `DELETE /api/thread/{thread_id}/comment/{comment_id}`
- `POST /api/hunk/{thread_id}/stage`
- `POST /api/hunk/{thread_id}/discard`
- `POST /api/untracked/add`
- `POST /api/untracked/remove`
- `POST /api/untracked/ignore` (body includes `target: repo|local`)

## Development workflow

1. Install deps:
   - `python -m pip install -e .`
2. Run app:
   - `python -m git_review_web`
3. Quick syntax check:
   - `python -m compileall git_review_web`

## Modification guidelines

- Keep frontend no-build and dependency-light.
- Keep thread JSON human/LLM-friendly (stable shape, readable fields).
- Prefer additive API changes; avoid breaking existing endpoints.
- If changing thread identity logic, document migration implications clearly.
- For hunk actions, keep semantics explicit:
  - unstaged discard = revert worktree hunk
  - staged discard = unstage hunk

## Change intent file

- Overall change intent lives in `<primary-repo-root>/.review/branches/<branch_sanitized>/intent.md`.
- Treat that branch-scoped intent file as the canonical user-authored summary of current work when preparing prompts for review helpers.
- Commits may be created from this file via the API endpoint (default logical path input remains `.review/intent.md`).

## Safety notes

- Hunk patch application can fail due to context drift; return actionable errors.
- Avoid destructive repo-wide operations; actions should be scoped to a selected hunk.
- Never store secrets in repo files.
