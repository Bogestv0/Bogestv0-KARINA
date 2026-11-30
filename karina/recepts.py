"""Рецепты: переиспользуемые инструкции, которые вызываются короткой командой /имя.

Обычный текст в .karina/recepts/ проекта (и несколько встроенных). Никаких хуков,
плагинов и внешних агентов: рецепт просто подставляется вместо короткой команды
и дальше идёт обычным Кодером с его командами ЧИТАТЬ / ПРАВИТЬ / ЗАПУСТИТЬ.
"""
from __future__ import annotations

import re
from pathlib import Path

DIRNAME = ".karina"
SUBDIR = "recepts"
NAME = re.compile(r"^[A-Za-zА-Яа-яЁё0-9_-]{1,40}$")

BUILTIN: dict[str, tuple[str, str]] = {
    "review": ("Свежим взглядом проверить последние правки, ничего не меняя",
               "Посмотри последние изменения в этом проекте свежим взглядом. Ничего не записывай и не запускай: "
               "прочитай нужные файлы, найди ошибки, недочёты и риски, а затем напиши [[ГОТОВО]] с коротким разбором по пунктам: "
               "что хорошо, что стоит исправить, что осталось непроверенным."),
    "тест": ("Прогнать pytest и объяснить падения",
             "Проверь этот проект тестами. Найди, как они запускаются, выполни доступную проверку командой [[ЗАПУСТИТЬ]] "
             "и разбери каждое падение: причина, файл и строка, минимальное исправление. Если тесты меняются ради зелёного результата — так и скажи."),
    "релиз": ("Проверки → архив → короткий отчёт",
              "Подготовь проект к передаче пользователю: просмотри список файлов, прочитай ключевые, прогони доступные проверки, "
              "исправь найденное, а в итоге напиши [[ГОТОВО]] с честным отчётом: что изменилось, что проверено, что не проверено."),
    "document": ("Описать модуль и обновить README",
                 "Изучи структуру проекта и нужные файлы, затем добавь или обнови README.md: назначение, как запускать, "
                 "основные файлы и пример. Пиши по-русски, без выдуманных возможностей."),
    "fix-test": ("Найти причину падения теста и исправить",
                 "Найди падающий тест, прочитай его и код вокруг, воспроизведи ошибку доступной проверкой, исправь причину "
                 "минимальной правкой и запусти проверку снова. Не ослабляй тест ради прохождения."),
}


def dir(root: Path | str) -> Path:
    return Path(root) / DIRNAME / SUBDIR


def list_all(root: Path | str = "") -> list[dict]:
    """→ [{name: '/review', desc: ..., source: 'builtin'|'project'}] — свои рецепты перекрывают встроенные."""
    out: dict[str, dict] = {}
    for key, (desc, _body) in BUILTIN.items():
        out["/" + key.lower()] = {"name": "/" + key, "desc": desc, "source": "builtin"}
    if root:
        try:
            files = sorted(dir(root).glob("*.md"))
        except OSError:
            files = []
        for p in files:
            if not NAME.fullmatch(p.stem):
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            desc = ""
            for line in text.splitlines():
                s = line.strip().lstrip("#").strip()
                if s:
                    desc = s[:120]
                    break
            out["/" + p.stem.lower()] = {"name": "/" + p.stem, "desc": desc or "Свой рецепт", "source": "project"}
    return sorted(out.values(), key=lambda x: x["name"].lower())


def body(root: Path | str, name: str) -> str:
    """Текст рецепта по имени (/review, review, /тест …). Пусто — рецепта нет."""
    key = (name or "").strip().lstrip("/").lower()
    if not NAME.fullmatch(key):
        return ""
    if root:
        try:
            text = dir(root).joinpath(key + ".md").read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            text = ""
        if text:
            return text[:12_000]
    found = BUILTIN.get(key)
    return found[1] if found else ""


def expand(text: str, root: Path | str = "") -> str:
    """Если сообщение начинается с /имя — подставить инструкцию рецепта, иначе вернуть текст как есть."""
    t = (text or "").strip()
    m = re.match(r"^/([^\s]+)\s*([\s\S]*)$", t)
    if not m:
        return text
    saved = body(root, m.group(1))
    if not saved:
        return text                         # неизвестная команда остаётся обычным вопросом
    extra = m.group(2).strip()
    return saved + (("\n\nДополнение пользователя: " + extra[:2000]) if extra else "")


def save(root: Path | str, name: str, text: str) -> tuple[bool, str]:
    """Создать/обновить свой рецепт. Имя проверяется: /../ наружу не выйти."""
    key = (name or "").strip().lstrip("/").lower()
    if not NAME.fullmatch(key):
        return False, "имя рецепта: только буквы, цифры, '-' и '_' (до 40 символов)"
    body_text = (text or "").strip()[:12_000]
    if not body_text:
        return False, "рецепт пустой"
    try:
        d = dir(root)
        d.mkdir(parents=True, exist_ok=True)
        p = d / (key + ".md")
        tmp = p.with_name("." + p.name + ".karina-tmp")
        tmp.write_text(body_text + "\n", encoding="utf-8")
        import os
        os.replace(tmp, p)
        return True, ""
    except OSError as e:
        return False, str(e)[:200]
