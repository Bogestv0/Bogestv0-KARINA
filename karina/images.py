"""Картинки по запросу: «нарисуй аниме-девушку с белыми волосами», «сделай обои с горами».

Текстовая модель (локальная, Claude или облако) сама рисовать не умеет, поэтому делаем так:
  1. модель переписывает просьбу в подробное английское описание (так работают все генераторы картинок);
  2. описание уходит в генератор по выбору (Настройки → «Изображения»):
       auto        — встроенный генератор (аниме-модель на этом компьютере, без водяного знака), если он скачан; затем свой сервер; Pollinations — запасной;
       local       — только встроенный генератор (Настройки → Модели → Картинки → «Скачать»);
       pollinations — бесплатный сервис Pollinations (нужен интернет);
       sd          — свой сервер Stable Diffusion с API AUTOMATIC1111 / Forge / SD.Next (например, http://127.0.0.1:7860) — работает без интернета;
       cloudflare  — Cloudflare Workers AI: FLUX.1 schnell, бесплатно ~173 картинки в день (нужны Account ID и API token);
       openai      — любой сервис с OpenAI-совместимым /v1/images/generations (нужен адрес и, возможно, ключ);
  3. картинка проверяется (это действительно PNG/JPEG/WebP/GIF, а не страница с ошибкой) и сохраняется в «Документы\\Карина».
Описание картинки уходит выбранному сервису: для Pollinations это сторонний сервер, для «своего сервера» — ваш компьютер.
"""
from __future__ import annotations
import base64, json, random, re, threading, urllib.error, urllib.parse, urllib.request
from . import prompts
from .textutil import norm

MAX_BYTES = 20 * 1024 * 1024
TIMEOUT = 150
PROVIDERS = ("auto", "local", "pollinations", "sd", "cloudflare", "openai")
PROVIDER_LABEL = {"local": "встроенный генератор", "pollinations": "Pollinations", "sd": "свой сервер Stable Diffusion",
                  "cloudflare": "Cloudflare Workers AI", "openai": "свой сервер (OpenAI API)"}
POLLINATIONS_URLS = ("https://image.pollinations.ai/prompt/{prompt}", "https://gen.pollinations.ai/image/{prompt}")
CLOUDFLARE_URL = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}"
CLOUDFLARE_MODEL = "@cf/black-forest-labs/flux-1-schnell"
UA = {"User-Agent": "Bogestv0-KARINA"}


class ImageError(Exception):
    """Понятная пользователю причина, по которой картинка не получилась."""


# ---------------------------------------------------------------- что считать просьбой нарисовать картинку
_DRAW = re.compile(r"(?:нарисуй\w*|нарисовать|изобрази\w*|сгенерируй\w*|генерируй\w*)")
_MAKE = re.compile(r"(?:создай\w*|создать|сделай\w*|сделать)")
_NOUN = re.compile(r"(?:изображени\w*|картинк\w*|картин[уы]|фото\w*|арт|арты|рисунок|рисунк\w*|иллюстраци\w*|аватар\w*|обои|обоев|постер\w*|портрет\w*|аниме)")
# слова, после которых «картинка» — часть другой задачи (документ, сайт, программа)
_OTHER = re.compile(r"(?:документ\w*|файл\w*|отчет\w*|таблиц\w*|pdf|пдф|word|ворд|excel|эксель|текст\w*|скрипт\w*|программ\w*|код\w*|сайт\w*|страниц\w*|лендинг\w*|презентац\w*|план\w*|список|описани\w*)")
_NOT_RASTER = re.compile(r"(?:схем\w*|диаграмм\w*|график\w*|чертеж\w*|блок схем\w*|архитектур\w*|карт\w* мысл\w*|svg)")


# продолжение разговора о картинке: «ещё вариант», «перерисуй», «сделай волосы длиннее»
_FOLLOW = re.compile(r"^(?:еще|другой|другую|другое|перерисуй|переделай (?:картинк|изображ|ее|её)|повтори|измени (?:картинк|изображ|ее|её)|добавь на (?:картинк|изображ|фон)|"
                     r"сделай (?:ее|её|его|их|фон|волосы|волос|глаза|одежду|стиль|светлее|темнее|ярче|больше|меньше))")


