"""scripts/migrate.py 命令行迁移测试（VNote ↔ MdFlow ↔ LearnData）。"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "migrate.py"


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", timeout=30)


class MigrateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.src = base / "vnote-data"
        self.dst = base / "learndata-src"
        files = {
            "下载工具/下载软件原理分析与对比.md": "# A",
            "下载工具/爬虫脚本/crawler.py.md": "# B",
            "AI 提示语/常用提示语.md": "# C",
            "vx_assets/uuid/pic.md": "SHOULD BE IGNORED",
            "vx_notebook/contents/vx.md": "SHOULD BE IGNORED",
            "config.json": "{}",
        }
        for rel, txt in files.items():
            p = self.src / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(txt, encoding="utf-8")
        # 模拟 LearnData 已有配置目录，不应被删改
        (self.dst / ".vuepress").mkdir(parents=True)
        (self.dst / ".vuepress" / "sidebar.ts").write_text("// config", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_dry_run_writes_nothing(self):
        r = run("--src", self.src, "--dst", self.dst, "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("DRY-RUN", r.stdout)
        self.assertEqual(list(self.dst.rglob("*.md")), [])
        self.assertTrue((self.dst / ".vuepress" / "sidebar.ts").exists())

    def test_plain_migration_keeps_tree_and_ignores_internal(self):
        r = run("--src", self.src, "--dst", self.dst)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = sorted(p.relative_to(self.dst).as_posix() for p in self.dst.rglob("*.md"))
        self.assertEqual(got, ["AI 提示语/常用提示语.md",
                               "下载工具/下载软件原理分析与对比.md",
                               "下载工具/爬虫脚本/crawler.py.md"])
        self.assertIn("新增 3", r.stdout)
        self.assertTrue((self.dst / ".vuepress" / "sidebar.ts").exists())

    def test_skip_does_not_overwrite(self):
        (self.dst / "AI 提示语").mkdir(parents=True, exist_ok=True)
        (self.dst / "AI 提示语" / "常用提示语.md").write_text("KEEP", encoding="utf-8")
        run("--src", self.src, "--dst", self.dst, "--mode", "skip")
        self.assertEqual((self.dst / "AI 提示语" / "常用提示语.md").read_text(encoding="utf-8"), "KEEP")

    def test_overwrite_updates_changed_file(self):
        (self.dst / "AI 提示语").mkdir(parents=True, exist_ok=True)
        (self.dst / "AI 提示语" / "常用提示语.md").write_text("OLD", encoding="utf-8")
        r = run("--src", self.src, "--dst", self.dst, "--mode", "overwrite")
        self.assertEqual((self.dst / "AI 提示语" / "常用提示语.md").read_text(encoding="utf-8"), "# C")
        self.assertIn("覆盖 1", r.stdout)

    def test_same_content_not_rewritten(self):
        run("--src", self.src, "--dst", self.dst)
        r = run("--src", self.src, "--dst", self.dst, "--mode", "overwrite")
        self.assertIn("内容相同 3", r.stdout)
        self.assertIn("覆盖 0", r.stdout)

    def test_path_map_and_strip_space(self):
        (self.src / "下载工具" / "SD-NSFW .md").write_text("x", encoding="utf-8")
        pm = Path(self.tmp.name) / "map.json"
        pm.write_text(json.dumps({"下载工具": "download", "AI 提示语": "ai-prompts"},
                                 ensure_ascii=False), encoding="utf-8")
        run("--src", self.src, "--dst", self.dst, "--path-map", pm, "--strip-space")
        got = sorted(p.relative_to(self.dst).as_posix() for p in self.dst.rglob("*.md"))
        self.assertIn("download/SD-NSFW.md", got)
        self.assertIn("ai-prompts/常用提示语.md", got)

    def test_reject_same_src_dst(self):
        r = run("--src", self.src, "--dst", self.src)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("不能相同", r.stdout + r.stderr)

    def test_reverse_migration(self):
        run("--src", self.src, "--dst", self.dst)
        back = Path(self.tmp.name) / "mdflow-data"
        r = run("--src", self.dst, "--dst", back)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = sorted(p.relative_to(back).as_posix() for p in back.rglob("*.md"))
        self.assertEqual(got, ["AI 提示语/常用提示语.md",
                               "下载工具/下载软件原理分析与对比.md",
                               "下载工具/爬虫脚本/crawler.py.md"])


if __name__ == "__main__":
    unittest.main()
