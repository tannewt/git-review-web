from __future__ import annotations

import secrets
from pathlib import Path
from typing import Callable

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .diff_parse import parse_unified_diff, render_hunk_patch
from .git_ops import (
    GitError,
    add_untracked_file,
    detect_repo_root,
    discard_hunk,
    get_base_ref,
    get_current_branch,
    get_diff_for_file,
    ignore_untracked_file,
    list_changed_files,
    list_untracked_files,
    remove_untracked_file,
    stage_hunk,
    get_untracked_file_content,
)
from .identity import assign_thread_ids
from .models import (
    AddCommentRequest,
    HunkActionRequest,
    IgnoreUntrackedFileRequest,
    MetaResponse,
    PatchCommentRequest,
    PatchThreadRequest,
    Scope,
    UntrackedFileRequest,
)
from .store import ThreadStore


class AppState:
    def __init__(self, repo_root: Path, token: str, on_exit: Callable[[], None] | None = None):
        self.repo_root = repo_root
        self.branch = get_current_branch(repo_root)
        self.base_ref = get_base_ref(repo_root)
        self.token = token
        self.store = ThreadStore(repo_root)
        self.on_exit = on_exit


def create_app(
    repo_root: Path | None = None,
    token: str | None = None,
    on_exit: Callable[[], None] | None = None,
) -> FastAPI:
    rr = repo_root or detect_repo_root()
    state = AppState(repo_root=rr, token=token or secrets.token_urlsafe(24), on_exit=on_exit)

    app = FastAPI(title="git-review-web")
    app.state.app_state = state

    static_dir = Path(__file__).resolve().parent / "static"
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    def require_token(x_session_token: str | None = Header(default=None)) -> None:
        if x_session_token != state.token:
            raise HTTPException(status_code=403, detail="Invalid session token")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(static_dir / "index.html")

    @app.get("/api/meta", response_model=MetaResponse)
    def api_meta() -> MetaResponse:
        return MetaResponse(repo_root=str(state.repo_root), branch=state.branch, base_ref=state.base_ref)

    @app.get("/api/files")
    def api_files(scope: Scope = Query(default="unstaged")) -> list[str]:
        return list_changed_files(state.repo_root, scope)

    @app.get("/api/untracked")
    def api_untracked() -> list[str]:
        return list_untracked_files(state.repo_root)

    @app.get("/api/untracked/content")
    @app.get("/api/untracked/content/{file_path:path}")
    def api_untracked_content(file_path: str | None = None, file: str | None = Query(default=None)):
        target = file_path or file
        if not target:
            raise HTTPException(status_code=400, detail="Missing file path")
        try:
            return get_untracked_file_content(state.repo_root, target)
        except GitError as e:
            detail = str(e)
            if "not found" in detail.lower():
                raise HTTPException(status_code=404, detail=detail) from e
            raise HTTPException(status_code=400, detail=detail) from e

    def _compute_diff_with_threads(scope: Scope, file_path: str):
        diff_text = get_diff_for_file(state.repo_root, file_path, scope)
        fd = parse_unified_diff(file_path, scope, diff_text)
        fd.hunks = assign_thread_ids(scope, state.base_ref, file_path, fd.hunks)

        alive_ids: set[str] = set()
        for h in fd.hunks:
            if h.thread_id is None:
                continue
            alive_ids.add(h.thread_id)
            state.store.update_binding_if_exists(scope, file_path, h)

        state.store.mark_orphans(scope, file_path, alive_ids)
        return fd

    @app.get("/api/diff")
    def api_diff(file: str, scope: Scope = Query(default="unstaged")):
        return _compute_diff_with_threads(scope, file).model_dump(mode="json")

    @app.get("/api/diffs")
    def api_diffs(scope: Scope = Query(default="unstaged")):
        out = []
        for file_path in list_changed_files(state.repo_root, scope):
            fd = _compute_diff_with_threads(scope, file_path)
            threads = state.store.list_threads_for_file(scope, file_path)
            out.append(
                {
                    "file_path": file_path,
                    "diff": fd.model_dump(mode="json"),
                    "threads": [t.model_dump(mode="json") for t in threads],
                }
            )
        return out

    @app.get("/api/threads")
    def api_threads(file: str, scope: Scope = Query(default="unstaged")):
        _compute_diff_with_threads(scope, file)
        threads = state.store.list_threads_for_file(scope, file)
        return [t.model_dump(mode="json") for t in threads]

    @app.post("/api/thread/{thread_id}/comment")
    def api_add_comment(thread_id: str, req: AddCommentRequest, _: None = Depends(require_token)):
        fd = _compute_diff_with_threads(req.scope, req.file_path)
        hunk = next((h for h in fd.hunks if h.thread_id == thread_id), None)
        if hunk is None:
            raise HTTPException(status_code=404, detail="Thread/hunk not found in current diff")
        thread = state.store.add_comment(req.scope, req.file_path, hunk, req.body, req.author)
        return thread.model_dump(mode="json")

    @app.patch("/api/thread/{thread_id}")
    def api_patch_thread(thread_id: str, req: PatchThreadRequest, _: None = Depends(require_token)):
        try:
            thread = state.store.patch_thread(
                req.scope,
                req.file_path,
                thread_id,
                resolved=req.resolved,
                labels=req.labels,
            )
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        return thread.model_dump(mode="json")

    @app.patch("/api/thread/{thread_id}/comment/{comment_id}")
    def api_patch_comment(
        thread_id: str,
        comment_id: str,
        req: PatchCommentRequest,
        _: None = Depends(require_token),
    ):
        try:
            thread = state.store.patch_comment(req.scope, req.file_path, thread_id, comment_id, req.body)
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        return thread.model_dump(mode="json")

    @app.delete("/api/thread/{thread_id}/comment/{comment_id}")
    def api_delete_comment(
        thread_id: str,
        comment_id: str,
        scope: Scope,
        file_path: str,
        _: None = Depends(require_token),
    ):
        try:
            thread = state.store.delete_comment(scope, file_path, thread_id, comment_id)
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        return thread.model_dump(mode="json")

    def _find_hunk(scope: Scope, file_path: str, thread_id: str):
        fd = _compute_diff_with_threads(scope, file_path)
        return next((h for h in fd.hunks if h.thread_id == thread_id), None)

    @app.post("/api/hunk/{thread_id}/stage")
    def api_stage_hunk(thread_id: str, req: HunkActionRequest, _: None = Depends(require_token)):
        hunk = _find_hunk(req.scope, req.file_path, thread_id)
        if hunk is None:
            raise HTTPException(status_code=404, detail="Hunk not found in current diff")
        patch_text = render_hunk_patch(req.file_path, hunk)
        try:
            stage_hunk(state.repo_root, req.scope, patch_text)
        except GitError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True}

    @app.post("/api/hunk/{thread_id}/discard")
    def api_discard_hunk(thread_id: str, req: HunkActionRequest, _: None = Depends(require_token)):
        hunk = _find_hunk(req.scope, req.file_path, thread_id)
        if hunk is None:
            raise HTTPException(status_code=404, detail="Hunk not found in current diff")
        patch_text = render_hunk_patch(req.file_path, hunk)
        try:
            discard_hunk(state.repo_root, req.scope, patch_text)
        except GitError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True}

    @app.post("/api/untracked/add")
    def api_add_untracked(req: UntrackedFileRequest, _: None = Depends(require_token)):
        try:
            add_untracked_file(state.repo_root, req.file_path)
        except GitError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True}

    @app.post("/api/untracked/remove")
    def api_remove_untracked(req: UntrackedFileRequest, _: None = Depends(require_token)):
        try:
            remove_untracked_file(state.repo_root, req.file_path)
        except GitError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True}

    @app.post("/api/untracked/ignore")
    def api_ignore_untracked(req: IgnoreUntrackedFileRequest, _: None = Depends(require_token)):
        try:
            ignore_untracked_file(state.repo_root, req.file_path, req.target)
        except OSError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        return {"ok": True}

    @app.post("/api/exit")
    def api_exit(_: None = Depends(require_token)):
        if state.on_exit is None:
            raise HTTPException(status_code=503, detail="Shutdown is not available")
        state.on_exit()
        return {"ok": True}

    return app
