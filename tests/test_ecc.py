"""ECC-цикл Кодера: блоки ревью/проверки, совместимость с командами и всеми моделями."""
import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from karina import coder, ecc
from karina.config import Config
from karina.coder import CoderService


class Blocks(unittest.TestCase):
    def test_extract_ru(self):
        text = "Проверила.\n[[РЕВЬЮ]]Есть лишний импорт, убрала.[[/РЕВЬЮ]]\n[[ПРОВЕРКА]]pytest -q: 3 passed[[/ПРОВЕРКА]]\n[[ГОТОВО]]Итог[[/ГОТОВО]]"
        clean, found = ecc.extract(text)
        self.assertEqual(found, {"review": "Есть лишний импорт, убрала.", "verify": "pytest -q: 3 passed"})
        self.assertEqual(clean, "Проверила.\n\n[[ГОТОВО]]Итог[[/ГОТОВО]]")

    def test_extract_en_and_unclosed(self):
        clean, found = ecc.extract("[[REVIEW]]looked at diff[[/REVIEW]][[VERIFY]]ran node test.js")
        self.assertEqual(found["review"], "looked at diff")
        self.assertEqual(found["verify"], "ran node test.js")
        self.assertNotIn("REVIEW", clean)

    def test_absent_blocks(self):
        clean, found = ecc.extract("Просто ответ")
        self.assertEqual((clean, found), ("Просто ответ", {"review": None, "verify": None}))

    def test_parse_keeps_coder_commands(self):
        p = coder.parse("Пишу.\n[[ЗАПИСАТЬ: a.py]]\nprint(1)\n[[/ЗАПИСАТЬ]]\n[[РЕВЬЮ]]ок[[/РЕВЬЮ]]\n[[ПРОВЕРКА]]python a.py → 1[[/ПРОВЕРКА]]\n[[ГОТОВО]]готово[[/ГОТОВО]]")
        self.assertEqual(p["actions"], [("write", "a.py", "print(1)\n")])
        self.assertEqual(p["done"], "готово")
        self.assertEqual((p["review"], p["verify"]), ("ок", "python a.py → 1"))
        self.assertEqual(p["say"], "Пишу.")

    def test_live_stage(self):
        self.assertEqual(ecc.stage("[[ЗАПУСТИТЬ: python a.py]]"), "🧪 ECC · тест")
        self.assertEqual(ecc.stage("текст\n[[РЕВЬЮ]]"), "🔎 ECC · ревью")
        self.assertEqual(ecc.stage("[[ПРОВЕРКА]]"), "✅ ECC · проверка")
        self.assertEqual(ecc.stage("обычный текст"), "")

    def test_activity_entries(self):
        self.assertEqual([e["stage"] for e in ecc.activity("р", "п")], ["review", "verify"])


class Prompt(unittest.TestCase):
    def test_system_prompt_toggle(self):
        self.assertIn("ECC-цикл KARINA", coder.system_prompt(True))
        self.assertNotIn("ECC-цикл KARINA", coder.system_prompt(True, ecc=False))
        self.assertNotIn("ECC-цикл KARINA", coder.system_prompt(True, phase="plan"))

    def test_settings_from_config(self):
        tmp = Path(tempfile.mkdtemp())
        cfg = Config(tmp / "c.json")
        svc = CoderService(cfg, None, lambda ev: None, projects_dir=tmp / "Проекты")
        self.assertTrue(svc.settings()["ecc"])
        cfg.update({"ecc": {"enabled": False}})
        self.assertFalse(svc.settings()["ecc"])


class Scripted:
    state = "ready"
    def __init__(self, replies): self.replies, self.seen = list(replies), []
    def chat(self, messages, max_tokens=0, temperature=0, on_delta=None, stop=None, **kw):
        self.seen.append(messages)
        return self.replies.pop(0)


class Choice:
    name, label = "local", "Тест"
    def __init__(self, backend): self.backend = backend


class FakeBrain:
    def __init__(self, backend): self.b = backend
    def choose(self, text, **kw): return Choice(self.b)


class Loop(unittest.TestCase):
    def test_review_and_verify_reach_chat(self):
        tmp = Path(tempfile.mkdtemp())
        cfg = Config(tmp / "c.json")
        cfg.update({"coder": {"run": True, "max_steps": 6}})
        model = Scripted([
            "[[ЗАПИСАТЬ: a.py]]\nprint(1)\n[[/ЗАПИСАТЬ]]\n[[ЗАПУСТИТЬ: python a.py]]",
            "[[РЕВЬЮ]]Всё минимально.[[/РЕВЬЮ]]\n[[ПРОВЕРКА]]python a.py: 1[[/ПРОВЕРКА]]\n[[ГОТОВО]]Готово: a.py[[/ГОТОВО]]",
        ])
        events = []
        svc = CoderService(cfg, FakeBrain(model), events.append, projects_dir=tmp / "Проекты")
        self.assertTrue(svc.start("Сделай a.py", [], wait=True)["ok"])
        done = [e for e in events if e["type"] == "coder_done"][0]
        self.assertEqual(done["ecc"]["review"], "Всё минимально.")
        self.assertEqual(done["ecc"]["verify"], "python a.py: 1")
        self.assertIn("security", done["ecc"])
        self.assertEqual([e.get("stage") for e in events if e.get("kind") == "ecc"], ["review", "verify", "security", "unread"])
        self.assertNotIn("[[РЕВЬЮ]]", done["summary"])
        self.assertIn("ECC-цикл KARINA", model.seen[0][0]["content"])   # правила получила любая модель

    def test_disabled_does_not_add_rules(self):
        tmp = Path(tempfile.mkdtemp())
        cfg = Config(tmp / "c.json")
        cfg.update({"coder": {"run": True, "max_steps": 6}, "ecc": {"enabled": False}})
        model = Scripted(["[[ЗАПИСАТЬ: a.py]]\nprint(1)\n[[/ЗАПИСАТЬ]]\n[[ГОТОВО]]готово[[/ГОТОВО]]"])
        events = []
        svc = CoderService(cfg, FakeBrain(model), events.append, projects_dir=tmp / "Проекты")
        svc.start("Сделай a.py", [], wait=True)
        self.assertNotIn("ECC-цикл KARINA", model.seen[0][0]["content"])


if __name__ == "__main__":
    unittest.main()