# Правки готовых картинок: «поверни её», «пусть она улыбается», «на втором варианте …», «во всех моделях …», «через pony …».
# Проверяются только когда в чате только что была картинка (см. chat.route), поэтому слова вроде «поверни» не мешают обычным командам.
_EDIT = re.compile(
    r"(?:\bповерн\w+|\bповернис\w*|\bразверн\w+|"
    r"\bпусть (?:она|он|они|оно|ее|его|их)\b|\bсделай так,? ?чтобы\b|\bпусть будет\b|"
    r"\b(?:измени|поменяй|смени|исправь|поправь|переделай) (?:ей |ему |ее |его )?(?:позу|ракурс|одежду|наряд|прическу|фон|выражение|эмоци\w*|цвет\w*|взгляд|положение|руки|руку)|"
    r"\b(?:вариант\w*|картинк\w*|изображени\w*) ?[1-6]\b|\b[1-6] (?:й|м|го|ом|ой) (?:вариант\w*|картинк\w*)|\b(?:на|в|во|у) [1-6] вариант\w*|"
    r"\b(?:перв|втор|трет|четверт|пят|шест)\w*\s+(?:вариант\w*|картинк\w*|изображени\w*)|\b(?:на|в|во|у) (?:перв|втор|трет|четверт|пят|шест)(?:ом|ой|ем|ьем|ьей|ем)\b|"
    r"\b(?:во всех|у всех|на всех|для всех|ко всем|по всем) (?:вариант\w*|модел\w*|картинк\w*|художник\w*)|\b(?:всеми|каждой|каждом) (?:модел\w*|вариант\w*)|\bвсех моделей|"
    r"\b(?:через|с помощью|моделью|в модели) (?:модел\w+ )?(?:noob\w*|pony\w*|flux\w*|klein\w*|пони|нуб\w*|нооб\w*|флюкс\w*|клейн\w*|animagine\w*|illustrious\w*))")


def is_follow_up(text: str) -> bool:
    t = norm(text)
    return bool(_FOLLOW.search(t) or _EDIT.search(t))


def wants_image(text: str) -> bool:
    """Просьба именно о картинке (а не о схеме SVG, документе или коде). text — как написал пользователь."""
    t = norm(text)
    if not t or _NOT_RASTER.search(t):
        return False
    words = t.split()
    for i, w in enumerate(words):
        if _DRAW.fullmatch(w):
            return True                                           # «нарисуй …», «сгенерируй …» — всегда картинка (схемы отсеяны выше)
        if _MAKE.fullmatch(w):
            for j in range(i + 1, min(i + 4, len(words))):         # «сделай [2 слова] картинку»
                if _NOUN.fullmatch(words[j]):
                    if not any(_OTHER.fullmatch(x) for x in words[i + 1:j]):
                        return True
                    break
                if _OTHER.fullmatch(words[j]):
                    break
    return False


_WALLPAPER = re.compile(r"обои|обоев|рабоч\w+ стол\w*|wallpaper|на весь экран|полноэкранн\w*|full ?hd|fullhd|\b1920\b|\b2560\b|\b3840\b|\b4k\b|\b2k\b|монитор\w*|широкоформатн\w*")


def is_wallpaper(text: str) -> bool:
    """Просят большую широкую картинку (обои на рабочий стол): рисуется в родном широком размере, затем увеличивается."""
    return bool(_WALLPAPER.search(norm(text)))


def wallpaper_target(text: str) -> tuple[int, int]:
    """Итоговый размер обоев: 1920×1080 по умолчанию, «2k» — 2560×1440, «4k» — 3840×2160."""
    t = norm(text)
    if re.search(r"\b4k\b|\b3840\b|\b2160\b|ultra ?hd", t):
        return 3840, 2160
    if re.search(r"\b2k\b|\b2560\b|\b1440\b|qhd", t):
        return 2560, 1440
    return 1920, 1080


