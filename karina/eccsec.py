"""Статический аудит безопасности для ECC-цикла Кодера.

Идея взята из Strix (github.com/usestrix/strix, Apache-2.0): смотреть на код
свежим взглядом и искать уязвимости до запуска. В KARINA это не отдельный агент
и не Docker — обычный локальный разбор текста, без сетевых запросов и новых
зависимостей. Опасные конструкции, которые Карина и так запрещает запускать,
берутся из одного источника (DANGEROUS), чтобы правила не раздваивались.

Находки уходят в блок «Безопасность» ленты ECC и подмешиваются модели как
замечание ревью: если нашлось что-то серьёзное, Карина правит файлы и только
потом считает задачу законченной.
"""
from __future__ import annotations

import re

# Единственный список запрещённых при запуске конструкций; раньше жил в coder.py.
DANGEROUS = re.compile(
    r"(?:\bsubprocess\b|\bos\s*\.\s*(?:system|popen|remove|unlink|rmdir|removedirs|rename|startfile|exec\w*|spawn\w*)\b|\bshutil\s*\.\s*(?:rmtree|move|copytree)\b|"
    r"\bsocket\b|\burllib\b|\brequests\b|\bhttpx\b|\baiohttp\b|\bhttp\s*\.\s*client\b|\bftplib\b|\bsmtplib\b|\bctypes\b|\bwinreg\b|\b_winreg\b|"
    r"\bpyautogui\b|\bkeyboard\b|\bpathlib\b[^\n]*\.\s*(?:unlink|rmdir)\b|"
    r"child_process|\brequire\(\s*['\"](?:fs|net|http|https|child_process|os)['\"]\s*\)|\bfrom\s+['\"](?:fs|net|http|https|child_process)['\"]|"
    r"\bfetch\s*\(|\beval\s*\(\s*(?:input|open)|\b__import__\s*\()", re.I)

EXTRA = (
    ("секрет в коде", re.compile(
        r"\b(?:api[_-]?key|access[_-]?token|auth[_-]?token|secret(?:_key)?|password|passwd|private[_-]?key)\b\s*[:=]\s*['\"][^'\"\n]{5,80}['\"]", re.I), "high",
     "похоже на ключ или пароль в исходнике — вынесите во внешнюю настройку"),
    ("dynamic code", re.compile(
        r"\b(?:eval|exec)\s*\(\s*(?:input|open|request|argv)|\bpickle\.loads?\s*\(|\bmarshal\.loads?\s*\(|\byaml\.load\s*\((?![^)]*SafeLoader)", re.I), "high",
     "выполнение данных как кода или небезопасная десериализация"),
    ("SQL-конкатенация", re.compile(
        r"\b(?:select|insert\s+into|update|delete\s+from)\b[^\n]{0,120}?['\"]\s*(?:\+|\.format\s*\(|%)", re.I), "high",
     "запрос собирается из строк — используйте параметры"),
    ("обход TLS", re.compile(r"verify\s*=\s*False|CERT_NONE|check_hostname\s*=\s*False", re.I), "high",
     "проверка сертификата отключена"),
    ("путь вне проекта", re.compile(r"['\"]\.\.[/\\]|(?:userprofile|/etc/|C:\\)", re.I), "medium",
     "обращение к путям вне папки проекта"),
)

CODE_EXT = ("py", "js", "mjs", "ts", "json")


def scan_text(text: str, rel: str) -> list[dict]:
    """Находки в одном файле: [{file, line, kind, severity, detail}]."""
    out: list[dict] = []
    seen_lines: set[int] = set()
    for i, line in enumerate((text or "").splitlines(), 1):
        if not line.strip():
            continue
        if DANGEROUS.search(line):
            out.append({"file": rel, "line": i, "kind": "запуск/сеть/файлы", "severity": "high",
                        "detail": "Карина не сможет запустить такой код: внешние команды, сеть, удаление файлов или реестр"})
            seen_lines.add(i)
            continue
        for kind, rx, severity, detail in EXTRA:
            if rx.search(line):
                out.append({"file": rel, "line": i, "kind": kind, "severity": severity, "detail": detail})
                seen_lines.add(i)
                break
    return out[:12]


def scan_workspace(ws, only: set[str] | None = None) -> list[dict]:
    """Проверить только написанные Кариной файлы (input/ пользователя не трогаем)."""
    out: list[dict] = []
    try:
        listing = list(ws.listing())
    except OSError:
        return out
    for rel, _ in listing:
        if rel.startswith("input/") or rel.rpartition(".")[2].lower() not in CODE_EXT:
            continue
        if only is not None and rel not in only:
            continue
        try:
            text = (ws.root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        out += scan_text(text, rel)
        if len(out) >= 12:
            break
    return out[:12]


def first_blocking(ws) -> str:
    """Та же проверка, что была в Runner.check_code: запретить запуск опасного кода."""
    try:
        listing = list(ws.listing())
    except OSError:
        return ""
    for rel, _ in listing:
        if rel.startswith("input/") or rel.rpartition(".")[2].lower() not in ("py", "js", "mjs", "ts"):
            continue
        try:
            text = (ws.root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m = DANGEROUS.search(text)
        if m:
            return (f"в «{rel}» найдено «{m.group(0).strip()[:40]}» — запуск таких программ из Карины запрещён "
                    "(сеть, подпроцессы, удаление файлов, реестр). Перепишите без этого и проверяйте логику на встроенных данных.")
    return ""


def report(findings: list[dict]) -> str:
    return "\n".join(f"{f['file']}:{f['line']} — {f['kind']}: {f['detail']}" for f in findings[:12])


def line(findings: list[dict]) -> str:
    if not findings:
        return "подозрительных мест не нашла"
    n = len(findings)
    word = "находка" if n % 10 == 1 and n % 100 != 11 else (
        "находки" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "находок")
    kinds = ", ".join(dict.fromkeys(f["kind"] for f in findings[:4]))
    return f"{n} {word}: {kinds}"
