"""Правила проекта: пользователь пишет их сам, Карина видит в новом чате."""
import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from karina import coder, projectrules
from karina.coder import Workspace


class Rules(unittest.TestCase):
    def test_save_load_and_hidden(self):
        root = Path(tempfile.mkdtemp())
        self.assertEqual(projectrules.load(root), "")
        self.assertTrue(projectrules.save(root, "  тесты только через pytest\n"))
        self.assertEqual(projectrules.load(root), "тесты только через pytest")
        self.assertEqual((root / ".karina" / "правила.md").name, "правила.md")
        self.assertEqual([r for r, _ in Workspace(root).listing()], [])

    def test_first_message_priority(self):
        root = Path(tempfile.mkdtemp())
        projectrules.save(root, "не трогать config.py")
        msg = coder.first_message("Почини", Workspace(root), [])
        self.assertIn("Правила пользователя для этого проекта", msg)
        self.assertIn("не трогать config.py", msg)
        self.assertLess(msg.index("Правила пользователя"), len(msg))


if __name__ == "__main__":
    unittest.main()
