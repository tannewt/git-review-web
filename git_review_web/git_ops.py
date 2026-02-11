from __future__ import annotations

import subprocess
from pathlib import Path

from .models import IgnoreTarget, Scope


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


def list_untracked_files(repo_root: Path) -> list[str]:
    out = run_git(repo_root, "ls-files", "--others", "--exclude-standard")
    return [line.strip() for line in out.splitlines() if line.strip()]


def add_untracked_file(repo_root: Path, file_path: str) -> None:
    run_git(repo_root, "add", "--", file_path)


def remove_untracked_file(repo_root: Path, file_path: str) -> None:
    run_git(repo_root, "clean", "-f", "--", file_path)


def _append_unique_line(path: Path, line: str) -> None:
    existing = []
    if path.exists():
        existing = path.read_text(encoding="utf-8").splitlines()
    if line in existing:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        if existing and existing[-1] != "":
            f.write("\n")
        f.write(line)
        f.write("\n")


def ignore_untracked_file(repo_root: Path, file_path: str, target: IgnoreTarget = "repo") -> None:
    if target == "local":
        path = repo_root / ".git" / "info" / "exclude"
    else:
        path = repo_root / ".gitignore"
    _append_unique_line(path, file_path)


def _resolve_repo_file(repo_root: Path, file_path: str) -> Path:
    p = (repo_root / file_path).resolve()
    root = repo_root.resolve()
    if p != root and root not in p.parents:
        raise GitError(f"Path escapes repository root: {file_path}")
    return p


def get_untracked_file_content(repo_root: Path, file_path: str, max_bytes: int = 100_000) -> dict:
    path = _resolve_repo_file(repo_root, file_path)
    if not path.exists() or not path.is_file():
        raise GitError(f"Untracked file not found: {file_path}")
    data = path.read_bytes()
    truncated = len(data) > max_bytes
    shown = data[:max_bytes]
    is_binary = b"\x00" in shown
    if not is_binary:
        try:
            text = shown.decode("utf-8")
        except UnicodeDecodeError:
            is_binary = True
            text = ""
    else:
        text = ""
    return {
        "file_path": file_path,
        "is_binary": is_binary,
        "truncated": truncated,
        "size": len(data),
        "content": text,
    }
