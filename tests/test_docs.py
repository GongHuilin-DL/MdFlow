"""文档与发布包一致性测试：防止 README/PUBLISH 引用到不存在的文件、密钥误入仓库。"""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

REQUIRED = [
    "README.md", "README.en.md", "PUBLISH.md", "PUBLISH.en.md",
    "TEST_REPORT.md", "CHANGELOG.md", "CONTRIBUTING.md",
    "LICENSE", ".gitignore", "requirements.txt", "pyproject.toml",
    "config.example.json",
    "mdflow/__init__.py", "mdflow/__main__.py", "mdflow/app.py",
    "mdflow/config.py", "mdflow/providers.py", "mdflow/server.py", "mdflow/vault.py",
    "mdflow/web/index.html", "mdflow/web/app.js",
    "mdflow/web/style.css", "mdflow/web/themes.css",
    "scripts/migrate.py", "scripts/fetch_vendor.py",
    "scripts/start.bat", "scripts/start.sh",
]
DOC_PAGES = ["README.md", "README.en.md", "PUBLISH.md", "PUBLISH.en.md"]

PLACEHOLDER_RE = re.compile(r"\]\(([A-Za-z0-9_.\-/]+)\)")


class DocsConsistencyTest(unittest.TestCase):
    def test_required_files_exist(self):
        missing = [f for f in REQUIRED if not (ROOT / f).is_file()]
        self.assertEqual(missing, [], f"缺少文件：{missing}")

    def test_every_relative_link_resolves(self):
        """README/PUBLISH 里所有相对链接必须指向真实文件——上次交付就漏过 3 个。"""
        broken = []
        for page in DOC_PAGES:
            text = (ROOT / page).read_text(encoding="utf-8")
            for target in PLACEHOLDER_RE.findall(text):
                if target.startswith(("http", "#", "mailto:")):
                    continue
                # 代码示例里的占位链接（如 [文字](url)）不是真链接，跳过
                if target in ("url", "path", "file", "example.com"):
                    continue
                if not (ROOT / target).exists():
                    broken.append(f"{page} -> {target}")
        self.assertEqual(broken, [], f"文档里有断链：{broken}")

    def test_bilingual_pairs_present(self):
        for a, b in [("README.md", "README.en.md"),
                     ("PUBLISH.md", "PUBLISH.en.md")]:
            self.assertTrue((ROOT / a).is_file())
            self.assertTrue((ROOT / b).is_file())

    def test_publish_guide_has_placeholders_and_commands(self):
        zh = (ROOT / "PUBLISH.md").read_text(encoding="utf-8")
        en = (ROOT / "PUBLISH.en.md").read_text(encoding="utf-8")
        for doc in (zh, en):
            self.assertIn("YOUR_GITHUB_ID", doc)
            self.assertIn("YOUR_GITEE_ID", doc)
            self.assertIn("v1.0.0", doc)
            self.assertIn("git init", doc)
            self.assertIn("git commit", doc)

    def test_initial_commit_message_prepared(self):
        doc = (ROOT / "PUBLISH.md").read_text(encoding="utf-8")
        self.assertIn("feat: MdFlow 1.0.0", doc)
        self.assertIn("一句话简介", doc)
        self.assertIn("git tag -a v1.0.0", doc)

    def test_example_config_has_no_secrets(self):
        cfg = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8"))

        def walk(obj, path=""):
            found = []
            if isinstance(obj, dict):
                for k, v in obj.items():
                    found += walk(v, f"{path}.{k}")
            elif isinstance(obj, str) and obj and any(
                s in path.lower() for s in ("key", "token", "secret", "password")
            ):
                found.append((path, obj))
            return found

        self.assertEqual(walk(cfg), [], "config.example.json 不应含任何真实密钥")

    def test_example_config_matches_defaults(self):
        """示例配置由 DEFAULTS 生成，新增服务/代理不能漏同步。"""
        import sys
        sys.path.insert(0, str(ROOT))
        from mdflow.config import DEFAULTS  # noqa: E402
        example = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8"))
        self.assertEqual(set(example), set(DEFAULTS))
        self.assertEqual(example["network"]["proxy"], DEFAULTS["network"]["proxy"])
        self.assertEqual(set(example["translate"]["providers"]),
                         set(DEFAULTS["translate"]["providers"]))
        self.assertEqual(set(example["llm"]["profiles"]),
                         set(DEFAULTS["llm"]["profiles"]))

    def test_no_plaintext_api_keys_in_shipped_text(self):
        """扫描要发布进仓库的文本文件，排除测试里的模拟值。"""
        pattern = re.compile(r"sk-[A-Za-z0-9]{20,}")
        hits = []
        for p in ROOT.rglob("*"):
            if not p.is_file() or "tests" in p.parts or "__pycache__" in p.parts:
                continue
            if p.suffix.lower() not in (".md", ".json", ".toml", ".txt", ".py", ".js", ".html", ".css"):
                continue
            if p.name in ("config.json",):
                continue
            try:
                text = p.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            for m in pattern.finditer(text):
                hits.append(f"{p.relative_to(ROOT)}: {m.group()[:16]}…")
        self.assertEqual(hits, [], f"发现疑似明文密钥：{hits}")

    def test_gitignore_covers_sensitive_paths(self):
        g = (ROOT / ".gitignore").read_text(encoding="utf-8")
        for entry in ["config.json", "data/", "mdflow/web/vendor/", "__pycache__/", "*.tmp"]:
            self.assertIn(entry, g, f".gitignore 缺少 {entry}")

    def test_license_is_mit(self):
        self.assertIn("MIT License", (ROOT / "LICENSE").read_text(encoding="utf-8"))

    def test_offline_vendor_script_has_umd_mermaid(self):
        script = (ROOT / "scripts" / "fetch_vendor.py").read_text(encoding="utf-8")
        self.assertIn("mermaid.min.js", script)
        self.assertIn("dist/mermaid.min.js", script)

    def test_readme_mentions_three_way_compatibility(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for kw in ["VNote", "LearnData", "config.json", "scripts/migrate.py",
                   "KaTeX", "Mermaid", "Ollama"]:
            self.assertIn(kw, readme, kw)

    def test_examples_present(self):
        notes = list((ROOT / "examples").rglob("*.md"))
        self.assertGreaterEqual(len(notes), 4)
        self.assertTrue(all(p.stat().st_size > 200 for p in notes))

    def test_readme_documents_all_features(self):
        zh = (ROOT / "README.md").read_text(encoding="utf-8")
        for kw in ["## 快捷键", "F1", "Ctrl+,", "代码块折叠", "百度翻译", "有道智云",
                   "彩云小译", "腾讯混元", "百度千帆", "火山方舟", "硅基流动",
                   "127.0.0.1:7890", "语言下拉", "186 项测试"]:
            self.assertIn(kw, zh, kw)
        en = (ROOT / "README.en.md").read_text(encoding="utf-8")
        for kw in ["## Keyboard shortcuts", "Baidu Translate", "Youdao", "Caiyun",
                   "Hunyuan", "Qianfan", "127.0.0.1:7890", "186 tests"]:
            self.assertIn(kw, en, kw)

    def test_no_stale_test_counts_in_docs(self):
        """历次交付的旧用例数不应残留在任何发布文档里。"""
        for f in ("README.md", "README.en.md", "PUBLISH.md",
                  "PUBLISH.en.md", "CHANGELOG.md", "TEST_REPORT.md"):
            text = (ROOT / f).read_text(encoding="utf-8")
            for stale in ("103 tests", "103 项", "133 tests", "133 项",
                          "174 tests", "174 项"):
                self.assertNotIn(stale, text, f"{f} 残留旧数字 {stale}")


if __name__ == "__main__":
    unittest.main()
