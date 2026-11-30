"""Память проекта: короткие заметки, которые живут рядом с файлами проекта.

Файл лежит в скрытой папке .karina внутри проекта, поэтому не попадает ни в
список рабочих файлов, ни в архив для пользователя. Карина читает заметки в
новом чате того же проекта и может сама добавить правило командой
[[ЗАПОМНИТЬ: …]] — это русская версия шага «remember» из ECC.
"""
from __future__ import annotations

from pathlib import Path

DIR = ".karina"
FILE = "notes.md"
MAX_LINES = 24
MAX_CHARS = 4000


def path(root: Path | str) -> Path:
    return Path(root) / DIR / FILE


def load(root: Path | str) -> str:
    try:
        text = path(root).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""
    return text[-MAX_CHARS:]


def add(root: Path | str, text: str) -> bool:
    """Добавить одну короткую заметку. Возвращает False, если нечего запоминать."""
    line = " ".join((text or "").split())
    if not line:
        return False
    line = "- " + line[:300]
    old = [s for s in load(root).splitlines() if s.strip()]
    if any(s.strip()[2:].lower() == line[2:].lower() for s in old if s.strip().startswith("- ")):
        return False
    rows = ([s for s in old if s != line] + [line])[-MAX_LINES:]
    p = path(root)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(rows) + "\n", encoding="utf-8")
        return True
    except OSError:
        return False
