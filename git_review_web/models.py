from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field


Scope = Literal["staged", "unstaged", "branch"]
LineType = Literal["context", "add", "remove"]
AnchorType = Literal["symbol", "section", "context", "position"]
IgnoreTarget = Literal["repo", "local"]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class DiffLine(BaseModel):
    type: LineType
    text: str
    old_line: int | None = None
    new_line: int | None = None


class HunkCoords(BaseModel):
    old_start: int
    old_len: int
    new_start: int
    new_len: int


class HunkBinding(BaseModel):
    hunk_fingerprint: str
    coords: HunkCoords
    header: str


class LocationKey(BaseModel):
    scope: Scope
    base_ref: str
    file_path: str
    anchor_type: AnchorType
    anchor_text: str
    line_bucket: int
    discriminator: int = 0


class Hunk(BaseModel):
    header: str
    section: str
    coords: HunkCoords
    lines: list[DiffLine]
    hunk_fingerprint: str
    location_key: LocationKey | None = None
    thread_id: str | None = None


class FileDiff(BaseModel):
    file_path: str
    scope: Scope
    hunks: list[Hunk]


class Comment(BaseModel):
    id: str
    author: str = "local"
    body: str
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str | None = None


class ThreadIdentity(BaseModel):
    thread_id: str
    location_key: LocationKey


class ThreadBinding(BaseModel):
    file_path: str
    scope: Scope
    hunk_fingerprint: str | None = None
    header: str | None = None
    coords: HunkCoords | None = None
    orphaned: bool = False
    pi_session_file: str | None = None
    pi_export_file: str | None = None
    updated_at: str = Field(default_factory=utc_now_iso)


class ThreadStatus(BaseModel):
    resolved: bool = False
    labels: list[str] = Field(default_factory=list)


class Thread(BaseModel):
    identity: ThreadIdentity
    binding: ThreadBinding
    status: ThreadStatus = Field(default_factory=ThreadStatus)
    comments: list[Comment] = Field(default_factory=list)


class MetaResponse(BaseModel):
    repo_root: str
    branch: str
    base_ref: str
    scopes: list[Scope] = Field(default_factory=lambda: ["unstaged", "staged", "branch"])


class PatchThreadRequest(BaseModel):
    scope: Scope
    file_path: str
    resolved: bool | None = None
    labels: list[str] | None = None


class PatchCommentRequest(BaseModel):
    scope: Scope
    file_path: str
    body: str


class HunkActionRequest(BaseModel):
    scope: Scope
    file_path: str


class EditHunkRequest(BaseModel):
    scope: Scope
    file_path: str
    patch_text: str


class UntrackedFileRequest(BaseModel):
    file_path: str


class IgnoreUntrackedFileRequest(BaseModel):
    file_path: str
    target: IgnoreTarget = "repo"


class ThreadPiPromptRequest(BaseModel):
    scope: Scope
    file_path: str
    prompt: str
    author: str = "pi"
    export_html: bool = True


class CommitFromIntentRequest(BaseModel):
    intent_path: str = ".review/intent.md"
