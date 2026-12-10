"""端到端集成测试：VNote → MdFlow → LearnData 往返，验证三者目录树兼容。"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mdflow.config import Config
from mdflow.vault import Vault

ROOT = Path(__file__).resolve().parent.parent
MIGRATE = ROOT / "scripts" / "migrate.py"


class EndToEndTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.vnote = self.base / "vnote-data"
        self.vault_dir = self.base / "mdflow-data"
        self.learn = self.base / "learndata-src"
        self._build_vnote()

    def tearDown(self):
        self.tmp.cleanup()

    def _build_vnote(self):
        files = {
            "AI 提示语/常用提示语.md": "# 提示语\n$E=mc^2$\n",
            "AI 提示语/文生图/SD-NSFW .md": "# SD\n",
            "AMD_GPU使用/部署AI并起web服务/without_env/setup_flux.md": "# setup\n",
            "下载工具/下载软件原理分析与对比.md": "# A\n",
            "下载工具/爬虫脚本/crawler.py.md": "```python\nprint(1)\n```\n",
            "网址导航/开发工具.md": "| 平台 | 链接 |\n| --- | --- |\n| GitHub | x |\n",
            "运维相关/公式与图表.md": "```mermaid\nflowchart TB\n A-->B\n```\n",
            "vx_assets/uuid/1.md": "IGNORE",
            "vx_notebook/contents/vx.md": "IGNORE",
            "recycle_bin/old.md": "IGNORE",
        }
        for rel, txt in files.items():
            p = self.vnote / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(txt, encoding="utf-8")

    def test_full_round_trip(self):
        # 1) VNote -> MdFlow（导入向导同款逻辑）
        vault = Vault(self.vault_dir)
        plan = vault.plan_import(source=str(self.vnote))
        self.assertEqual(plan["detected"], "vnote")
        self.assertEqual(plan["total"], 7)
        result = vault.execute_import(plan)
        self.assertEqual(result["stat"]["created"], 7)
        self.assertEqual(result["stat"]["failed"], 0)

        # 2) MdFlow 里打开、编辑、保存、加类别
        note = vault.read_note("vnote-data/AI 提示语/常用提示语.md")
        self.assertIn("$E=mc^2$", note["content"])
        vault.write_note("vnote-data/AI 提示语/常用提示语.md",
                         note["content"] + "\n新增一行\n", expected_sha=note["sha256"])
        vault.set_note_meta("vnote-data/AI 提示语/常用提示语.md", {"category": "AI", "starred": True})
        self.assertEqual(vault.tree()["count"], 7)

        # 3) MdFlow -> LearnData src（用迁移脚本）
        r = subprocess.run([sys.executable, str(MIGRATE), "--src", str(self.vault_dir),
                            "--dst", str(self.learn)], capture_output=True, text=True,
                           encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        learn_md = sorted(p.relative_to(self.learn).as_posix() for p in self.learn.rglob("*.md"))
        expected = sorted([
            "vnote-data/AI 提示语/常用提示语.md",
            "vnote-data/AI 提示语/文生图/SD-NSFW .md",
            "vnote-data/AMD_GPU使用/部署AI并起web服务/without_env/setup_flux.md",
            "vnote-data/下载工具/下载软件原理分析与对比.md",
            "vnote-data/下载工具/爬虫脚本/crawler.py.md",
            "vnote-data/网址导航/开发工具.md",
            "vnote-data/运维相关/公式与图表.md",
        ])
        self.assertEqual(learn_md, expected)
        # .mdflow 元数据不应被带进 LearnData
        self.assertFalse((self.learn / ".mdflow").exists())
        self.assertIn("新增一行", (self.learn / "vnote-data/AI 提示语/常用提示语.md").read_text(encoding="utf-8"))

        # 4) LearnData -> 回另一个 MdFlow 数据目录，内容一致
        back = self.base / "back"
        r2 = subprocess.run([sys.executable, str(MIGRATE), "--src", str(self.learn),
                             "--dst", str(back)], capture_output=True, text=True,
                            encoding="utf-8", timeout=30)
        self.assertEqual(r2.returncode, 0, r2.stderr)
        back_md = sorted(p.relative_to(back).as_posix() for p in back.rglob("*.md"))
        self.assertEqual(back_md, expected)

    def test_config_round_trip_with_realistic_settings(self):
        cfg = Config(self.base / "config.json")
        cfg.update({
            "vault": str(self.vault_dir),
            "ui": {"theme": "catppuccin", "default_mode": "preview", "font_size": 17},
            "render": {"math_delimiters": "all", "allow_html_forms": True},
            "llm": {"active_profile": "local", "profiles": {
                "local": {"name": "Ollama", "type": "openai",
                          "base_url": "http://127.0.0.1:11434/v1",
                          "api_key": "sk-local", "model": "qwen2.5:7b"}}},
            "translate": {"default_provider": "libretranslate", "target_lang": "zh-CN"},
            "import": {"conflict": "overwrite", "path_map": {"下载工具": "download"}},
        })
        loaded = Config(self.base / "config.json")
        d = loaded.get()
        self.assertEqual(d["ui"]["theme"], "catppuccin")
        self.assertEqual(d["llm"]["profiles"]["local"]["api_key"], "sk-local")
        self.assertEqual(d["import"]["path_map"]["下载工具"], "download")
        self.assertEqual(d["render"]["math_delimiters"], "all")
        self.assertEqual(str(loaded.vault_path()), str(self.vault_dir))
        self.assertEqual(loaded.public()["llm"]["profiles"]["local"]["api_key"], "********")

    def test_examples_cover_all_render_features(self):
        ex = ROOT / "examples" / "示例笔记"
        texts = "\n".join(p.read_text(encoding="utf-8") for p in ex.rglob("*.md"))
        for needle in ["$$", "```mermaid", "```python", "```json", "```yaml",
                       "```xml", "<form", "<input", "```cpp", "```rust", "```go",
                       "```typescript"]:
            self.assertIn(needle, texts, needle)
        self.assertGreaterEqual(len(list(ex.rglob("*.md"))), 4)


if __name__ == "__main__":
    unittest.main()