def pick_size(text: str, default: int = 768) -> tuple[int, int]:
    t = norm(text)
    if is_wallpaper(t) or re.search(r"горизонтал|широк|16 ?[:х x] ?9|баннер|пейзаж|панорам", t):
        return 1024, 576
    if re.search(r"аватар|юзерпик|userpic", t):
        return 1024, 1024                                         # аватарка — квадрат
    if re.search(r"вертикал|постер|портрет|9 ?[:х x] ?16|в полный рост|телефон|персонаж|девушк|девочк|парн|парен|мальчик|аниме", t):
        return 768, 1024                                          # персонаж лучше получается на вертикальном холсте
    return max(default, 1024), max(default, 1024)


# ---------------------------------------------------------------- описание для генератора
def prompt_request(user_text: str, previous: str = "") -> list[dict]:
    """Сообщения модели: переписать просьбу в английское описание для генератора картинок.
    previous — описание прошлой картинки: если пользователь просит её изменить, берём его за основу."""
    sysmsg = prompts.IMAGE_WRITER_SYSTEM + prompts.forbidden_inline(prompts.FORBIDDEN_IMAGE_WRITER)
    user = user_text.strip()[:1500]
    if previous:
        user = prompts.fill(prompts.IMAGE_WRITER_EDIT, previous=previous[:700], request=user)
    return [{"role": "system", "content": sysmsg}, {"role": "user", "content": user}]


ANIME = re.compile(r"аниме|anime|манга|manga")
# Теги стилей, «хвост» качества и негативные промпты лежат в prompts.py (раздел 7.2–7.3)
ANIME_TAGS, ANIME_TAIL = prompts.ANIME_TAGS, prompts.ANIME_TAIL
NEGATIVE, NEGATIVE_ANIME = prompts.NEGATIVE, prompts.NEGATIVE_ANIME
STYLES, PRESETS = prompts.STYLES, prompts.PRESETS


def _have(prompt: str) -> set[str]:
    return {re.sub(r"\s+", " ", t).strip().lower() for t in re.sub(r"[()]|:\d+(?:\.\d+)?", "", prompt).split(",") if t.strip()}


def style_prompt(prompt: str, user_text: str, force: bool = False) -> str:
    """Фирменный стиль Карины: теги стиля (anime screencap, cel shading, clean lineart …) добавляются в начало, если их там ещё нет.
    Делается всегда, а не «по настроению модели», иначе стиль «плывёт» от картинки к картинке. force — стиль нужен, хотя слова «аниме» в просьбе нет."""
    if not (force or ANIME.search(norm(user_text))):
        return prompt
    have = _have(prompt)
    missing = [t for t in prompts.STYLE_CORE if t.lower() not in have]
    return ", ".join(missing + [prompt]) if missing else prompt


def finish_prompt(prompt: str, user_text: str, force: bool = False) -> str:
    """Стили/пресеты из просьбы + хвост стиля для аниме (фоны, мягкие тени ячеек, яркие цвета)."""
    t = norm(user_text)
    extra, flat_off = [], False
    for pat, tags, drop in STYLES:
        if re.search(pat, t) and tags.split(",")[0] not in prompt.lower():
            extra.append(tags)
            flat_off = flat_off or drop
    for pat, tags in PRESETS:
        if re.search(pat, t) and tags.split(",")[0] not in prompt.lower():
            extra.append(tags)
    if flat_off:
        prompt = re.sub(r"(?:anime screencap|anime coloring|cel shading|flat colors?|2D|clean lineart|shiny hair),?\s*", "", prompt)
    out = prompt.rstrip(" ,.")
    if extra:
        out += ", " + ", ".join(extra)
    if (force or ANIME.search(t)) and not flat_off:
        have = _have(out)
        tail = [x for x in prompts.STYLE_TAIL_TAGS if x.lower() not in have]
        if tail:
            out += ", " + ", ".join(tail)
    return out[:1100]


