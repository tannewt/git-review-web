# git-review-web

Local browser-based Git diff reviewer with deterministic per-hunk threaded comments.

The UI shows all changed files for the selected scope (`unstaged`, `staged`, or `branch vs main`), supports per-hunk stage/discard actions for working-tree scopes, uses bundled CodeMirror 6 for diff viewing and in-place hunk editing (unstaged/staged), and always displays untracked file content with add/remove/ignore actions (repo `.gitignore` or local `.git/info/exclude`).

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

Thread data is stored under the primary repo root (shared across worktrees), with a branch subfolder:

```text
<primary-repo-root>/.review/branches/<branch_sanitized>/threads/<scope>/<file_sanitized>/<thread_id>.json
```

Pi per-thread sessions are stored in:

```text
<primary-repo-root>/.review/branches/<branch_sanitized>/pi_sessions/<scope>/<file_sanitized>/<thread_id>.jsonl
```

And an index log is appended to:

```text
<primary-repo-root>/.review/branches/<branch_sanitized>/pi_sessions/index.jsonl
```

If pi export succeeds, a readable HTML export is written to:

```text
<primary-repo-root>/.review/branches/<branch_sanitized>/pi_sessions/<scope>/<file_sanitized>/<thread_id>.html
```

Overall change intent should be written to:

```text
<primary-repo-root>/.review/branches/<branch_sanitized>/intent.md
```

(`.review/intent.md` API inputs are resolved to that branch-specific location.)

The UI now supports:

- Sending hunk feedback from the comment box directly to **pi** (pi replies are added as `pi` comments in that thread)
- Thread metadata includes links to pi artifacts (`session` JSONL and `html` export) served through authenticated app endpoints
- **Commit from intent** (runs `git commit -F` on the branch-specific `.review/intent.md` location)
