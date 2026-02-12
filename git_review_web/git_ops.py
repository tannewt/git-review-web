from __future__ import annotations

import re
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


def sanitize_branch_name(branch: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "__", branch)


def get_primary_repo_root(repo_root: Path) -> Path:
    common_dir = run_git(repo_root, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    common_path = Path(common_dir).resolve()
    if common_path.name == ".git":
        return common_path.parent
    return repo_root.resolve()


def get_branch_review_root(repo_root: Path, branch: str) -> Path:
    return get_primary_repo_root(repo_root) / ".review" / "branches" / sanitize_branch_name(branch)


def get_base_ref(repo_root: Path) -> str:
    # Intentionally symbolic to preserve identity semantics across rebases.
    _ = repo_root
    return "HEAD"


def _ref_exists(repo_root: Path, ref: str) -> bool:
    proc = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", ref],
        cwd=repo_root,
        text=True,
        capture_output=True,
        check=False,
    )
    return proc.returncode == 0


def get_main_ref(repo_root: Path) -> str:
    for ref in ("main", "origin/main", "master", "origin/master"):
        if _ref_exists(repo_root, ref):
            return ref
    raise GitError("Could not find main branch ref (tried: main, origin/main, master, origin/master)")


def list_changed_files(repo_root: Path, scope: Scope) -> list[str]:
    if scope == "staged":
        out = run_git(repo_root, "diff", "--cached", "--name-only")
    elif scope == "branch":
        main_ref = get_main_ref(repo_root)
        out = run_git(repo_root, "diff", "--name-only", f"{main_ref}...HEAD")
    else:
        out = run_git(repo_root, "diff", "--name-only")
    return [line.strip() for line in out.splitlines() if line.strip()]


def get_diff_for_file(repo_root: Path, file_path: str, scope: Scope, context_lines: int = 3) -> str:
    base = ["diff", "--no-color", f"-U{context_lines}"]
    if scope == "staged":
        args = [*base, "--cached", "--", file_path]
    elif scope == "branch":
        main_ref = get_main_ref(repo_root)
        args = [*base, f"{main_ref}...HEAD", "--", file_path]
    else:
        args = [*base, "--", file_path]
    return run_git(repo_root, *args)


def stage_hunk(repo_root: Path, scope: Scope, patch_text: str) -> None:
    if scope == "staged":
        raise GitError("Cannot stage a hunk that is already in staged scope")
    if scope == "branch":
        raise GitError("Cannot stage hunks in branch scope")
    run_git_input(repo_root, ["apply", "--cached", "--unidiff-zero", "-"], patch_text)


def discard_hunk(repo_root: Path, scope: Scope, patch_text: str) -> None:
    if scope == "branch":
        raise GitError("Cannot discard hunks in branch scope")
    if scope == "staged":
        # Remove from index while leaving worktree change.
        run_git_input(repo_root, ["apply", "--cached", "-R", "--unidiff-zero", "-"], patch_text)
    else:
        # Revert from worktree.
        run_git_input(repo_root, ["apply", "-R", "--unidiff-zero", "-"], patch_text)


def edit_hunk(repo_root: Path, scope: Scope, patch_text: str) -> None:
    if scope == "branch":
        raise GitError("Cannot edit hunks in branch scope")
    if scope == "staged":
        run_git_input(repo_root, ["apply", "--cached", "--unidiff-zero", "--recount", "-"], patch_text)
    else:
        run_git_input(repo_root, ["apply", "--unidiff-zero", "--recount", "-"], patch_text)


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


def read_review_intent(repo_root: Path, branch: str, file_path: str = ".review/intent.md") -> str | None:
    path = _resolve_repo_or_review_file(repo_root, branch, file_path)
    if not path.exists() or not path.is_file():
        return None
    text = path.read_text(encoding="utf-8").strip()
    return text or None


def read_git_pending_message(repo_root: Path) -> str | None:
    candidates = [
        repo_root / ".git" / "MERGE_MSG",
        repo_root / ".git" / "SQUASH_MSG",
        repo_root / ".git" / "rebase-merge" / "message",
        repo_root / ".git" / "rebase-apply" / "message",
        repo_root / ".git" / "COMMIT_EDITMSG",
    ]
    for p in candidates:
        if p.exists() and p.is_file():
            text = p.read_text(encoding="utf-8").strip()
            if text:
                return text
    return None


def commit_from_review_intent(repo_root: Path, branch: str, file_path: str = ".review/intent.md") -> str:
    path = _resolve_repo_or_review_file(repo_root, branch, file_path)
    if not path.exists() or not path.is_file():
        raise GitError(f"Intent file not found: {file_path}")
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise GitError(f"Intent file is empty: {file_path}")
    return run_git(repo_root, "commit", "-F", str(path))


def _resolve_repo_or_review_file(repo_root: Path, branch: str, file_path: str) -> Path:
    if file_path == ".review" or file_path.startswith(".review/"):
        review_root = get_branch_review_root(repo_root, branch).resolve()
        rel = Path(file_path).parts[1:]
        p = (review_root / Path(*rel)).resolve()
        if p != review_root and review_root not in p.parents:
            raise GitError(f"Path escapes branch review root: {file_path}")
        return p

    return _resolve_repo_file(repo_root, file_path)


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
