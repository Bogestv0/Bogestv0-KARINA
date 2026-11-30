"""Безопасная запись файлов и откат к предыдущей версии."""
import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from karina.coder import Workspace


class AtomicWrite(unittest.TestCase):
    def test_backup_and_restore_after_patch(self):
        root = Path(tempfile.mkdtemp())
        ws = Workspace(root)
        ws.write("a.py", "x = 1\n")
        ws.write("a.py", "x = 2\n")
        ws.edit("a.py", "<<<<<<< НАЙТИ\nx = 2\n=======\nx = 3\n>>>>>>> ЗАМЕНА")
        self.assertEqual((root / "a.py").read_text(encoding="utf-8"), "x = 3\n")
        key = (root / ".karina" / "backups" / "a.py.bak")
        self.assertTrue(key.is_file())
        self.assertEqual(key.read_text(encoding="utf-8"), "x = 2\n")   # копия перед правкой, не самая первая
        self.assertTrue(ws.restore("a.py"))
        self.assertEqual((root / "a.py").read_text(encoding="utf-8"), "x = 2\n")
        self.assertNotIn("a.py.bak", [r for r, _ in ws.listing()])      # скрытая папка не рабочий файл

    def test_restore_without_backup_is_safe(self):
        root = Path(tempfile.mkdtemp())
        ws = Workspace(root)
        ws.write("a.py", "данные\n")
        self.assertFalse(ws.restore("b.py"))                            # файла и копии нет
        self.assertFalse(ws.restore("a.py"))                            # копии ещё нет
        self.assertEqual((root / "a.py").read_text(encoding="utf-8"), "данные\n")

    def test_no_temporary_files_left(self):
        root = Path(tempfile.mkdtemp())
        ws = Workspace(root)
        ws.write("папка/b.py", "текст\n")
        self.assertEqual([p.name for p in root.rglob("*.karina-tmp")], [])
        self.assertEqual((root / "папка" / "b.py").read_text(encoding="utf-8"), "текст\n")


if __name__ == "__main__":
    unittest.main()
