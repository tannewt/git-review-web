from __future__ import annotations

import hashlib
import re
from typing import Iterable

from .models import DiffLine, FileDiff, Hunk, HunkCoords, Scope

HUNK_RE = re.compile(r"^@@\s+-(\d+)(?:,(\d+))?\s+\+(\d+)(?:,(\d+))?\s+@@(.*)$")


def _hash_lines(lines: Iterable[str]) -> str:
    joined = "\n".join(lines).encode("utf-8")
    return hashlib.sha1(joined).hexdigest()


def _normalize_hunk_lines(lines: list[DiffLine]) -> list[str]:
    normalized = []
    for line in lines:
        if line.type == "add":
            prefix = "+"
        elif line.type == "remove":
            prefix = "-"
        else:
            prefix = " "
        normalized.append(f"{prefix}{line.text.rstrip()}")
    return normalized


def parse_unified_diff(file_path: str, scope: Scope, diff_text: str) -> FileDiff:
    hunks: list[Hunk] = []

    cur_header = ""
    cur_section = ""
    cur_coords: HunkCoords | None = None
    cur_lines: list[DiffLine] = []
    old_line = 0
    new_line = 0

    def flush_hunk() -> None:
        nonlocal cur_header, cur_section, cur_coords, cur_lines
        if cur_coords is None:
            return
        normalized = _normalize_hunk_lines(cur_lines)
        hunks.append(
            Hunk(
                header=cur_header,
                section=cur_section,
                coords=cur_coords,
                lines=cur_lines,
                hunk_fingerprint=_hash_lines(normalized),
            )
        )
        cur_header = ""
        cur_section = ""
        cur_coords = None
        cur_lines = []

    for raw in diff_text.splitlines():
        if raw.startswith("@@"):
            flush_hunk()
            m = HUNK_RE.match(raw)
            if not m:
                continue
            o_start = int(m.group(1))
            o_len = int(m.group(2) or 1)
            n_start = int(m.group(3))
            n_len = int(m.group(4) or 1)
            cur_header = raw
            cur_section = (m.group(5) or "").strip()
            cur_coords = HunkCoords(
                old_start=o_start,
                old_len=o_len,
                new_start=n_start,
                new_len=n_len,
            )
            old_line = o_start
            new_line = n_start
            continue

        if cur_coords is None:
            continue
        if raw.startswith("+") and not raw.startswith("+++"):
            cur_lines.append(DiffLine(type="add", text=raw[1:], old_line=None, new_line=new_line))
            new_line += 1
        elif raw.startswith("-") and not raw.startswith("---"):
            cur_lines.append(DiffLine(type="remove", text=raw[1:], old_line=old_line, new_line=None))
            old_line += 1
        elif raw.startswith("\\ No newline at end of file"):
            continue
        else:
            text = raw[1:] if raw.startswith(" ") else raw
            cur_lines.append(DiffLine(type="context", text=text, old_line=old_line, new_line=new_line))
            old_line += 1
            new_line += 1

    flush_hunk()
    return FileDiff(file_path=file_path, scope=scope, hunks=hunks)


def render_hunk_patch(file_path: str, hunk: Hunk) -> str:
    lines = []
    lines.append(f"diff --git a/{file_path} b/{file_path}")
    lines.append(f"--- a/{file_path}")
    lines.append(f"+++ b/{file_path}")
    lines.append(hunk.header)
    for line in hunk.lines:
        if line.type == "add":
            prefix = "+"
        elif line.type == "remove":
            prefix = "-"
        else:
            prefix = " "
        lines.append(f"{prefix}{line.text}")
    return "\n".join(lines) + "\n"