def negative_for(text: str) -> str:
    return NEGATIVE_ANIME if ANIME.search(norm(text)) else NEGATIVE


def pick_models(text: str) -> tuple[str, ...]:
    """Модели Pollinations по порядку: для аниме — специальная, затем обычная (если первой нет, берётся следующая)."""
    return ("flux-anime", "flux") if ANIME.search(norm(text)) else ("flux",)


def clean_prompt(raw: str, fallback: str) -> str:
    """Ответ модели → одна строка описания. Если модель ответила мусором (пусто, русский, слишком длинно) — используем исходную просьбу."""
    s = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.S)
    s = re.sub(r"^\s*(?:prompt|промпт|описание)\s*:\s*", "", s.strip(), flags=re.I)
    s = s.strip().replace("`", "").strip("\"'«»").replace("\n", " ")
    s = re.sub(r"\s+", " ", s)
    if len(s) < 8:
        return fallback.strip()[:400]
    return s[:700]


# Если текстовая модель слабая или не отвечает, описание собираем сами по словам запроса: так аниме рисуется с любой моделью.
_RU_TAGS = [
    (r"девушк|девочк|девуш|женщин|школьниц", "1girl"), (r"парн|парен|мальчик|мужчин|юнош", "1boy"),
    (r"бел\w+ волос|седы\w* волос", "white hair"), (r"черн\w+ волос|темн\w+ волос", "black hair"), (r"светл\w+ волос|блонд|золот\w+ волос", "blonde hair"),
    (r"красн\w+ волос|рыж\w+", "red hair"), (r"розов\w+ волос", "pink hair"), (r"син\w+ волос|голуб\w+ волос", "blue hair"),
    (r"серебр\w+ волос", "silver hair"), (r"каштанов\w+|коричнев\w+ волос", "brown hair"), (r"фиолетов\w+ волос", "purple hair"),
    (r"длинн\w+ волос", "long hair"), (r"коротк\w+ волос|каре", "short hair"), (r"хвостик", "ponytail"), (r"двумя хвост|twin", "twintails"),
    (r"голуб\w+ глаз|син\w+ глаз", "blue eyes"), (r"красн\w+ глаз", "red eyes"), (r"зелен\w+ глаз|зелён\w+ глаз", "green eyes"),
    (r"фиолетов\w+ глаз", "purple eyes"), (r"золот\w+ глаз|желт\w+ глаз", "yellow eyes"), (r"карие глаз|коричнев\w+ глаз", "brown eyes"),
    (r"школьн\w+ форм", "school uniform"), (r"матрос", "serafuku"), (r"кимоно", "kimono"), (r"горничн", "maid outfit"), (r"очк", "glasses"),
    (r"плащ|капюшон", "hooded cloak"), (r"кошач\w+ уш|неко", "cat ears"), (r"катан|меч", "katana"), (r"улыб", "smile"), (r"груст", "sad"),
    (r"злая|злой|сердит", "angry"), (r"смущ", "blush"), (r"в лесу|лес", "forest"), (r"ноч", "night, moon"), (r"город", "city"),
    (r"пляж|море", "beach, ocean"), (r"класс", "classroom"), (r"сакур", "cherry blossoms"), (r"дожд", "rain"), (r"зим|снег", "snow"),
    (r"в полный рост", "full body"),
]


def ru_prompt(text: str) -> str:
    """Русская просьба → набор английских тегов (запасной путь, если модель не смогла написать описание)."""
    t = norm(text)
    tags = []
    for pat, tag in _RU_TAGS:
        if re.search(pat, t) and tag not in tags:
            tags.append(tag)
    if not any(x in tags for x in ("1girl", "1boy")):
        tags.insert(0, "1girl")
    if "full body" not in tags:
        tags.append("portrait, upper body, looking at viewer")
    return ("anime illustration, 2D, cel shading, flat colors, lineart, detailed anime eyes, " + ", ".join(tags))[:700]


def has_cyrillic(s: str) -> bool:
    return bool(re.search(r"[а-яё]", s or "", re.I))


