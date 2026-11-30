"""Откат всего прогона: снимок до задачи и возврат проекта к нему."""
import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from karina import checkpoints, projectrules
from karina.coder import Workspace


class Checkpoints(unittest.TestCase):
    def test_restore_all(self):
        root = Path(tempfile.mkdtemp())
        (root / "main.py").write_text("print(1)\n", encoding="utf-8")
        ws = Workspace(root)
        cid = checkpoints.create(root, [r for r, _ in ws.listing()], "задача")
        self.assertTrue(cid)
        self.assertEqual(checkpoints.latest(root), cid)
        ws.write("main.py", "print(2)\n")
        ws.write("extra.py", "new\n")
        (root / ".karina" / "правила.md").parent.mkdir(exist_ok=True)
        projectrules.save(root, "тесты через pytest")
        res = checkpoints.restore(root, cid)
        self.assertTrue(res["ok"])
        self.assertEqual((root / "main.py").read_text(encoding="utf-8"), "print(1)\n")
        self.assertFalse((root / "extra.py").exists())
        self.assertIn("тесты через pytest", projectrules.load(root))
        self.assertEqual(checkpoints.info(root, cid)["label"], "задача")

    def test_missing_and_diff(self):
        root = Path(tempfile.mkdtemp())
        self.assertFalse(checkpoints.restore(root)["ok"])
        ws = Workspace(root)
        ws.write("a.py", "x = 1\n")
        self.assertEqual(ws.diff("a.py"), "")
        ws.write("a.py", "x = 2\n")
        d = ws.diff("a.py")
        self.assertIn("-x = 1", d)
        self.assertIn("+x = 2", d)


if __name__ == "__main__":
    unittest.main()
