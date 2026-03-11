from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import yaml
from kosong.contrib.context.tape import TapeEntry

from .service import AnchorSummary, TapeInfo


def render_tape_info(info: TapeInfo) -> str:
    return (
        f"name: {info.name}\n"
        f"entries: {info.entries}\n"
        f"anchors: {info.anchors}\n"
        f"last_anchor: {info.last_anchor}\n"
        f"entries_since_last_anchor: {info.entries_since_last_anchor}\n"
        f"last_token_usage: {info.last_token_usage}"
    )


def render_tape_info_list(info: TapeInfo) -> str:
    return (
        f"- name: {info.name}\n"
        f"- entries: {info.entries}\n"
        f"- anchors: {info.anchors}\n"
        f"- last_anchor: {info.last_anchor}\n"
        f"- entries_since_last_anchor: {info.entries_since_last_anchor}\n"
        f"- last_token_usage: {info.last_token_usage}"
    )


def render_tape_anchors(anchors: Sequence[AnchorSummary]) -> str:
    if not anchors:
        return "(no anchors)"
    return "\n".join(f"- {anchor.name}" for anchor in anchors)


def dump_tape_search_entries(entries: Sequence[TapeEntry]) -> list[dict[str, Any]]:
    return [{"date": entry.date, "data": entry.payload} for entry in entries]


def render_tape_search(entries: Sequence[TapeEntry]) -> str:
    if not entries:
        return "(no matches)"
    return yaml.safe_dump(dump_tape_search_entries(entries), sort_keys=False, allow_unicode=True)
