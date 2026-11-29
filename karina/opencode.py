"""OpenCode — локальная модель для кодинга в чате.

Включается в меню «Мозг» как отдельный вариант. Запросы уходят только на
локальный сервер (по умолчанию OpenAI-совместимый endpoint Ollama
``http://127.0.0.1:11434/v1``), в интернет ничего не уходит.

Настройки хранятся в ``cfg["opencode"]``:
  enabled    — включён ли режим;
  model      — идентификатор выбранной модели из MODELS;
  permission — ask / always / off (спрашивать разрешения перед действиями);
  url        — адрес локального сервера;
  timeout    — таймаут ответа в секундах.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import time
import urllib.error
import urllib.request
from pathlib import Path

from .engine import EngineError

MODELS = [
    {"id": "big-pickle", "title": "Big Pickle", "desc": "универсальная · stealth", "icon": "B"},
    {"id": "deepseek-v4.1-flash", "title": "DeepSeek V4.1 Flash", "desc": "код · быстрая", "icon": "D"},
    {"id": "hy4-flash", "title": "Hy4 flash", "desc": "быстрая", "icon": "H"},
    {"id": "iceman", "title": "Iceman", "desc": "универсальная", "icon": "I"},
    {"id": "flint-40b", "title": "Flint 40B", "desc": "код · 40B", "icon": "F"},
    {"id": "tidepool-alpha", "title": "Tidepool Alpha", "desc": "экспериментальная", "icon": "T"},
    {"id": "seaglass-alpha", "title": "Seaglass Alpha", "desc": "экспериментальная", "icon": "S"},
    {"id": "beam", "title": "Beam", "desc": "универсальная · регион", "icon": "B"},
    {"id": "mimo-v2.6-flash", "title": "MiMo V2.6 Flash", "desc": "быстрая", "icon": "M"},
    {"id": "nemotron-3.5-lightning", "title": "Nemotron 3.5 Lightning", "desc": "быстрая", "icon": "N"},
    {"id": "nemotron-3.5-super-vl", "title": "Nemotron 3.5 Super VL", "desc": "с изображениями", "icon": "N", "vision": True},
]

# Эстафета: зрение смотрит скриншот, два кодера правят, судья выбирает лучшего.
DEFAULT_ANALYZER = "nemotron-3.5-super-vl"
DEFAULT_CODERS = ("flint-40b", "mimo-v2.6-flash")
DEFAULT_JUDGE = "big-pickle"

PROMPT_ANALYZER = (
    "Ты — анализатор скриншотов и кода. Внимательно опиши, что на изображении не так, "
    "какие именно элементы мешают, и сформулируй точный технический разбор для кодера. "
    "Отвечай по-русски, коротко и по делу."
)
PROMPT_CODER = (
    "Ты — кодер. Ниже исходный запрос пользователя, разбор от модели со зрением и текущий код. "
    "Внеси конкретное исправление, не меняй остальное. Ответь готовым фрагментом кода и кратким пояснением."
)
PROMPT_JUDGE = (
    "Ты — судья и проверяющий. Сравни варианты исправления по правильности, полноте и времени. "
    "Выбери лучший. Ответь строго JSON: {\"chosen\": \"id модели\", \"reason\": \"почему\", \"score\": 0..10}."
)
PROMPT_VERIFY = (
    "Ты — проверяющий. Проверь выбранное исправление: решает ли оно задачу, нет ли обрезки и лишних элементов. "
    "Ответь коротко по-русски: что проверено и результат."
)

PERMISSIONS = ("ask", "always", "off")
PERMISSION_LABEL = {"ask": "ask", "always": "always", "off": "off"}
DEFAULT_URL = "http://127.0.0.1:11434"
DEFAULT_TIMEOUT = 120


class OpenCodeError(EngineError):
    """Локальный сервер недоступен или вернул ошибку."""


def model_info(model_id: str) -> dict:
    for m in MODELS:
        if m["id"] == model_id:
            return m
    return MODELS[0]


def _image_url(image) -> str:
    """Привести скриншот к data-URL для OpenAI-совместимого сервера."""
    if isinstance(image, bytes):
        raw = image
        mime = "image/png"
    elif isinstance(image, (str, Path)):
        s = str(image).strip()
        if s.startswith("data:"):
            return s
        if s.startswith(("http://", "https://")):
            return s
        p = Path(s)
        if p.is_file():
            raw = p.read_bytes()
            mime = mimetypes.guess_type(p.name)[0] or "image/png"
        else:
            raw = base64.b64decode(s, validate=False)
            mime = "image/png"
    else:
        raise OpenCodeError("Не удалось прочитать изображение")
    return "data:" + mime + ";base64," + base64.b64encode(raw).decode("ascii")


class OpenCodeClient:
    """Клиент, совместимый с интерфейсом backend из chat.py."""

    state = "ready"
    ctx_tokens = 8192

    def __init__(self, cfg, emit=None):
        self.cfg, self.emit = cfg, emit

    # ---------- настройки ----------
    @property
    def options(self) -> dict:
        o = self.cfg.get("opencode")
        return o if isinstance(o, dict) else {}

    @property
    def enabled(self) -> bool:
        return bool(self.options.get("enabled"))

    @property
    def model(self) -> str:
        m = str(self.options.get("model") or "")
        return m if any(x["id"] == m for x in MODELS) else MODELS[0]["id"]

    @property
    def permission(self) -> str:
        p = str(self.options.get("permission") or "ask")
        return p if p in PERMISSIONS else "ask"

    @property
    def url(self) -> str:
        return str(self.options.get("url") or DEFAULT_URL).strip().rstrip("/")

    @property
    def timeout(self) -> int:
        try:
            return max(5, min(600, int(self.options.get("timeout") or DEFAULT_TIMEOUT)))
        except (TypeError, ValueError):
            return DEFAULT_TIMEOUT

    @property
    def relay_analyzer(self) -> str:
        v = str(self.options.get("relay_analyzer") or "")
        return v if any(x["id"] == v for x in MODELS) else DEFAULT_ANALYZER

    @property
    def relay_coders(self) -> tuple[str, ...]:
        v = self.options.get("relay_coders")
        ids = [str(x) for x in v] if isinstance(v, (list, tuple)) and v else list(DEFAULT_CODERS)
        ok = [x for x in ids if any(m["id"] == x for m in MODELS)]
        return tuple(ok[:3]) or DEFAULT_CODERS

    @property
    def relay_judge(self) -> str:
        v = str(self.options.get("relay_judge") or "")
        return v if any(x["id"] == v for x in MODELS) else DEFAULT_JUDGE

    def available(self) -> tuple[bool, str]:
        if not self.enabled:
            return False, "OpenCode выключен. Включите его кнопкой «🧠 OpenCode» в чате."
        if not self.url.lower().startswith(("http://", "https://")):
            return False, "Адрес локального сервера OpenCode указан неверно."
        if not self.model:
            return False, "Не выбрана модель OpenCode."
        return True, ""

    # ---------- для окна ----------
    def describe(self) -> dict:
        ok, why = self.available()
        m = model_info(self.model)
        return {
            "enabled": self.enabled,
            "model": self.model,
            "model_title": m["title"],
            "model_desc": m["desc"],
            "model_icon": m["icon"],
            "models": MODELS,
            "permission": self.permission,
            "url": self.url,
            "timeout": self.timeout,
            "relay_analyzer": self.relay_analyzer,
            "relay_coders": list(self.relay_coders),
            "relay_judge": self.relay_judge,
            "ok": ok,
            "reason": why,
            "session": "active" if ok else "off",
        }

    def set(self, *, enabled=None, model=None, permission=None, url=None, timeout=None,
            relay_analyzer=None, relay_coders=None, relay_judge=None) -> dict:
        patch = dict(self.options)
        if enabled is not None:
            patch["enabled"] = bool(enabled)
        if model:
            model = str(model)
            if any(x["id"] == model for x in MODELS):
                patch["model"] = model
        if permission in PERMISSIONS:
            patch["permission"] = permission
        if url is not None:
            u = str(url).strip().rstrip("/")
            if u.lower().startswith(("http://", "https://")):
                patch["url"] = u
        if timeout is not None:
            try:
                patch["timeout"] = max(5, min(600, int(timeout)))
            except (TypeError, ValueError):
                pass
        if relay_analyzer and any(x["id"] == str(relay_analyzer) for x in MODELS):
            patch["relay_analyzer"] = str(relay_analyzer)
        if relay_judge and any(x["id"] == str(relay_judge) for x in MODELS):
            patch["relay_judge"] = str(relay_judge)
        if isinstance(relay_coders, (list, tuple)) and relay_coders:
            ids = [str(x) for x in relay_coders if any(m["id"] == str(x) for m in MODELS)]
            if ids:
                patch["relay_coders"] = ids[:3]
        if patch:
            self.cfg["opencode"] = patch
        return self.describe()

    # ---------- проверка соединения ----------
    def ping(self) -> dict:
        url = self.url + "/v1/models"
        try:
            req = urllib.request.Request(url, headers={"Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=min(8, self.timeout)) as r:
                data = json.loads(r.read(200000).decode("utf-8", "ignore"))
            items = data.get("data") if isinstance(data, dict) else None
            names = [str(x.get("id")) for x in items if isinstance(x, dict) and x.get("id")] if isinstance(items, list) else []
            return {"ok": True, "text": "Локальный сервер отвечает" + (f": {len(names)} моделей" if names else ""), "models": names[:40]}
        except Exception as e:
            return {"ok": False, "text": f"Локальный сервер не отвечает: {e.__class__.__name__}: {e}", "models": []}

    # ----------ответ в чате ----------
    def chat(self, messages, max_tokens: int = 2048, temperature: float = 0.6, on_delta=None, stop=None,
             model=None, **kwargs):
        if stop is not None and getattr(stop, "is_set", lambda: False)():
            raise OpenCodeError("Ответ остановлен")
        ok, why = self.available()
        if not ok:
            raise OpenCodeError(why)
        model_id = str(model) if model and any(x["id"] == str(model) for x in MODELS) else self.model
        prepared = []
        for m in messages:
            role = str(m.get("role", "user"))
            content = m.get("content", "")
            parts = list(content) if isinstance(content, list) else []
            if not parts and content:
                parts = [{"type": "text", "text": str(content)}]
            for image in (m.get("images") or []):
                parts.append({"type": "image_url", "image_url": {"url": _image_url(image)}})
            if any(isinstance(p, dict) and p.get("type") == "image_url" for p in parts):
                value = parts
            else:
                value = "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict))
            prepared.append({"role": role, "content": value})
        body = {
            "model": model_id,
            "messages": prepared,
            "stream": False,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        req = urllib.request.Request(
            self.url + "/v1/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8", "ignore"))
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = e.read(2000).decode("utf-8", "ignore")
            except Exception:
                pass
            raise OpenCodeError(f"Локальный сервер вернул ошибку {e.code}: {detail[:300]}") from e
        except Exception as e:
            raise OpenCodeError(f"Не удалось получить ответ от локального сервера: {e.__class__.__name__}: {e}") from e
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as e:
            raise OpenCodeError("Локальный сервер вернул ответ без текста") from e
        text = str(text)
        if on_delta and text:
            on_delta(text)
        return text

    # ---------- эстафета моделей ----------
    def relay(self, prompt: str = "", image=None, code: str = "", max_tokens: int = 1024) -> dict:
        """Зрение смотрит скриншот → два кодера правят → судья выбирает лучшего → проверка."""
        ok, why = self.available()
        if not ok:
            return {"ok": False, "error": why}
        prompt = str(prompt or "").strip()
        code = str(code or "").strip()
        if not prompt and not image and not code:
            return {"ok": False, "error": "Нужны запрос, код или скриншот"}
        analyzer = self.relay_analyzer
        coders = list(self.relay_coders)
        judge = self.relay_judge
        base = prompt or "Исправь то, что видно на скриншоте."
        if code:
            base += "\n\nТекущий код:\n" + code[:8000]

        def ask(system: str, user: str, model_id: str, images=None, temperature: float = 0.3):
            t0 = time.time()
            text = self.chat(
                [{"role": "system", "content": system},
                 {"role": "user", "content": user, "images": images or []}],
                model=model_id, max_tokens=max_tokens, temperature=temperature,
            )
            return text, round(time.time() - t0, 2)

        # 1. Анализ скриншота моделью со зрением
        analysis, analysis_sec = ask(
            PROMPT_ANALYZER, base, analyzer, images=[image] if image else None, temperature=0.2,
        )

        # 2. Два кодера получают один и тот же разбор
        candidates = []
        for cid in coders:
            user = (
                "Запрос пользователя:\n" + base + "\n\nРазбор скриншота:\n" + analysis
                + "\n\nПредложи исправление."
            )
            text, sec = ask(PROMPT_CODER, user, cid, temperature=0.35)
            candidates.append({"id": cid, "title": model_info(cid)["title"], "text": text, "sec": sec})

        # 3. Судья выбирает лучший вариант по качеству с учётом времени
        comparison = "\n\n".join(
            "=== " + c["title"] + " (" + str(c["sec"]) + " с) ===\n" + c["text"] for c in candidates
        )
        verdict, verdict_sec = ask(
            PROMPT_JUDGE,
            "Запрос:\n" + base + "\n\nРазбор:\n" + analysis + "\n\nВарианты:\n" + comparison,
            judge, temperature=0.1,
        )
        chosen = None
        try:
            data = json.loads(verdict)
            chosen = str(data.get("chosen") or "").strip()
            reason = str(data.get("reason") or "").strip()
            score = data.get("score")
        except Exception:
            chosen = next((c["id"] for c in candidates if c["title"].lower() in verdict.lower()), "")
            reason, score = verdict[:400], None
        if chosen not in {c["id"] for c in candidates}:
            chosen = min(candidates, key=lambda c: (-len(c["text"]), c["sec"]))["id"]
            reason = (reason or "Судья не указал модель явно") + " · выбран по полноте ответа"

        # 4. Проверка выбранного исправления
        final = next(c["text"] for c in candidates if c["id"] == chosen)
        verification, verify_sec = ask(
            PROMPT_VERIFY, "Запрос:\n" + base + "\n\nИсправление:\n" + final, judge, temperature=0.1,
        )

        stages = [
            {"key": "analysis", "label": "Анализ", "model": analyzer, "title": model_info(analyzer)["title"],
             "text": analysis, "sec": analysis_sec},
            {"key": "coders", "label": "Правка", "model": ",".join(coders), "title": " + ".join(model_info(c)["title"] for c in coders),
             "text": "\n\n".join(c["title"] + ": " + c["text"] for c in candidates),
             "sec": sum(c["sec"] for c in candidates), "candidates": candidates},
            {"key": "verification", "label": "Проверка", "model": judge, "title": model_info(judge)["title"],
             "text": verification, "sec": verify_sec},
        ]
        return {
            "ok": True,
            "stages": stages,
            "analysis": analysis,
            "candidates": candidates,
            "chosen": chosen,
            "chosen_title": model_info(chosen)["title"],
            "reason": reason,
            "score": score,
            "final": final,
            "verification": verification,
        }
