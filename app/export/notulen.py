"""Export notulen ke Markdown/TXT (FR-35) dan DOCX (FR-36). Format: Bagian 8.8."""

from __future__ import annotations


def to_markdown(title: str, participants: list[str], lines: list[dict]) -> str:
    """lines: [{"time": "10:02:14", "speaker": "Andi", "text": "...", "important": False}, ...]"""
    raise NotImplementedError


def to_docx(title: str, participants: list[str], lines: list[dict], out_path: str) -> None:
    raise NotImplementedError
