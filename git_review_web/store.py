from __future__ import annotations

import json
import re
import uuid
from pathlib import Path

from .git_ops import get_branch_review_root
from .models import Comment, Hunk, Scope, Thread, ThreadBinding, ThreadIdentity, ThreadStatus, utc_now_iso


class ThreadStore:
    def __init__(self, repo_root: Path, branch: str):
        self.repo_root = repo_root
        self.branch = branch
        self.review_root = get_branch_review_root(repo_root, branch)
        self.root = self.review_root / "threads"
        self.root.mkdir(parents=True, exist_ok=True)

    def ensure_root(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def sanitize_file_path(file_path: str) -> str:
        return re.sub(r"[^A-Za-z0-9._-]", "__", file_path)

    def _dir_for(self, scope: Scope, file_path: str) -> Path:
        return self.root / scope / self.sanitize_file_path(file_path)

    def _path_for(self, scope: Scope, file_path: str, thread_id: str) -> Path:
        return self._dir_for(scope, file_path) / f"{thread_id}.json"

    def load_thread(self, scope: Scope, file_path: str, thread_id: str) -> Thread | None:
        p = self._path_for(scope, file_path, thread_id)
        if not p.exists():
            return None
        data = json.loads(p.read_text(encoding="utf-8"))
        return Thread.model_validate(data)

    def save_thread(self, thread: Thread) -> None:
        p = self._path_for(
            thread.binding.scope,
            thread.binding.file_path,
            thread.identity.thread_id,
        )
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(thread.model_dump(mode="json"), indent=2) + "\n", encoding="utf-8")

    def create_thread(self, *, scope: Scope, file_path: str, hunk: Hunk) -> Thread:
        assert hunk.thread_id is not None
        assert hunk.location_key is not None
        thread = Thread(
            identity=ThreadIdentity(thread_id=hunk.thread_id, location_key=hunk.location_key),
            binding=ThreadBinding(
                file_path=file_path,
                scope=scope,
                hunk_fingerprint=hunk.hunk_fingerprint,
                header=hunk.header,
                coords=hunk.coords,
                orphaned=False,
            ),
            status=ThreadStatus(),
            comments=[],
        )
        self.save_thread(thread)
        return thread

    def update_binding_if_exists(self, scope: Scope, file_path: str, hunk: Hunk) -> Thread | None:
        assert hunk.thread_id is not None
        thread = self.load_thread(scope, file_path, hunk.thread_id)
        if thread is None:
            return None
        thread.binding.hunk_fingerprint = hunk.hunk_fingerprint
        thread.binding.header = hunk.header
        thread.binding.coords = hunk.coords
        thread.binding.orphaned = False
        thread.binding.updated_at = utc_now_iso()
        self.save_thread(thread)
        return thread

    def add_comment(self, scope: Scope, file_path: str, hunk: Hunk, body: str, author: str) -> Thread:
        thread = self.load_thread(scope, file_path, hunk.thread_id or "")
        if thread is None:
            thread = self.create_thread(scope=scope, file_path=file_path, hunk=hunk)
        thread.comments.append(
            Comment(
                id=uuid.uuid4().hex[:12],
                body=body,
                author=author,
            )
        )
        thread.binding.updated_at = utc_now_iso()
        self.save_thread(thread)
        return thread

    def patch_thread(
        self,
        scope: Scope,
        file_path: str,
        thread_id: str,
        *,
        resolved: bool | None,
        labels: list[str] | None,
    ) -> Thread:
        thread = self.load_thread(scope, file_path, thread_id)
        if thread is None:
            raise FileNotFoundError(f"Thread not found: {thread_id}")
        if resolved is not None:
            thread.status.resolved = resolved
        if labels is not None:
            thread.status.labels = labels
        thread.binding.updated_at = utc_now_iso()
        self.save_thread(thread)
        return thread

    def patch_comment(
        self,
        scope: Scope,
        file_path: str,
        thread_id: str,
        comment_id: str,
        body: str,
    ) -> Thread:
        thread = self.load_thread(scope, file_path, thread_id)
        if thread is None:
            raise FileNotFoundError(f"Thread not found: {thread_id}")
        for c in thread.comments:
            if c.id == comment_id:
                c.body = body
                c.updated_at = utc_now_iso()
                thread.binding.updated_at = utc_now_iso()
                self.save_thread(thread)
                return thread
        raise FileNotFoundError(f"Comment not found: {comment_id}")

    def delete_comment(self, scope: Scope, file_path: str, thread_id: str, comment_id: str) -> Thread:
        thread = self.load_thread(scope, file_path, thread_id)
        if thread is None:
            raise FileNotFoundError(f"Thread not found: {thread_id}")
        before = len(thread.comments)
        thread.comments = [c for c in thread.comments if c.id != comment_id]
        if len(thread.comments) == before:
            raise FileNotFoundError(f"Comment not found: {comment_id}")
        thread.binding.updated_at = utc_now_iso()
        self.save_thread(thread)
        return thread

    def list_threads_for_file(self, scope: Scope, file_path: str) -> list[Thread]:
        d = self._dir_for(scope, file_path)
        if not d.exists():
            return []
        out: list[Thread] = []
        for p in sorted(d.glob("*.json")):
            data = json.loads(p.read_text(encoding="utf-8"))
            out.append(Thread.model_validate(data))
        return out

    def mark_orphans(self, scope: Scope, file_path: str, alive_thread_ids: set[str]) -> list[Thread]:
        threads = self.list_threads_for_file(scope, file_path)
        out: list[Thread] = []
        for thread in threads:
            is_orphan = thread.identity.thread_id not in alive_thread_ids
            if thread.binding.orphaned != is_orphan:
                thread.binding.orphaned = is_orphan
                thread.binding.updated_at = utc_now_iso()
                self.save_thread(thread)
            out.append(thread)
        return out
