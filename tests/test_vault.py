"""笔记仓库模块单元测试：路径安全、CRUD、树、导入兼容、搜索、备份。"""

import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from mdflow.vault import Vault, VaultError, normalize_rel, sha256


class PathSafetyTest(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(normalize_rel("\\a\\b\\c.md"), "a/b/c.md")
        self.assertEqual(normalize_rel("a//./b/"), "a/b")
        self.assertEqual(normalize_rel("中文/笔记 A.md"), "中文/笔记 A.md")

    def test_reject_escape_and_absolute(self):
        for bad in ["../secret.md", "a/../../x", "C:/Windows/x.md", "D:\\x\\y.md",
                    "/etc/passwd", "/a/b.md", "\\\\server\\share\\x.md", "//server/x.md"]:
            with self.assertRaises(VaultError, msg=bad):
                normalize_rel(bad)

    def test_abs_of_blocks_symlink_style_escape(self):
        with tempfile.TemporaryDirectory() as t:
            v = Vault(t)
            with self.assertRaises(VaultError):
                v.abs_of("../outside.md")


class VaultCRUDTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.v = Vault(Path(self.tmp.name) / "data")

    def tearDown(self):
        self.tmp.cleanup()

    def test_write_read_and_sha(self):
        r = self.v.write_note("技术/Python/笔记.md", "# 标题\n\n$E=mc^2$\n")
        self.assertEqual(r["content"], "# 标题\n\n$E=mc^2$\n")
        self.assertEqual(r["sha256"], sha256(r["content"].encode()))
        self.assertEqual(self.v.read_note("技术/Python/笔记.md")["path"], "技术/Python/笔记.md")

    def test_optimistic_lock(self):
        r = self.v.write_note("a.md", "v1")
        self.v.write_note("a.md", "v2", expected_sha=r["sha256"])
        with self.assertRaises(VaultError):
            self.v.write_note("a.md", "v3", expected_sha=r["sha256"])
        self.assertEqual(self.v.read_note("a.md")["content"], "v2")

    def test_reject_wrong_extension_and_empty_path(self):
        with self.assertRaises(VaultError):
            self.v.write_note("a.txt", "x")
        with self.assertRaises(VaultError):
            self.v.write_note("", "x")

    def test_create_conflict_and_overwrite(self):
        self.v.create_note("a/b.md", "one")
        with self.assertRaises(VaultError):
            self.v.create_note("a/b.md", "two")
        self.assertEqual(self.v.create_note("a/b.md", "two", overwrite=True)["content"], "two")

    def test_tree_structure_and_sorting(self):
        for p in ["b.md", "a.md", "dir/z.md", "dir/a.md", "dir/sub/x.md"]:
            self.v.write_note(p, "# " + p)
        d = self.v.tree()
        self.assertEqual(d["count"], 5)
        root = d["tree"]
        names = [c["name"] for c in root["children"]]
        self.assertEqual(names, ["dir", "a.md", "b.md"])  # 目录在前，文件按名排序
        dirnode = root["children"][0]
        self.assertEqual([c["name"] for c in dirnode["children"]], ["sub", "a.md", "z.md"])

    def test_tree_ignores_vnote_and_learndata_dirs(self):
        base = Path(self.v.root)
        for d, f in [("vx_assets", "i.md"), ("vx_notebook", "j.md"),
                     (".vuepress", "k.md"), ("recycle_bin", "l.md")]:
            (base / d).mkdir(parents=True, exist_ok=True)
            (base / d / f).write_text("junk", encoding="utf-8")
        self.v.write_note("real/ok.md", "ok")
        self.assertEqual(self.v.tree()["count"], 1)

    def test_move_folder_and_meta_follow(self):
        self.v.write_note("old/sub/a.md", "A")
        self.v.set_note_meta("old/sub/a.md", {"category": "技术", "starred": True})
        self.v.move("old", "new")
        self.assertEqual(self.v.read_note("new/sub/a.md")["meta"]["category"], "技术")
        self.assertFalse((self.v.root / "old").exists())

    def test_delete_folder_cleans_meta(self):
        self.v.write_note("x/a.md", "A")
        self.v.set_note_meta("x/a.md", {"category": "X"})
        r = self.v.delete_folder("x")
        self.assertEqual(r["notes"], 1)
        self.assertNotIn("x/a.md", self.v.get_meta()["notes"])

    def test_categories(self):
        self.assertEqual(self.v.add_category("技术"), ["技术"])
        self.assertEqual(self.v.add_category("技术"), ["技术"])
        self.assertEqual(self.v.add_category("生活"), ["技术", "生活"])
        self.assertEqual(self.v.remove_category("技术"), ["生活"])

    def test_search_scores_filename_higher(self):
        self.v.write_note("Git 常用命令.md", "# Git\n\nrebase 用法")
        self.v.write_note("杂记.md", "偶尔提到 git")
        hits = self.v.search("git")
        self.assertEqual(hits[0]["path"], "Git 常用命令.md")
        self.assertEqual(len(hits), 2)

    def test_stats_and_backup(self):
        self.v.write_note("a.md", "AAA")
        self.v.write_note("dir/b.md", "BBB")
        s = self.v.stats()
        self.assertEqual(s["notes"], 2)
        self.assertEqual(s["size"], 6)
        data = self.v.backup_zip()
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertEqual(sorted(z.namelist()), ["a.md", "dir/b.md"])

    def test_meta_is_hidden_and_has_no_md(self):
        self.v.set_note_meta("a.md", {"tags": ["x"]})
        self.assertTrue((self.v.root / ".mdflow" / "meta.json").is_file())
        self.assertEqual(list((self.v.root / ".mdflow").glob("*.md")), [])
        self.assertNotIn("a.md", [n["name"] for n in self.v.tree()["tree"]["children"]])


class ImportCompatTest(unittest.TestCase):
    """模拟 VNote / LearnData 目录，验证三者互迁的目录树一致性。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.vnote = base / "vnote-data"
        self.learndata = base / "learndata-src"
        self.vault = Vault(base / "mdflow-data")
        self._make_vnote()
        self._make_learndata()

    def tearDown(self):
        self.tmp.cleanup()

    def _make_vnote(self):
        files = {
            "下载工具/下载软件原理分析与对比.md": "# A",
            "下载工具/爬虫脚本/crawler.py.md": "# B",
            "下载工具/爬虫脚本/crawler_mov.py.md": "# C",
            "AI 提示语/常用提示语.md": "# D",
            "网址导航/开发工具.md": "# E",
            "vx_assets/uuid/pic.md": "NOT A NOTE",
            "vx_notebook/contents/vx.md": "NOT A NOTE",
            "recycle_bin/old.md": "NOT A NOTE",
        }
        for rel, txt in files.items():
            p = self.vnote / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(txt, encoding="utf-8")
        (self.vnote / "config.json").write_text("{}", encoding="utf-8")

    def _make_learndata(self):
        for rel in ["apps/README.md", "code/Python.md", ".vuepress/sidebar.md"]:
            p = self.learndata / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("# x", encoding="utf-8")

    def test_detect_sources(self):
        self.assertEqual(self.vault.detect_source(self.vnote), "vnote")
        self.assertEqual(self.vault.detect_source(self.learndata), "learndata")
        self.assertEqual(self.vault.detect_source(self.vnote / "下载工具" / "爬虫脚本"), "directory")
        self.assertEqual(self.vault.detect_source(self.vnote / "AI 提示语" / "常用提示语.md"), "single")

    def test_vnote_plan_keeps_tree_and_ignores_internal_dirs(self):
        plan = self.vault.plan_import(source=str(self.vnote))
        self.assertEqual(plan["detected"], "vnote")
        self.assertEqual(plan["total"], 5)
        dsts = {i["dst"] for i in plan["items"]}
        self.assertIn("vnote-data/下载工具/爬虫脚本/crawler.py.md", dsts)
        self.assertFalse(any("vx_" in d or "recycle_bin" in d or "config.json" in d for d in dsts))
        self.assertTrue(all(i["status"] == "new" for i in plan["items"]))
        self.assertEqual({i["category"] for i in plan["items"]},
                         {"下载工具", "AI 提示语", "网址导航"})

    def test_keep_top_dir_false(self):
        plan = self.vault.plan_import(source=str(self.vnote), keep_top_dir=False)
        self.assertIn("下载工具/爬虫脚本/crawler.py.md",
                      {i["dst"] for i in plan["items"]})

    def test_single_file_import_with_custom_target(self):
        src = self.vnote / "下载工具" / "爬虫脚本" / "crawler.py.md"
        plan = self.vault.plan_import(source=str(src), target="notes/2026",
                                      category="脚本", category_mode="fixed")
        self.assertEqual(plan["total"], 1)
        self.assertEqual(plan["items"][0]["dst"], "notes/2026/crawler.py.md")
        self.assertEqual(plan["items"][0]["category"], "脚本")

    def test_learndata_plan_ignores_vuepress(self):
        plan = self.vault.plan_import(source=str(self.learndata))
        self.assertEqual(plan["detected"], "learndata")
        self.assertEqual(plan["total"], 2)
        self.assertNotIn(".vuepress", str(plan["items"]))

    def test_non_recursive(self):
        plan = self.vault.plan_import(source=str(self.vnote), recursive=False)
        # 顶层没有 .md，只有子目录
        self.assertEqual(plan["total"], 0)

    def test_conflict_modes(self):
        self.vault.write_note("vnote-data/AI 提示语/常用提示语.md", "OLD")
        p1 = self.vault.plan_import(source=str(self.vnote), conflict="skip")
        self.assertEqual(p1["counts"]["skip"], 1)
        p2 = self.vault.plan_import(source=str(self.vnote), conflict="overwrite")
        self.assertEqual(p2["counts"]["overwrite"], 1)
        p3 = self.vault.plan_import(source=str(self.vnote), conflict="rename")
        self.assertEqual(p3["counts"]["renamed"], 1)
        renamed = [i["dst"] for i in p3["items"] if i["status"] == "renamed"][0]
        self.assertTrue(renamed.endswith("-1.md"))

    def test_execute_import_creates_files_and_meta(self):
        plan = self.vault.plan_import(source=str(self.vnote))
        r = self.vault.execute_import(plan)
        self.assertEqual(r["stat"]["created"], 5)
        self.assertEqual(r["stat"]["skipped"], 0)
        self.assertEqual(r["stat"]["failed"], 0)
        self.assertEqual(self.vault.tree()["count"], 5)
        self.assertEqual(self.vault.read_note("vnote-data/下载工具/爬虫脚本/crawler.py.md")["content"], "# B")
        self.assertIn("下载工具", self.vault.get_meta()["categories"])

    def test_execute_import_skip_never_overwrites(self):
        self.vault.write_note("vnote-data/AI 提示语/常用提示语.md", "KEEP ME")
        plan = self.vault.plan_import(source=str(self.vnote), conflict="skip")
        r = self.vault.execute_import(plan)
        self.assertEqual(r["stat"]["skipped"], 1)
        self.assertEqual(self.vault.read_note("vnote-data/AI 提示语/常用提示语.md")["content"], "KEEP ME")

    def test_upload_files_plan(self):
        files = [{"rel": "笔记/中文.md", "content": "# 上传"},
                 {"rel": "笔记/子/a.md", "content": "# A"},
                 {"rel": "readme.txt", "content": "not a note"}]
        plan = self.vault.plan_import(source="", target="inbox", files=files)
        self.assertEqual(plan["total"], 2)
        self.assertEqual({i["dst"] for i in plan["items"]},
                         {"inbox/笔记/中文.md", "inbox/笔记/子/a.md"})
        r = self.vault.execute_import(plan)
        self.assertEqual(r["stat"]["created"], 2)
        self.assertEqual(self.vault.read_note("inbox/笔记/中文.md")["content"], "# 上传")

    def test_path_map_and_strip_space(self):
        src = Path(self.tmp.name) / "mixed"
        (src / "下载工具").mkdir(parents=True)
        (src / "下载工具" / "SD-NSFW .md").write_text("x", encoding="utf-8")
        plan = self.vault.plan_import(source=str(src), keep_top_dir=False,
                                      path_map={"下载工具": "download"}, strip_space=True)
        self.assertEqual(plan["items"][0]["dst"], "download/SD-NSFW.md")

    def test_plan_rejects_missing_source(self):
        with self.assertRaises(VaultError):
            self.vault.plan_import(source=str(Path(self.tmp.name) / "nope"))


if __name__ == "__main__":
    unittest.main()
