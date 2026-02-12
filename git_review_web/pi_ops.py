from __future__ import annotations

import json
import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .git_ops import get_branch_review_root
from .models import Hunk, Scope
from .store import ThreadStore

logger = logging.getLogger(__name__)


class PiError(RuntimeError):
    pass


@dataclass
class PiPromptResult:
    output: str
    session_file: str
    export_file: str | None = None


class PiSessionStore:
    def __init__(self, repo_root: Path, branch: str):
        self.repo_root = repo_root
        self.branch = branch
        self.review_root = get_branch_review_root(repo_root, branch)
        self.root = self.review_root / "pi_sessions"
        self.root.mkdir(parents=True, exist_ok=True)

    def session_file(self, scope: Scope, file_path: str, thread_id: str) -> Path:
        safe = ThreadStore.sanitize_file_path(file_path)
        d = self.root / scope / safe
        d.mkdir(parents=True, exist_ok=True)
        return d / f"{thread_id}.jsonl"

    def export_file(self, scope: Scope, file_path: str, thread_id: str) -> Path:
        safe = ThreadStore.sanitize_file_path(file_path)
        d = self.root / scope / safe
        d.mkdir(parents=True, exist_ok=True)
        return d / f"{thread_id}.html"

    def append_log(self, *, session_file: Path, scope: Scope, file_path: str, thread_id: str, export_file: Path | None) -> None:
        log_path = self.root / "index.jsonl"
        entry = {
            "scope": scope,
            "file_path": file_path,
            "thread_id": thread_id,
            "session_file": str(session_file),
            "export_file": str(export_file) if export_file else None,
        }
        with log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")


def format_hunk_lines(hunk: Hunk) -> str:
    rows = []
    for line in hunk.lines:
        prefix = " "
        if line.type == "add":
            prefix = "+"
        elif line.type == "remove":
            prefix = "-"
        rows.append(f"{prefix}{line.text}")
    return "\n".join(rows)


def build_thread_prompt(
    *,
    repo_root: Path,
    scope: Scope,
    file_path: str,
    thread_id: str,
    hunk: Hunk,
    comments: list[str],
    user_prompt: str,
    review_intent: str | None,
    git_pending_message: str | None,
) -> str:
    comment_text = "\n".join(f"- {c}" for c in comments) if comments else "(none)"
    return "\n\n".join(
        [
            "You are helping with a code review for a single git diff hunk.",
            "Constraints:\n- Keep changes scoped to this file unless explicitly asked.\n- If you use write/edit/bash, explain what you changed and why.\n- Return a concise answer suitable for a thread comment.",
            f"Repo root: {repo_root}",
            f"Scope: {scope}",
            f"File: {file_path}",
            f"Thread ID: {thread_id}",
            f"Hunk header: {hunk.header}",
            f"Hunk diff:\n```diff\n{format_hunk_lines(hunk)}\n```",
            f"Current thread comments:\n{comment_text}",
            f"Overall intent from .review/intent.md:\n{review_intent or '(missing)'}",
            f"Git pending commit message hint:\n{git_pending_message or '(none)'}",
            f"User request:\n{user_prompt}",
        ]
    )


def run_pi_prompt(
    *,
    repo_root: Path,
    prompt: str,
    session_file: Path,
    export_file: Path | None,
) -> PiPromptResult:
    cmd = [
        "pi",
        "-p",
        "--session",
        str(session_file),
        "--tools",
        "read,bash,edit,write",
        prompt,
    ]
    proc = subprocess.run(
        cmd,
        cwd=repo_root,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise PiError(proc.stderr.strip() or proc.stdout.strip() or "pi prompt failed")

    if export_file is not None:
        export_cmd = ["pi", "--export", str(session_file), str(export_file)]
        export_proc = subprocess.run(
            export_cmd,
            cwd=repo_root,
            text=True,
            capture_output=True,
            check=False,
        )
        if export_proc.returncode != 0:
            logger.warning("pi export failed for %s: %s", session_file, export_proc.stderr.strip())
            export_file = None

    return PiPromptResult(output=proc.stdout.strip(), session_file=str(session_file), export_file=str(export_file) if export_file else None)
