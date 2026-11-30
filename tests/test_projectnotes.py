"""Память проекта: договорённости живут рядом с файлами и приходят в новый чат."""
import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from karina import coder, projectnotes
from karina.config import Config
from karina.coder import CoderService, Workspace


class Notes(unittest.TestCase):
    def test_add_load_dedup_and_limit(self):
        root = Path(tempfile.mkdtemp())
        self.assertEqual(projectnotes.load(root), "")
        self.assertFalse(projectnotes.add(root, "   "))
        self.assertTrue(projectnotes.add(root, "  не\n  трогать  input/  "))
        self.assertFalse(projectnotes.add(root, "не трогать input/"))
        self.assertEqual(projectnotes.load(root), "- не трогать input/")
        for i in range(40):
            projectnotes.add(root, f"правило {i}")
        rows = projectnotes.load(root).splitlines()
        self.assertEqual(len(rows), projectnotes.MAX_LINES)
        self.assertIn("- правило 39", rows)

    def test_notes_hide_from_project_files(self):
        root = Path(tempfile.mkdtemp())
        ws = Workspace(root)
        projectnotes.add(root, "не трогать input/")
        self.assertEqual([r for r, _ in ws.listing()], [])
        self.assertNotIn(".karina", ws.tree_text())

    def test_parse_and_first_message(self):
        p = coder.parse("Понял.\n[[ЗАПОМНИТЬ: без внешних библиотек]]\n[[ГОТОВО]]ок[[/ГОТОВО]]")
        self.assertEqual(p["actions"], [("remember", "без внешних библиотек", "")])
        self.assertEqual(p["say"], "Понял.")
        root = Path(tempfile.mkdtemp())
        projectnotes.add(root, "без внешних библиотек")
        msg = coder.first_message("Сделай ещё", Workspace(root), [])
        self.assertIn("Договорённости по этому проекту", msg)
        self.assertIn("без внешних библиотек", msg)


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
    def test_note_survives_new_chat(self):
        tmp = Path(tempfile.mkdtemp())
        cfg = Config(tmp / "c.json")
        cfg.update({"coder": {"run": True, "max_steps": 8}})
        first = Scripted([
            '[[ЗАПОМНИТЬ: все тесты через pytest]]\n[[ЗАПИСАТЬ: app.py]]\nprint(1)\n[[/ЗАПИСАТЬ]]\n[[ГОТОВО]]готово[[/ГОТОВО]]',
        ])
        events = []
        svc = CoderService(cfg, FakeBrain(first), events.append, projects_dir=tmp / "Проекты")
        out = svc.start("Первый разговор", [], wait=True)
        self.assertTrue(out["ok"])
        note_events = [e for e in events if e.get("stage") == "remember"]
        self.assertEqual(len(note_events), 1)
        self.assertIn("🧠 Запомнила", note_events[0]["text"])
        notes_file = tmp / "Проекты" / out["project"] / ".karina" / "notes.md"
        self.assertIn("все тесты через pytest", notes_file.read_text(encoding="utf-8"))

        second = Scripted(['[[ГОТОВО]]Помню[[/ГОТОВО]]'])
        svc2 = CoderService(cfg, FakeBrain(second), lambda e: None, projects_dir=tmp / "Проекты")
        out2 = svc2.start("Второй разговор, тот же проект", [], wait=True, project=out["project"])
        self.assertTrue(out2["resumed"])
        self.assertIn("все тесты через pytest", second.seen[0][1]["content"])
        self.assertIn("Договорённости по этому проекту", second.seen[0][1]["content"])


if __name__ == "__main__":
    unittest.main()
