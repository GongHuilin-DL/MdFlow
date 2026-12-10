"""REST API 集成测试：启动真实本地 HTTP 服务，用 urllib 打全部接口。"""

import io
import json
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import patch

from mdflow.app import make_server
from mdflow.config import Config
from mdflow.vault import Vault


def http(method, base, path, body=None, token=None, raw=False):
    headers = {}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["X-MdFlow-Token"] = token
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            payload = r.read()
            return r.status, (payload if raw else json.loads(payload.decode("utf-8"))), dict(r.headers)
    except urllib.error.HTTPError as e:
        payload = e.read()
        return e.code, (payload if raw else json.loads(payload.decode("utf-8"))), dict(e.headers)


class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        cls.cfg = Config(base / "config.json")
        cls.cfg.data["vault"] = str(base / "data")
        cls.cfg.save()
        cls.vault = Vault(base / "data",
                          ignore_dirs=cls.cfg.data["import"]["ignore_dirs"],
                          extensions=cls.cfg.data["import"]["extensions"])
        cls.srv = make_server("127.0.0.1", 0, cls.cfg, cls.vault)
        cls.port = cls.srv.server_address[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.th = threading.Thread(target=cls.srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        cls.th.start()
        # 模拟一个 VNote 来源目录
        cls.src = base / "vnote-data"
        for rel in ["下载工具/a.md", "下载工具/子目录/b.md", "vx_assets/x.md"]:
            p = cls.src / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("# " + rel, encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.tmp.cleanup()

    def call(self, method, path, body=None, **kw):
        return http(method, self.base, path, body, **kw)

    # ------------------------------------------------------------ 基础 --
    def test_01_health(self):
        s, j, _ = self.call("GET", "/api/health")
        self.assertEqual(s, 200)
        self.assertEqual(j["data"]["status"], "ok")

    def test_02_catalog(self):
        s, j, _ = self.call("GET", "/api/catalog")
        self.assertEqual(s, 200)
        self.assertEqual(len(j["data"]["themes"]), 14)
        self.assertTrue(any(p["id"] == "ollama" for p in j["data"]["llm_presets"]))
        langs = j["data"]["languages"]
        self.assertTrue(any(x["code"] == "auto" for x in langs))
        self.assertTrue(any(x["code"] == "zh-CN" for x in langs))
        self.assertTrue(any(p["id"] == "baidu" for p in j["data"]["translate"]))
        self.assertTrue(any(p["id"] == "youdao" for p in j["data"]["translate"]))
        self.assertTrue(any(p["id"] == "hunyuan" for p in j["data"]["llm_presets"]))

    def test_02b_proxy_config_round_trip(self):
        s, j, _ = self.call("PUT", "/api/config", {"network": {"proxy": {
            "enabled": True, "host": "192.168.1.9", "port": 1080}}})
        self.assertEqual(s, 200)
        p = j["data"]["config"]["network"]["proxy"]
        self.assertEqual((p["enabled"], p["host"], p["port"]), (True, "192.168.1.9", 1080))
        self.assertEqual(Config(self.cfg.path).get()["network"]["proxy"]["port"], 1080)
        # 还原默认，避免影响后续测试
        self.call("PUT", "/api/config", {"network": {"proxy": {
            "enabled": False, "host": "127.0.0.1", "port": 7890}}})

    def test_03_config_get_put_and_persist(self):
        s, j, _ = self.call("GET", "/api/config")
        self.assertEqual(s, 200)
        self.assertEqual(j["data"]["config"]["ui"]["default_mode"], "preview")
        s, j, _ = self.call("PUT", "/api/config", {"ui": {"theme": "nord", "font_size": 18}})
        self.assertEqual(s, 200)
        self.assertEqual(j["data"]["config"]["ui"]["theme"], "nord")
        self.assertEqual(Config(self.cfg.path).get()["ui"]["font_size"], 18)
        # vault 不应被部分更新切走
        self.assertEqual(j["data"]["vault"], str(self.vault.root))
        # 还原
        self.call("PUT", "/api/config", {"ui": {"theme": "xuanzhi", "font_size": 16}})

    def test_04_static_files(self):
        for p, needle in [("/", b"MdFlow"), ("/app.js", b"MdFlow"),
                          ("/style.css", b"topbar"), ("/themes.css", b"catppuccin")]:
            s, b, _ = self.call("GET", p, raw=True)
            self.assertEqual(s, 200, p)
            self.assertIn(needle, b)
        s, j, _ = self.call("GET", "/api/assets")
        self.assertIn("has_local", j["data"])

    # ------------------------------------------------------------ CRUD --
    def test_05_note_crud(self):
        s, j, _ = self.call("POST", "/api/note", {"path": "技术/Python/笔记.md", "content": "# Hi\n"})
        self.assertEqual(s, 200)
        self.assertEqual(j["data"]["path"], "技术/Python/笔记.md")
        s, j, _ = self.call("GET", "/api/note?path=" + urllib.request.quote("技术/Python/笔记.md"))
        self.assertEqual(j["data"]["content"], "# Hi\n")
        sha = j["data"]["sha256"]
        s, j, _ = self.call("PUT", "/api/note", {"path": "技术/Python/笔记.md",
                                                 "content": "# Hi\n\n公式 $a=1$\n", "sha256": sha})
        self.assertEqual(s, 200)
        self.assertIn("公式", j["data"]["content"])

    def test_06_optimistic_lock_conflict(self):
        s, j, _ = self.call("PUT", "/api/note", {"path": "技术/Python/笔记.md",
                                                 "content": "stale", "sha256": "deadbeef"})
        self.assertEqual(s, 400)
        self.assertIn("内容冲突", j["error"])

    def test_07_tree_and_search(self):
        s, j, _ = self.call("GET", "/api/tree")
        self.assertGreaterEqual(j["data"]["count"], 1)
        s, j, _ = self.call("GET", "/api/search?q=" + urllib.request.quote("公式"))
        self.assertEqual(j["data"]["hits"][0]["path"], "技术/Python/笔记.md")

    def test_08_meta_and_category(self):
        path = "技术/Python/笔记.md"
        s, j, _ = self.call("PUT", "/api/meta", {"path": path, "meta": {"category": "技术", "starred": True}})
        self.assertEqual(j["data"]["category"], "技术")
        s, j, _ = self.call("POST", "/api/category", {"name": "生活"})
        self.assertIn("生活", j["data"]["categories"])
        s, j, _ = self.call("GET", "/api/meta")
        self.assertEqual(j["data"]["notes"][path]["category"], "技术")
        self.call("DELETE", "/api/category?name=" + urllib.request.quote("生活"))

    def test_09_folder_and_move(self):
        self.call("POST", "/api/folder", {"path": "归档"})
        s, j, _ = self.call("POST", "/api/move", {"src": "归档", "dst": "归档2"})
        self.assertEqual(j["data"]["to"], "归档2")
        s, j, _ = self.call("DELETE", "/api/folder?path=" + urllib.request.quote("归档2"))
        self.assertEqual(j["data"]["deleted"], "归档2")

    def test_10_export_and_backup(self):
        s, b, h = self.call("GET", "/api/export?path=" + urllib.request.quote("技术/Python/笔记.md"), raw=True)
        self.assertEqual(s, 200)
        self.assertIn("公式".encode(), b)
        self.assertIn("text/markdown", h.get("Content-Type", ""))
        s, b, h = self.call("GET", "/api/backup", raw=True)
        self.assertEqual(s, 200)
        self.assertEqual(h.get("Content-Type"), "application/zip")
        with zipfile.ZipFile(io.BytesIO(b)) as z:
            self.assertIn("技术/Python/笔记.md", z.namelist())

    # ------------------------------------------------------------ 导入 --
    def test_11_import_preview_and_execute(self):
        s, j, _ = self.call("POST", "/api/import/preview", {"source": str(self.src)})
        self.assertEqual(s, 200)
        plan = j["data"]
        self.assertEqual(plan["detected"], "vnote")
        self.assertEqual(plan["total"], 2)  # vx_assets 被忽略
        self.assertTrue(all(i["status"] == "new" for i in plan["items"]))
        s, j, _ = self.call("POST", "/api/import", {"plan": plan})
        self.assertEqual(s, 200)
        self.assertEqual(j["data"]["result"]["stat"]["created"], 2)
        self.assertEqual(j["data"]["tree"]["count"], 3)

    def test_12_import_upload_files(self):
        plan = {"detected": "upload", "conflict": "skip", "target": "inbox",
                "category": "", "category_mode": "auto", "recursive": True,
                "keep_top_dir": True, "total": 1,
                "counts": {"new": 1, "skip": 0, "overwrite": 0, "renamed": 0},
                "items": [{"src": "上传/中文.md", "dst": "inbox/上传/中文.md",
                           "category": "上传", "size": 6, "status": "new",
                           "content": "# 上传\n"}]}
        s, j, _ = self.call("POST", "/api/import", {"plan": plan})
        self.assertEqual(j["data"]["result"]["stat"]["created"], 1)
        s, j, _ = self.call("GET", "/api/note?path=" + urllib.request.quote("inbox/上传/中文.md"))
        self.assertEqual(j["data"]["content"], "# 上传\n")

    def test_13_examples_install(self):
        s, j, _ = self.call("POST", "/api/examples", {})
        self.assertEqual(s, 200)
        self.assertGreaterEqual(j["data"]["installed"], 4)
        self.assertIn("示例笔记/欢迎使用 MdFlow.md",
                      [n["path"] for n in j["data"]["tree"]["notes"]])

    # --------------------------------------------------------- 外部服务 --
    def test_14_translate_endpoint(self):
        with patch("mdflow.providers._request",
                   return_value={"responseData": {"translatedText": "你好"}}):
            s, j, _ = self.call("POST", "/api/translate",
                                {"text": "hello", "provider": "mymemory"})
        self.assertEqual(s, 200)
        self.assertEqual(j["data"]["text"], "你好")

    def test_15_llm_endpoint(self):
        self.call("PUT", "/api/config", {"llm": {"profiles": {
            "t": {"name": "T", "type": "openai", "base_url": "http://x/v1",
                  "api_key": "k", "model": "m"}}, "active_profile": "t"}})
        with patch("mdflow.providers._request",
                   return_value={"choices": [{"message": {"content": "# 美化后"}}]}):
            s, j, _ = self.call("POST", "/api/llm",
                                {"text": "# 原", "action": "beautify", "profile": "t"})
        self.assertEqual(s, 200)
        self.assertEqual(j["data"]["text"], "# 美化后")
        with patch("mdflow.providers._request",
                   return_value={"choices": [{"message": {"content": "OK"}}]}):
            s, j, _ = self.call("POST", "/api/llm/test", {"profile": "t"})
        self.assertTrue(j["data"]["ok"])

    def test_16_secret_is_masked_in_public_config(self):
        s, j, _ = self.call("GET", "/api/config")
        self.assertEqual(j["data"]["config"]["llm"]["profiles"]["t"]["api_key"], "********")

    # ------------------------------------------------------------ 安全 --
    def test_17_reject_path_traversal(self):
        for bad in ["../x.md", "C:/Windows/x.md", "a/../../b.md"]:
            s, j, _ = self.call("GET", "/api/note?path=" + urllib.request.quote(bad))
            self.assertEqual(s, 400, bad)
        s, j, _ = self.call("GET", "/../package.json")
        self.assertIn(s, (403, 404))
        s, j, _ = self.call("GET", "/api/nope")
        self.assertEqual(s, 400)

    def test_18_note_delete(self):
        s, j, _ = self.call("DELETE", "/api/note?path=" + urllib.request.quote("inbox/上传/中文.md"))
        self.assertEqual(s, 200)
        s, j, _ = self.call("GET", "/api/note?path=" + urllib.request.quote("inbox/上传/中文.md"))
        self.assertEqual(s, 400)

    def test_19_access_token(self):
        # 最后测：开启 token 后校验 401/200，再关闭
        self.call("PUT", "/api/config", {"server": {"token": "abc123"}})
        try:
            s, j, _ = self.call("GET", "/api/health")
            self.assertEqual(s, 401)
            s, j, _ = self.call("GET", "/api/health", token="abc123")
            self.assertEqual(s, 200)
            s, j, _ = self.call("GET", "/api/config", token="abc123")
            self.assertEqual(j["data"]["config"]["server"]["token"], "********")
        finally:
            self.call("PUT", "/api/config", {"server": {"token": ""}}, token="abc123")


if __name__ == "__main__":
    unittest.main()
