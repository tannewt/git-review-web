from __future__ import annotations

import subprocess
from pathlib import Path

from .models import Scope


class GitError(RuntimeError):
    pass


def run_git(repo_root: Path, *args: str) -> str:
    cmd = ["git", *args]
    proc = subprocess.run(
        cmd,
        cwd=repo_root,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def run_git_input(repo_root: Path, args: list[str], stdin_text: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=repo_root,
        text=True,
        input=stdin_text,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed: {proc.stderr.strip() or proc.stdout.strip()}")
    return proc.stdout


def detect_repo_root(start: Path | None = None) -> Path:
    cwd = start or Path.cwd()
    proc = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=cwd,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise GitError("Not inside a git repository")
    return Path(proc.stdout.strip())


def get_current_branch(repo_root: Path) -> str:
    return run_git(repo_root, "rev-parse", "--abbrev-ref", "HEAD").strip()


def get_base_ref(repo_root: Path) -> str:
    # Intentionally symbolic to preserve identity semantics across rebases.
    _ = repo_root
    return "HEAD"


def list_changed_files(repo_root: Path, scope: Scope) -> list[str]:
    if scope == "staged":
        out = run_git(repo_root, "diff", "--cached", "--name-only")
    else:
        out = run_git(repo_root, "diff", "--name-only")
    return [line.strip() for line in out.splitlines() if line.strip()]


def get_diff_for_file(repo_root: Path, file_path: str, scope: Scope, context_lines: int = 3) -> str:
    base = ["diff", "--no-color", f"-U{context_lines}"]
    if scope == "staged":
        args = [*base, "--cached", "--", file_path]
    else:
        args = [*base, "--", file_path]
    return run_git(repo_root, *args)


def stage_hunk(repo_root: Path, scope: Scope, patch_text: str) -> None:
    if scope == "staged":
        raise GitError("Cannot stage a hunk that is already in staged scope")
    run_git_input(repo_root, ["apply", "--cached", "--unidiff-zero", "-"], patch_text)


def discard_hunk(repo_root: Path, scope: Scope, patch_text: str) -> None:
    if scope == "staged":
        # Remove from index while leaving worktree change.
        run_git_input(repo_root, ["apply", "--cached", "-R", "--unidiff-zero", "-"], patch_text)
    else:
        # Revert from worktree.
        run_git_input(repo_root, ["apply", "-R", "--unidiff-zero", "-"], patch_text)
