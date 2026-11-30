"""Охотник за уязвимостями в ECC-ревью: локальный аудит без Docker и внешних агентов."""
import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from karina import coder, eccsec, prompts
from karina.config import Config
from karina.coder import CoderService, Runner


class Scan(unittest.TestCase):
    def test_dangerous_and_secrets(self):
        text = ('import subprocess\n'
                'api_key = "abcdef123456"\n'
                'q = "SELECT * FROM users WHERE id = " + uid\n'
                'obj = pickle.loads(data)\n'
                'print("hello")\n')
        found = eccsec.scan_text(text, "app.py")
        kinds = [f["kind"] for f in found]
        self.assertIn("запуск/сеть/файлы", kinds)
        self.assertIn("секрет в коде", kinds)
        self.assertIn("SQL-конкатенация", kinds)
        self.assertIn("dynamic code", kinds)
        self.assertTrue(all(f["file"] == "app.py" and f["line"] > 0 for f in found))

    def test_safe_code_is_clean(self):
        self.assertEqual(eccsec.scan_text('from pathlib import Path\nprint(Path("a.txt").read_text())\n', "a.py"), [])

    def test_workspace_skips_user_files_and_other_extensions(self):
        tmp = Path(tempfile.mkdtemp())
        ws = coder.Workspace(tmp)
        ws.write("app.py", 'api_key = "abcdef123456"\n')
        ws.write("notes.txt", 'password = "abcdef123456"\n')
        ws.write("data.json", '{"x": 1}')
        found = eccsec.scan_workspace(ws)
        self.assertEqual([f["file"] for f in found], ["app.py"])
        self.assertEqual(eccsec.scan_workspace(ws, only={"notes.txt"}), [])

    def test_one_source_of_blocking_rules(self):
        self.assertIs(coder.DANGEROUS, eccsec.DANGEROUS)
        tmp = Path(tempfile.mkdtemp())
        ws = coder.Workspace(tmp)
        ws.write("bad.py", "import subprocess\nsubprocess.run(['x'])\n")
        self.assertIn("запуск таких программ из Карины запрещён", eccsec.first_blocking(ws))
        self.assertIn("запуск таких программ из Карины запрещён", Runner(ws).check_code())
        ws.write("bad.py", "print(1)\n")
        self.assertEqual(eccsec.first_blocking(ws), "")

    def test_report_and_line(self):
        f = eccsec.scan_text('api_key = "abcdef123456"\n', "a.py")
        self.assertIn("a.py:1", eccsec.report(f))
        self.assertIn("секрет", eccsec.line(f))
        self.assertEqual(eccsec.line([]), "подозрительных мест не нашла")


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
    def test_audit_forces_fix_before_done(self):
        tmp = Path(tempfile.mkdtemp())
        cfg = Config(tmp / "c.json")
        cfg.update({"coder": {"run": True, "max_steps": 8}})
        model = Scripted([
            '[[ЗАПИСАТЬ: a.py]]\napi_key = "abcdef123456"\nprint(1)\n[[/ЗАПИСАТЬ]]\n[[ГОТОВО]]готово[[/ГОТОВО]]',
            '[[ЗАПИСАТЬ: a.py]]\nprint(1)\n[[/ЗАПИСАТЬ]]\n[[РЕВЬЮ]]секрет убран[[/РЕВЬЮ]]\n[[ПРОВЕРКА]]синтаксис проверен[[/ПРОВЕРКА]]\n[[ГОТОВО]]готово[[/ГОТОВО]]',
        ])
        events = []
        svc = CoderService(cfg, FakeBrain(model), events.append, projects_dir=tmp / "Проекты")
        self.assertTrue(svc.start("Сделай a.py", [], wait=True)["ok"])
        security_steps = [e for e in events if e.get("stage") == "security"]
        self.assertEqual(len(security_steps), 2)
        self.assertIn("1 находка", security_steps[0]["text"])
        self.assertIn("не нашла", security_steps[1]["text"])
        self.assertIn("аудит безопасности", model.seen[1][-1]["content"])
        done = [e for e in events if e["type"] == "coder_done"][0]
        self.assertIn("проверено", done["ecc"]["security"])
        self.assertIn("security", done["ecc"])

    def test_audit_can_be_disabled_with_ecc(self):
        tmp = Path(tempfile.mkdtemp())
        cfg = Config(tmp / "c.json")
        cfg.update({"coder": {"run": True, "max_steps": 8}, "ecc": {"enabled": False}})
        model = Scripted(['[[ЗАПИСАТЬ: a.py]]\napi_key = "abcdef123456"\n[[/ЗАПИСАТЬ]]\n[[ГОТОВО]]готово[[/ГОТОВО]]'])
        events = []
        svc = CoderService(cfg, FakeBrain(model), events.append, projects_dir=tmp / "Проекты")
        svc.start("Сделай a.py", [], wait=True)
        self.assertFalse(any(e.get("stage") == "security" for e in events))


if __name__ == "__main__":
    unittest.main()
