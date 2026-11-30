"""Notulen: susun dari log sesi, simpan hasil edit, dan export (FR-34 s.d. FR-37, Bagian 8.8).

- Teks asli dari sistem tetap di events.jsonl (dipakai untuk evaluasi WER dan akurasi speaker).
- Hasil edit user disimpan terpisah di transcript.json, supaya evaluasi tidak tercampur koreksi manual.

Format transcript.json:
  {"title": str, "participants": [str], "started_at": float, "edited": bool,
   "lines": [{"utt_id", "audio_start", "audio_end", "speaker", "text", "important",
              "original_speaker", "original_text"}]}
"""

from __future__ import annotations

import datetime as dt
import io
import json
import re
from pathlib import Path

SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")


def session_dir(sessions_root: Path, session_id: str) -> Path:
    """Path folder sesi. Menolak id yang bisa keluar dari folder sessions (path traversal)."""
    if not SESSION_ID_RE.match(session_id or ""):
        raise ValueError(f"Session id tidak valid: {session_id!r}")
    d = (sessions_root / session_id).resolve()
    if d.parent != sessions_root.resolve() or not d.is_dir():
        raise FileNotFoundError(f"Sesi tidak ditemukan: {session_id}")
    return d


def build_from_events(d: Path) -> dict:
    """Susun notulen dari events.jsonl: final yang tidak dibuang + label speaker final terakhir."""
    meta = json.loads((d / "session.json").read_text(encoding="utf-8"))
    finals: dict[int, dict] = {}
    speakers: dict[int, dict] = {}
    for line in (d / "events.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        e = json.loads(line)
        if e["type"] == "final" and not e.get("dropped_reason") and e.get("text"):
            finals[e["utt_id"]] = e
        elif e["type"] == "speaker" and e.get("speaker_final"):
            speakers[e["utt_id"]] = e  # relabel datang belakangan, jadi yang terakhir dipakai
    lines = []
    for utt_id in sorted(finals, key=lambda u: finals[u]["audio_start"]):
        f = finals[utt_id]
        spk = speakers.get(utt_id, {}).get("speaker")
        lines.append({"utt_id": utt_id, "audio_start": f["audio_start"], "audio_end": f["audio_end"],
                      "speaker": spk, "text": f["text"], "important": False,
                      "original_speaker": spk, "original_text": f["text"]})
    return {"title": "", "participants": meta.get("participants", []), "started_at": meta.get("started_at"),
            "edited": False, "lines": lines}


def load_transcript(d: Path) -> dict:
    path = d / "transcript.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return build_from_events(d)


def save_transcript(d: Path, data: dict) -> dict:
    """Simpan hasil edit. Hanya field yang boleh diubah user yang diambil dari input."""
    base = load_transcript(d)
    by_id = {ln["utt_id"]: ln for ln in base["lines"]}
    lines = []
    for item in data.get("lines", []):
        orig = by_id.get(item.get("utt_id"))
        if orig is None:
            continue
        lines.append({**orig,
                      "speaker": (str(item.get("speaker") or "").strip()[:30] or None),
                      "text": str(item.get("text", orig["text"]))[:2000],
                      "important": bool(item.get("important", False))})
    out = {**base, "title": str(data.get("title", base.get("title", "")))[:120], "edited": True, "lines": lines}
    (d / "transcript.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def _clock(started_at: float | None, audio_s: float) -> str:
    if started_at is None:
        s = int(audio_s)
        return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"
    return dt.datetime.fromtimestamp(started_at + audio_s).strftime("%H:%M:%S")


def _header(t: dict) -> tuple[str, str]:
    title = t.get("title") or "Notulen Rapat"
    when = ""
    if t.get("started_at"):
        start = dt.datetime.fromtimestamp(t["started_at"])
        end_s = t["lines"][-1]["audio_end"] if t["lines"] else 0
        end = dt.datetime.fromtimestamp(t["started_at"] + end_s)
        when = f"{start:%d %b %Y, %H:%M}-{end:%H:%M}"
    speakers = sorted({ln["speaker"] for ln in t["lines"] if ln.get("speaker") and ln["speaker"] != "Unknown"})
    participants = ", ".join(t.get("participants") or speakers) or "-"
    return title, f"Tanggal: {when or '-'} · Peserta: {participants}"


def to_markdown(t: dict) -> str:
    title, info = _header(t)
    out = [f"# {title}", info, ""]
    for ln in t["lines"]:
        star = "★ " if ln.get("important") else ""
        who = ln.get("speaker") or "Unknown"
        out.append(f"[{_clock(t.get('started_at'), ln['audio_start'])}] {star}**{who}**: {ln['text']}  ")
    return "\n".join(out) + "\n"


def to_txt(t: dict) -> str:
    title, info = _header(t)
    out = [title, info, ""]
    for ln in t["lines"]:
        star = "* " if ln.get("important") else ""
        out.append(f"[{_clock(t.get('started_at'), ln['audio_start'])}] {star}{ln.get('speaker') or 'Unknown'}: {ln['text']}")
    return "\n".join(out) + "\n"


def to_docx(t: dict) -> bytes:
    from docx import Document

    title, info = _header(t)
    doc = Document()
    doc.add_heading(title, level=1)
    doc.add_paragraph(info)
    for ln in t["lines"]:
        p = doc.add_paragraph()
        p.add_run(f"[{_clock(t.get('started_at'), ln['audio_start'])}] ")
        if ln.get("important"):
            p.add_run("★ ")
        p.add_run(f"{ln.get('speaker') or 'Unknown'}: ").bold = True
        p.add_run(ln["text"])
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
