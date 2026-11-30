"""Короткий отчёт последнего прогона Кодера — лежит рядом с проектом.

Файл `.karina/last-run.md` не попадает ни в список рабочих файлов, ни в архив
для пользователя. В новом чате Карина видит одной строкой, чем закончилась
прошлая работа, что реально запускалось и что осталось непроверенным.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

DIR = ".karina"
FILE = "last-run.md"
MAX_CHARS = 6000


def path(root: Path | str) -> Path:
    return Path(root) / DIR / FILE


def write(root: Path | str, verdict: str = "", changes: list[dict] | None = None,
          read: list[str] | None = None, unread: list[str] | None = None,
          ecc: dict | None = None, security: str = "", summary: str = "") -> bool:
    rows = ["# Последний прогон Кодера", "",
            "Итог: " + (verdict or "итог не записан"),
            "Когда: " + datetime.now().strftime("%Y-%m-%d %H:%M")]
    if summary:
        rows += ["", "Задача: " + " ".join(summary.split())[:400]]
    if changes:
        rows += ["", "Изменённые файлы:"]
        for c in changes[:40]:
            d = f" (+{c.get('added', 0)} −{c.get('removed', 0)})" if c.get("added") or c.get("removed") else ""
            rows.append("- " + c.get("path", "?") + d + (" [новый]" if c.get("kind") == "new" else ""))
    if ecc:
        marks = {"review": "ревью", "verify": "проверка", "security": "безопасность"}
        rows += ["", "ECC: " + ", ".join(f"{lbl} — {'есть' if ecc.get(k) else 'нет'}" for k, lbl in marks.items())]
    if security:
        rows += ["", "Безопасность: " + " ".join(security.split())[:800]]
    rows += ["", "Прочитано файлов: " + str(len(read or [])),
             "Не прочитано: " + (", ".join((unread or [])[:20]) or "нет")]
    try:
        p = path(root)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(rows)[-MAX_CHARS:] + "\n", encoding="utf-8")
        return True
    except OSError:
        return False


def summary(root: Path | str) -> str:
    """Одна строка для первого сообщения в новом чате."""
    try:
        text = path(root).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    for line in text.splitlines():
        if line.startswith("Итог: "):
            return line[6:].strip()[:300]
    return ""


def load(root: Path | str) -> str:
    try:
        return path(root).read_text(encoding="utf-8", errors="replace")[-MAX_CHARS:]
    except OSError:
        return ""