def file_stem(text: str) -> str:
    """Имя файла по просьбе: «Картинка — белые волосы». Только буквы и цифры."""
    words = re.findall(r"[\w]+", re.sub(r"^(?:нарисуй|сделай|создай|сгенерируй)\w*\s+", "", norm(text)))
    stem = " ".join(w for w in words if len(w) > 2)[:40].strip()
    return "Картинка" + (f" - {stem}" if stem else "")


# ---------------------------------------------------------------- проверка полученного файла
def sniff(data: bytes) -> str:
    """→ "png" | "jpg" | "webp" | "gif" | "" по сигнатуре файла."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return ""


def _check(data: bytes, who: str) -> tuple[bytes, str]:
    if len(data) > MAX_BYTES:
        raise ImageError(f"{who} прислал слишком большой файл.")
    ext = sniff(data)
    if not ext:
        hint = data[:120].decode("utf-8", "replace").strip().replace("\n", " ")
        raise ImageError(f"{who} вернул не картинку" + (f": «{hint}»" if hint else "") + ".")
    return data, ext


# ---------------------------------------------------------------- запросы
def _http(req: urllib.request.Request, timeout: int = TIMEOUT, stop: threading.Event | None = None) -> bytes:
    """Запрос с понятными ошибками и возможностью остановить ожидание кнопкой «Стоп»."""
    box: dict = {}

    host = (urllib.parse.urlsplit(req.full_url).hostname or "").lower()
    local = host in ("localhost", "::1") or host.startswith(("127.", "10.", "192.168.")) or re.match(r"^172\.(1[6-9]|2\d|3[01])\.", host) is not None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if local else urllib.request.build_opener()      # свой сервер — напрямую, мимо системного прокси

    def work():
        try:
            with opener.open(req, timeout=timeout) as r:
                box["data"] = r.read(MAX_BYTES + 1)
        except Exception as e:           # разбираем ниже, в основном потоке
            box["err"] = e
    t = threading.Thread(target=work, daemon=True, name="karina-image")
    t.start()
    while t.is_alive():
        t.join(0.2)
        if stop is not None and stop.is_set():
            raise ImageError("остановлено")
    e = box.get("err")
    if e is None:
        return box.get("data", b"")
    if isinstance(e, urllib.error.HTTPError):
        body = ""
        try:
            body = e.read(300).decode("utf-8", "replace").strip()
        except Exception:
            pass
        if e.code in (401, 403):
            raise ImageError(f"сервис не пускает ({e.code}): нужен ключ или он не доступен из вашей страны. Можно подключить свой сервер в «Настройки → Изображения».")
        if e.code == 429:
            raise ImageError("сервис просит подождать (слишком много запросов) — попробуйте через минуту.")
        raise ImageError(f"сервис ответил ошибкой {e.code}" + (f": {body[:120]}" if body else ""))
    if isinstance(e, (urllib.error.URLError, TimeoutError, OSError)):
        why = getattr(e, "reason", e)
        raise ImageError(f"нет связи с сервисом картинок ({why}). Проверьте интернет или адрес сервера в «Настройки → Изображения».")
    raise ImageError(f"{e.__class__.__name__}: {e}")


def _join(base: str, path: str) -> str:
    base = (base or "").strip().rstrip("/")
    if not re.match(r"^https?://", base, re.I):
        raise ImageError("в «Настройки → Изображения» не указан адрес сервера (например, http://127.0.0.1:7860).")
    return base + path


def via_pollinations(prompt: str, size: tuple[int, int], seed: int, key: str = "", stop=None, models: tuple[str, ...] = ("flux",), negative: str = "") -> tuple[bytes, str]:
    last: Exception | None = None
    for model in models:
        params = {"width": size[0], "height": size[1], "seed": seed, "nologo": "true", "model": model}
        if negative:
            params["negative_prompt"] = negative
        q = urllib.parse.urlencode(params)
        for tpl in POLLINATIONS_URLS:
            url = tpl.format(prompt=urllib.parse.quote(prompt[:900], safe="")) + "?" + q
            h = dict(UA)
            if key:
                h["Authorization"] = "Bearer " + key          # с ключом (бесплатная регистрация на pollinations.ai) бесплатный водяной знак не ставится
            try:
                return _check(_http(urllib.request.Request(url, headers=h), stop=stop), "Pollinations")
            except ImageError as e:
                if str(e) == "остановлено":
                    raise
                last = e
    raise last or ImageError("Pollinations не ответил")


def via_sd(prompt: str, size: tuple[int, int], seed: int, url: str, stop=None, negative: str = "") -> tuple[bytes, str]:
    body = {"prompt": prompt, "negative_prompt": negative or NEGATIVE,
            "width": size[0], "height": size[1], "steps": 28, "cfg_scale": 7, "seed": seed, "sampler_name": "Euler a"}
    req = urllib.request.Request(_join(url, "/sdapi/v1/txt2img"), data=json.dumps(body).encode("utf-8"), headers={**UA, "Content-Type": "application/json"})
    raw = _http(req, stop=stop)
    try:
        imgs = json.loads(raw.decode("utf-8")).get("images") or []
        data = base64.b64decode(imgs[0].split(",", 1)[-1])
    except (ValueError, IndexError, KeyError, AttributeError):
        raise ImageError("сервер Stable Diffusion вернул неожиданный ответ — проверьте адрес и что он запущен с ключом --api.")
    return _check(data, "Сервер Stable Diffusion")


def via_openai(prompt: str, size: tuple[int, int], url: str, key: str, model: str, stop=None) -> tuple[bytes, str]:
    body: dict = {"prompt": prompt, "n": 1, "size": f"{size[0]}x{size[1]}", "response_format": "b64_json"}
    if model:
        body["model"] = model
    h = {**UA, "Content-Type": "application/json"}
    if key:
        h["Authorization"] = "Bearer " + key
    base = (url or "").strip().rstrip("/")
    path = "/images/generations" if base.endswith("/v1") else "/v1/images/generations"
    raw = _http(urllib.request.Request(_join(url, path), data=json.dumps(body).encode("utf-8"), headers=h), stop=stop)
    try:
        item = json.loads(raw.decode("utf-8"))["data"][0]
    except (ValueError, IndexError, KeyError, TypeError):
        raise ImageError("сервер картинок вернул неожиданный ответ.")
    if item.get("b64_json"):
        return _check(base64.b64decode(item["b64_json"]), "Сервер картинок")
    if str(item.get("url", "")).startswith(("http://", "https://")):
        return _check(_http(urllib.request.Request(item["url"], headers=UA), stop=stop), "Сервер картинок")
    raise ImageError("сервер картинок не прислал изображение.")


def via_cloudflare(prompt: str, account: str, token: str, seed: int, model: str = CLOUDFLARE_MODEL, stop=None) -> tuple[bytes, str]:
    """Cloudflare Workers AI: FLUX.1 schnell, ответ — base64 JPEG в result.image."""
    account = (account or "").strip()
    token = (token or "").strip()
    if not account or not token:
        raise ImageError("для Cloudflare Workers AI нужны Account ID и API token в «Настройки → Изображения».")
    if not (prompt or "").strip():
        raise ImageError("Cloudflare Workers AI: описание картинки не может быть пустым.")
    url = CLOUDFLARE_URL.format(account=urllib.parse.quote(account, safe=""), model=urllib.parse.quote(model or CLOUDFLARE_MODEL, safe="/@.-"))
    body = {"prompt": prompt[:2048], "seed": seed, "steps": 4}     # 4 шага — значение по умолчанию; максимум 8, лимит ~173 картинки/день
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                 headers={**UA, "Content-Type": "application/json", "Authorization": "Bearer " + token})
    raw = _http(req, stop=stop)
    try:
        res = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise ImageError("Cloudflare Workers AI вернул не JSON — проверьте Account ID и token.")
    if not res.get("success", True):
        errs = res.get("errors") or []
        msg = "; ".join(str(e.get("message", e))[:120] for e in errs if isinstance(e, dict))
        raise ImageError("Cloudflare Workers AI: " + (msg or "ошибка запроса") + ".")
    data = base64.b64decode((((res.get("result") or {}).get("image")) or ""), validate=True)
    return _check(data, "Cloudflare Workers AI")


def local_plan(cfg, model_id: str = "") -> dict:
    """План рисования встроенной моделью (режим памяти, размер, шаги) по настройкам «Мощность рисования» и железу."""
    from . import imgpower, localimg
    return imgpower.plan(cfg, localimg.pick_installed(model_id))


def settings(cfg) -> dict:
    c = (cfg.get("images", {}) or {}) if cfg is not None else {}
    prov = c.get("provider") if c.get("provider") in PROVIDERS else "auto"
    return {"provider": prov, "url": str(c.get("url") or "").strip(), "key": str(c.get("key") or ""), "model": str(c.get("model") or "").strip(),
            "size": int(c.get("size") or 768), "local_model": str(c.get("local_model") or "").strip(),
            "account_id": str(c.get("account_id") or "").strip(), "cf_token": str(c.get("cf_token") or "").strip(),
            "cf_model": str(c.get("cf_model") or "").strip() or CLOUDFLARE_MODEL}


def _is_anime(text: str) -> bool:
    return bool(ANIME.search(norm(text)))


def chain(cfg, request: str = "") -> list[str]:
    """Кто рисует по порядку: если первый не смог, пробуем следующего. Pollinations — запасной."""
    from . import localimg
    s = settings(cfg)
    p = s["provider"]
    if p != "auto":
        return [p] + (["pollinations"] if p == "local" else [])
    out = []
    if localimg.ready():
        out.append("local")
    general = bool((localimg.pick_installed(s["local_model"]) or {}).get("general"))      # универсальная модель (FLUX.2) рисует и не аниме
    if s["url"]:
        out.append("sd")
    if s["account_id"] and s["cf_token"]:
        out.append("cloudflare")                                   # бесплатные нейроны Cloudflare: перед платным/лимитированным запасным
    out.append("pollinations")
    if "local" in out and not general and not _is_anime(request) and "pollinations" in out:
        out.remove("local")                                       # обычные картинки (не аниме) лучше у Flux; встроенный — запасной
        out.append("local")
    return out


def provider_name(cfg, request: str = "") -> str:
    return chain(cfg, request)[0]


def generate(cfg, prompt: str, size: tuple[int, int] = (768, 768), seed: int | None = None, stop: threading.Event | None = None,
             request: str = "", progress=None) -> tuple[bytes, str, str]:
    """→ (байты картинки, расширение, кто нарисовал). Бросает ImageError с понятной причиной."""
    s = settings(cfg)
    seed = random.randint(1, 2**31 - 1) if seed is None else seed
    neg = negative_for(request or prompt)
    last: Exception | None = None
    for p in chain(cfg, request):
        try:
            if p == "local":
                from . import localimg
                try:
                    data, ext = localimg.generate(prompt, size, seed, s["local_model"], "", stop, plan=local_plan(cfg, s["local_model"]), progress=progress)
                except localimg.LocalImgError as e:
                    raise ImageError(str(e))
            elif p == "pollinations":
                models = pick_models(request or prompt)
                if s["model"]:                                    # своя модель из настроек пробуется первой
                    models = (s["model"],) + tuple(m for m in models if m != s["model"])
                data, ext = via_pollinations(prompt, size, seed, s["key"], stop, models, neg)
            elif p == "sd":
                data, ext = via_sd(prompt, size, seed, s["url"], stop, neg)
            elif p == "cloudflare":
                data, ext = via_cloudflare(prompt, s["account_id"], s["cf_token"], seed, s["cf_model"], stop)
            else:
                data, ext = via_openai(prompt, size, s["url"], s["key"], s["model"], stop)
            return data, ext, PROVIDER_LABEL[p]
        except ImageError as e:
            if str(e) == "остановлено":
                raise
            last = e
    raise last or ImageError("нечем рисовать")
