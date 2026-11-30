"""Рецепты /имя: короткий вызов длинной инструкции, без хуков и внешних агентов."""
import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from karina import recepts


class Recepts(unittest.TestCase):
    def test_builtin_expand_and_unknown(self):
        root = Path(tempfile.mkdtemp())
        text = recepts.expand("/review", root)
        self.assertIn("Ничего не записывай", text)
        self.assertEqual(recepts.expand("Обычный вопрос", root), "Обычный вопрос")
        self.assertEqual(recepts.expand("/нет-такого", root), "/нет-такого")
        self.assertIn("Дополнение пользователя: только main.py", recepts.expand("/review только main.py", root))

    def test_custom_recipe_overrides_and_safe_names(self):
        root = Path(tempfile.mkdtemp())
        ok, err = recepts.save(root, "review", "# Проверка по-своему\nСделай вот так")
        self.assertTrue(ok, err)
        self.assertIn("Проверка по-своему", recepts.body(root, "/review"))
        items = recepts.list_all(root)
        self.assertEqual([x for x in items if x["name"] == "/review"][0]["source"], "project")
        self.assertFalse(recepts.save(root, "../bad", "текст")[0])
        self.assertFalse(recepts.save(root, "a/b", "текст")[0])
        self.assertEqual(recepts.body(root, "../bad"), "")


if __name__ == "__main__":
    unittest.main()
