"""Эстафета моделей OpenCode: зрение → два кодера → выбор судьи → проверка."""
import json

from karina import opencode
from karina.config import DEFAULTS


def test_defaults_and_model_selection():
    o = DEFAULTS["opencode"]
    assert o["relay_analyzer"] == "nemotron-3.5-super-vl"
    assert o["relay_coders"] == ["flint-40b", "mimo-v2.6-flash"]
    assert o["relay_judge"] == "big-pickle"
    assert any(m["id"] == o["relay_analyzer"] and m.get("vision") for m in opencode.MODELS)


def test_image_url_accepts_data_url_and_bytes():
    import base64
    assert opencode._image_url("data:image/png;base64,AAAA") == "data:image/png;base64,AAAA"
    assert opencode._image_url(b"\x89PNG") == "data:image/png;base64," + base64.b64encode(b"\x89PNG").decode()


def test_relay_uses_judge_choice(monkeypatch):
    cfg = {"opencode": {"enabled": True, "model": "big-pickle",
                        "url": "http://127.0.0.1:11434"}}
    client = opencode.OpenCodeClient(cfg)

    def fake_chat(messages, **kw):
        system = messages[0]["content"]
        if system == opencode.PROMPT_ANALYZER:
            return "Нашёл обрезку RAM и лишний GPU"
        if system == opencode.PROMPT_CODER:
            return "Правка Flint" if kw.get("model") == "flint-40b" else "Правка MiMo"
        if system == opencode.PROMPT_JUDGE and "Варианты" in messages[1]["content"]:
            return json.dumps({"chosen": "flint-40b", "reason": "полнее исправил", "score": 9})
        return "Проверено: обрезки нет"

    monkeypatch.setattr(client, "chat", fake_chat)
    r = client.relay("Исправь плашку", image="data:image/png;base64,AAAA")

    assert r["ok"] is True
    assert r["chosen"] == "flint-40b"
    assert r["chosen_title"] == "Flint 40B"
    assert r["analysis"].startswith("Нашёл обрезку")
    assert len(r["candidates"]) == 2
    assert [s["key"] for s in r["stages"]] == ["analysis", "coders", "verification"]
    assert r["final"] == "Правка Flint"
    assert r["verification"].startswith("Проверено")


def test_relay_rejects_empty_request():
    cfg = {"opencode": {"enabled": True, "model": "big-pickle",
                        "url": "http://127.0.0.1:11434"}}
    client = opencode.OpenCodeClient(cfg)
    r = client.relay("")
    assert r["ok"] is False and r["error"]
