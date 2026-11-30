"""Отчёт последнего прогона и напоминание о непрочитанных файлах."""
import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from karina import coder, projectreport
from karina.config import Config
from karina.coder import CoderService, Workspace


class Report(unittest.TestCase):
    def test_write_summary_load(self):
        root = Path(tempfile.mkdtemp())
        self.assertEqual(projectreport.summary(root), "")
        self.assertTrue(projectreport.write(root, verdict="Проверка прошла (код 0)", changes=[{"path": "a.py", "kind": "edit", "added": 2, "removed": 1}],
                                            read=["a.py"], unread=["README.md"], ecc={"review": "ок"}, security="без находок"))
        self.assertEqual(projectreport.summary(root), "Проверка прошла (код 0)")
        text = projectreport.load(root)
        for part in ("a.py", "+2 −1", "README.md", "ревью — есть", "без находок"):
            self.assertIn(part, text)
        self.assertEqual([r for r, _ in Workspace(root).listing()], [])             # отчёт не рабочий файл

    def test_old_report_reaches_new_chat(self):
        root = Path(tempfile.mkdtemp())
        projectreport.write(root, verdict="Последняя проверка не прошла")
        msg = coder.first_message("Продолжай", Workspace(root), [])
        self.assertIn("Последний прогон Кодера в этом проекте", msg)
        self.assertIn("Последняя проверка не прошла", msg)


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
    def test_unread_reminder_and_report_after_work(self):
        tmp = Path(tempfile.mkdtemp())
        cfg = Config(tmp / "c.json")
        cfg.update({"coder": {"run": True, "max_steps": 8}})
        model = Scripted(['[[ЗАПИСАТЬ: a.py]]\nprint(1)\n[[/ЗАПИСАТЬ]]\n[[ГОТОВО]]готово[[/ГОТОВО]]'])
        events = []
        svc = CoderService(cfg, FakeBrain(model), events.append, projects_dir=tmp / "Проекты")
        out = svc.start("Сделай a.py", [], wait=True)
        self.assertTrue(out["ok"])
        unread = [e for e in events if e.get("stage") == "unread"]
        self.assertEqual(len(unread), 1)
        self.assertIn("Не открывала", unread[0]["text"])
        done = [e for e in events if e["type"] == "coder_done"][0]
        self.assertIn("Не открывала", done["unread_note"])
        proj = tmp / "Проекты" / out["project"]
        self.assertIn("a.py", projectreport.load(proj))
        self.assertEqual(projectreport.summary(proj), done["verdict"])

    def test_no_reminder_when_nothing_changed(self):
        tmp = Path(tempfile.mkdtemp())
        cfg = Config(tmp / "c.json")
        cfg.update({"coder": {"run": True, "max_steps": 8}})
        model = Scripted(['[[ГОТОВО]]ничего не меняла[[/ГОТОВО]]'])
        events = []
        svc = CoderService(cfg, FakeBrain(model), events.append, projects_dir=tmp / "Проекты")
        svc.start("Посмотри", [], wait=True)
        self.assertFalse(any(e.get("stage") == "unread" for e in events))


if __name__ == "__main__":
    unittest.main()
