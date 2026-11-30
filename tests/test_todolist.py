"""Видимый чек-лист задач в ленте Кодера и снимок проекта до задачи."""
import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from karina import coder
from karina.config import Config
from karina.coder import CoderService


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


class Tasks(unittest.TestCase):
    def test_parse(self):
        p = coder.parse("Думаю.\n[[ЗАДАЧИ]]\n[ ] прочитать\n1. [x] исправить [[/ЗАДАЧИ]]\n[[ГОТОВО]]готово[[/ГОТОВО]]")
        self.assertEqual(p["tasks"], [{"done": False, "text": "прочитать"}, {"done": True, "text": "исправить"}])
        self.assertEqual(p["say"], "Думаю.")
        self.assertEqual(p["actions"], [])

    def test_events_and_checkpoint(self):
        tmp = Path(tempfile.mkdtemp())
        cfg = Config(tmp / "c.json")
        cfg.update({"coder": {"run": False, "plan": False, "max_steps": 5}, "ecc": {"enabled": False}})
        backend = Scripted([
            '[[ЗАДАЧИ]]\n[ ] прочитать\n[ ] записать\n[[/ЗАДАЧИ]]\n[[ЗАПИСАТЬ: a.py]]\nx = 1\n[[/ЗАПИСАТЬ]]',
            '[[ЗАДАЧИ]]\n[x] прочитать\n[x] записать\n[[/ЗАДАЧИ]]\n[[ГОТОВО]]готово[[/ГОТОВО]]',
        ])
        events = []
        svc = CoderService(cfg, FakeBrain(backend), events.append, projects_dir=tmp / "Проекты")
        out = svc.start("Сделай файл", [], wait=True)
        self.assertTrue(out["ok"])
        task_events = [e for e in events if e.get("kind") == "tasks"]
        self.assertEqual(len(task_events), 2)
        self.assertEqual([t["done"] for t in task_events[0]["items"]], [False, False])
        self.assertEqual([t["done"] for t in task_events[-1]["items"]], [True, True])
        self.assertTrue(svc.last["result"]["checkpoint"])
        self.assertTrue(any(e.get("kind") == "checkpoint" for e in events))


if __name__ == "__main__":
    unittest.main()
