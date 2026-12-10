"""配置模块单元测试。"""

import json
import tempfile
import unittest
from pathlib import Path

from mdflow.config import Config, MASK, THEMES, deep_merge


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "config.json"
        self.cfg = Config(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_first_run_creates_file_with_defaults(self):
        self.assertTrue(self.path.is_file())
        d = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(d["version"], 1)
        self.assertIn("ui", d)
        self.assertIn("import", d)
        self.assertEqual(d["ui"]["default_mode"], "preview")
        self.assertEqual(len(THEMES), 14)

    def test_deep_merge_keeps_siblings(self):
        base = {"a": {"x": 1, "y": 2}, "b": 3}
        out = deep_merge(base, {"a": {"x": 9}})
        self.assertEqual(out, {"a": {"x": 9, "y": 2}, "b": 3})
        self.assertEqual(base["a"]["x"], 1)  # 不修改原对象

    def test_deep_merge_none_means_keep(self):
        self.assertEqual(deep_merge({"a": 1}, {"a": None})["a"], 1)

    def test_public_masks_secrets(self):
        self.cfg.update({"llm": {"profiles": {
            "x": {"name": "X", "base_url": "http://x/v1", "api_key": "sk-secret-123",
                  "model": "m"}}}})
        pub = self.cfg.public()
        self.assertEqual(pub["llm"]["profiles"]["x"]["api_key"], MASK)
        self.assertEqual(pub["llm"]["profiles"]["x"]["base_url"], "http://x/v1")
        self.assertEqual(self.cfg.get()["llm"]["profiles"]["x"]["api_key"], "sk-secret-123")

    def test_update_with_mask_preserves_real_key(self):
        self.cfg.update({"llm": {"profiles": {"x": {"api_key": "real-key"}}}})
        self.cfg.update({"llm": {"profiles": {"x": {"api_key": MASK, "model": "new"}}}})
        p = self.cfg.get()["llm"]["profiles"]["x"]
        self.assertEqual(p["api_key"], "real-key")
        self.assertEqual(p["model"], "new")

    def test_update_with_new_key_replaces(self):
        self.cfg.update({"llm": {"profiles": {"x": {"api_key": "old"}}}})
        self.cfg.update({"llm": {"profiles": {"x": {"api_key": "new"}}}})
        self.assertEqual(self.cfg.get()["llm"]["profiles"]["x"]["api_key"], "new")

    def test_persistence_reload(self):
        self.cfg.update({"ui": {"theme": "nord", "font_size": 18}})
        reloaded = Config(self.path)
        self.assertEqual(reloaded.get()["ui"]["theme"], "nord")
        self.assertEqual(reloaded.get()["ui"]["font_size"], 18)

    def test_corrupted_file_falls_back_to_defaults(self):
        self.path.write_text("{ not json", encoding="utf-8")
        c = Config(self.path)
        self.assertEqual(c.get()["version"], 1)

    def test_vault_path_default_and_override(self):
        self.assertTrue(str(self.cfg.vault_path()).endswith("data"))
        self.assertEqual(str(self.cfg.vault_path("/tmp/abc")), "/tmp/abc")

    def test_translate_and_llm_defaults(self):
        d = self.cfg.get()
        self.assertEqual(d["translate"]["default_provider"], "mymemory")
        self.assertIn("ollama", d["llm"]["profiles"])
        self.assertEqual(d["import"]["conflict"], "skip")
        self.assertIn("vx_notebook", d["import"]["ignore_dirs"])


if __name__ == "__main__":
    unittest.main()
