"""Правила проекта: файл, который пользователь редактирует сам.

Лежит в скрытой папке .karina вместе с памятью Карины и отчётом прогона, поэтому
не попадает ни в список рабочих файлов, ни в архив. Карина читает правила в
первом сообщении каждой новой задачи по проекту; правила важнее её собственных
заметок — если они расходятся, выполняются правила пользователя.
"""
from __future__ import annotations

import os
from pathlib import Path

DIR = ".karina"
FILE = "правила.md"
MAX_CHARS = 6000


def path(root: Path | str) -> Path:
    return Path(root) / DIR / FILE


def load(root: Path | str) -> str:
    p = path(root)
    if not p.is_file():                      # старое англоязычное имя тоже понимаем
        p = Path(root) / DIR / "rules.md"
    try:
        return p.read_text(encoding="utf-8", errors="replace").strip()[-MAX_CHARS:]
    except OSError:
        return ""


def save(root: Path | str, text: str) -> bool:
    """Сохранить правила; запись через временный файл, чтобы не испортить прежний текст при сбое."""
    body = (text or "").strip()[:MAX_CHARS]
    p = path(root)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name("." + p.name + ".karina-tmp")
        tmp.write_text(body + ("\n" if body else ""), encoding="utf-8")
        os.replace(tmp, p)
        return True
    except OSError:
        return False
