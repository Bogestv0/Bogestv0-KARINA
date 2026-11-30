"""Снимки проекта до задачи: «откатить весь прогон», а не только один файл.

Лежит в скрытой папке .karina/checkpoints. Ограничения намеренно маленькие:
200 файлов и 5 МБ на снимок, файлы больше 1 МБ пропускаются. .karina и «Готово»
не сохраняются и при откате не трогаются.
"""
from __future__ import annotations

import datetime
import json
import os
import shutil
import uuid
from pathlib import Path

DIR = ".karina/checkpoints"
MAX_FILES = 200
MAX_BYTES = 5_000_000
MAX_ONE = 1_000_000
KEEP = 5


def root_dir(root: Path | str) -> Path:
    return Path(root) / DIR


def _prune(root: Path) -> None:
    try:
        dirs = [p for p in root_dir(root).iterdir() if p.is_dir() and (p / "meta.json").is_file()]
    except OSError:
        return
    dirs.sort(key=lambda p: p.name, reverse=True)
    for p in dirs[KEEP:]:
        shutil.rmtree(p, ignore_errors=True)


def create(root: Path | str, files, label: str = "") -> str:
    """Сохранить рабочие файлы проекта. files — список относительных путей (или пар «путь, размер»)."""
    root = Path(root)
    cid = datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    base = root_dir(root) / cid
    try:
        base.mkdir(parents=True, exist_ok=False)
    except OSError:
        return ""
    saved: list[str] = []
    total = 0
    for item in files or []:
        rel = item[0] if isinstance(item, (tuple, list)) else item
        rel = str(rel or "").replace("\\", "/").lstrip("./")
        if not rel or rel.startswith((".karina/", "Готово/")) or ".." in rel.split("/"):
            continue
        if len(saved) >= MAX_FILES or total > MAX_BYTES:
            break
        src = root / rel
        try:
            if not src.is_file():
                continue
            size = src.stat().st_size
            if size > MAX_ONE or total + size > MAX_BYTES:
                continue
            dst = base / "files" / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(dst.name + ".tmp")
            shutil.copyfile(src, tmp)
            os.replace(tmp, dst)
            total += size
            saved.append(rel)
        except OSError:
            continue
    try:
        meta = {"id": cid, "time": datetime.datetime.now().isoformat(timespec="seconds"),
                "label": (label or "")[:200], "files": saved, "bytes": total}
        (base / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    except OSError:
        return ""
    _prune(root)
    return cid


def latest(root: Path | str) -> str:
    try:
        dirs = [p for p in root_dir(root).iterdir() if p.is_dir() and (p / "meta.json").is_file()]
    except OSError:
        return ""
    return max((p.name for p in dirs), default="")


def info(root: Path | str, cid: str = "") -> dict:
    cid = cid or latest(root)
    if not cid or ".." in cid or "/" in cid or "\\" in cid:
        return {}
    try:
        data = json.loads((root_dir(root) / cid / "meta.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def restore(root: Path | str, cid: str = "") -> dict:
    """Вернуть файлы из снимка и удалить то, что появилось после него. → {ok, files, removed, error}."""
    root = Path(root)
    meta = info(root, cid)
    if not meta:
        return {"ok": False, "files": [], "removed": [], "error": "снимок не найден"}
    base = root_dir(root) / str(meta.get("id") or cid) / "files"
    restored: list[str] = []
    for rel in meta.get("files", []):
        rel = str(rel)
        src, dst = base / rel, root / rel
        try:
            if not src.is_file():
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name("." + dst.name + ".karina-restore")
            shutil.copyfile(src, tmp)
            os.replace(tmp, dst)
            restored.append(rel)
        except OSError:
            continue
    known = set(meta.get("files", []))
    removed: list[str] = []
    try:
        for p in sorted(root.rglob("*")):
            rel = p.relative_to(root).as_posix()
            if not p.is_file() or rel in known or rel.startswith(".karina/") or rel.startswith("Готово/"):
                continue
            try:
                size = p.stat().st_size
            except OSError:
                continue
            if size > MAX_ONE:
                continue
            try:
                p.unlink()
                removed.append(rel)
            except OSError:
                continue
    except OSError:
        pass
    return {"ok": True, "files": restored, "removed": removed, "error": ""}
