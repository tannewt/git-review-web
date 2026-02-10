from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable

from .models import AnchorType, Hunk, LocationKey, Scope

BUCKET_SIZE = 20

SYMBOL_PATTERNS = [
    re.compile(r"\bdef\s+([A-Za-z_][A-Za-z0-9_]*)\b"),
    re.compile(r"\bclass\s+([A-Za-z_][A-Za-z0-9_]*)\b"),
    re.compile(r"\bfunction\s+([A-Za-z_][A-Za-z0-9_]*)\b", re.IGNORECASE),
]


def _clean(text: str) -> str:
    return " ".join(text.strip().split())


def extract_anchor(hunk: Hunk) -> tuple[AnchorType, str]:
    section = _clean(hunk.section)
    if section:
        for pat in SYMBOL_PATTERNS:
            m = pat.search(section)
            if m:
                return "symbol", m.group(1)
        return "section", section

    for line in hunk.lines:
        if line.type != "context":
            continue
        text = _clean(line.text)
        if not text:
            continue
        if text in {"{", "}", "(", ")"}:
            continue
        return "context", text[:160]

    return "position", ""


def line_hint(hunk: Hunk) -> int:
    base = hunk.coords.new_start if hunk.coords.new_start > 0 else hunk.coords.old_start
    return base


def line_bucket(line: int) -> int:
    return line // BUCKET_SIZE


def make_location_key(
    *,
    scope: Scope,
    base_ref: str,
    file_path: str,
    hunk: Hunk,
    discriminator: int = 0,
) -> LocationKey:
    anchor_type, anchor_text = extract_anchor(hunk)
    return LocationKey(
        scope=scope,
        base_ref=base_ref,
        file_path=file_path,
        anchor_type=anchor_type,
        anchor_text=anchor_text,
        line_bucket=line_bucket(line_hint(hunk)),
        discriminator=discriminator,
    )


def thread_id_for_location_key(key: LocationKey) -> str:
    raw = "|".join(
        [
            key.scope,
            key.base_ref,
            key.file_path,
            key.anchor_type,
            key.anchor_text,
            str(key.line_bucket),
            str(key.discriminator),
        ]
    )
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


def assign_thread_ids(scope: Scope, base_ref: str, file_path: str, hunks: Iterable[Hunk]) -> list[Hunk]:
    used: set[str] = set()
    out: list[Hunk] = []
    for hunk in hunks:
        discriminator = 0
        while True:
            key = make_location_key(
                scope=scope,
                base_ref=base_ref,
                file_path=file_path,
                hunk=hunk,
                discriminator=discriminator,
            )
            thread_id = thread_id_for_location_key(key)
            if thread_id not in used:
                break
            discriminator += 1
        used.add(thread_id)
        hunk.location_key = key
        hunk.thread_id = thread_id
        out.append(hunk)
    return out
