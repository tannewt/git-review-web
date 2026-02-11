# git-review-web

Local browser-based Git diff reviewer with deterministic per-hunk threaded comments.

The UI shows all changed files for the selected scope, supports per-hunk stage/discard actions, and can view/add/remove/ignore untracked files (repo `.gitignore` or local `.git/info/exclude`).

## Install

```bash
python -m pip install -e .
```

## Run

```bash
git-review-web
# or
python -m git_review_web
```

Options:

- `--port <port>`: bind fixed port
- `--no-browser`: do not auto-open browser

The app binds to `127.0.0.1` and uses a random session token for mutating API calls.

Thread data is stored in:

```text
.review/threads/<scope>/<file_sanitized>/<thread_id>.json
```
