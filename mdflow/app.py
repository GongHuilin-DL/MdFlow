"""MdFlow 本地服务：标准库 HTTP Server + REST API + 静态前端。

只监听 127.0.0.1（可在配置里改），可选 token 鉴权。
零第三方依赖：python -m mdflow 即可启动。
"""

from __future__ import annotations

import json
import mimetypes
import shutil
import threading
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from .config import (AI_ACTIONS, LANGUAGES, LLM_PRESETS, THEMES,
                     TRANSLATE_PROVIDERS, Config)
from .providers import (ProviderError, configure_proxy, llm_complete, llm_test,
                        provider_catalog, translate)
from .vault import Vault, VaultError, normalize_rel

WEB_DIR = Path(__file__).resolve().parent / "web"
PROJECT_DIR = Path(__file__).resolve().parent.parent

HandlerRoute = Callable[["ApiHandler", dict, dict], Any]


class ApiHandler(BaseHTTPRequestHandler):
    server_version = "MdFlow/1.0"
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------ 基础设施 --

    @property
    def state(self):
        return self.server.state  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args) -> None:
        if self.state.get("verbose"):
            super().log_message(fmt, *args)

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, obj: Any, code: int = 200) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _err(self, exc: Exception, code: int = 400) -> None:
        self._json({"ok": False, "error": str(exc)}, code)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise VaultError(f"请求体不是合法 JSON：{exc}") from exc

    def _parse(self) -> tuple[str, dict, dict]:
        u = urllib.parse.urlparse(self.path)
        qs = {k: v[0] for k, v in urllib.parse.parse_qs(u.query, keep_blank_values=True).items()}
        return u.path, qs, {}

    def _auth(self) -> bool:
        token = (self.state["config"].get().get("server", {}).get("token") or "").strip()
        if not token:
            return True
        if self.path.startswith("/api/") and self.headers.get("X-MdFlow-Token") != token:
            self._json({"ok": False, "error": "需要访问令牌（X-MdFlow-Token）"}, 401)
            return False
        return True

    # ---------------------------------------------------------------- 路由 --

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PUT(self) -> None:
        self._dispatch("PUT")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")

    def do_HEAD(self) -> None:
        self._dispatch("GET")

    def _dispatch(self, method: str) -> None:
        if not self._auth():
            return
        path, qs, _ = self._parse()
        try:
            if not path.startswith("/api/"):
                return self._static(path)
            body = self._body() if method in ("POST", "PUT", "DELETE") else {}
            with self.state["lock"]:
                result = self._route(method, path, qs, body)
            if result is None:
                return
            if isinstance(result, tuple) and len(result) == 3:  # (bytes, ctype, extra)
                self._send(200, result[0], result[1], result[2])
            else:
                self._json({"ok": True, "data": result})
        except (VaultError, ProviderError) as exc:
            self._err(exc, 400)
        except FileNotFoundError as exc:
            self._err(exc, 404)
        except Exception as exc:  # noqa: BLE001
            if self.state.get("verbose"):
                traceback.print_exc()
            self._err(RuntimeError(f"服务器内部错误：{exc}"), 500)

    def _route(self, method: str, path: str, qs: dict, body: dict) -> Any:
        cfg = self.state["config"]
        vault: Vault = self.state["vault"]

        # --- 健康检查 / 目录信息 ---
        if path == "/api/health" and method == "GET":
            return {"status": "ok", "version": "1.0.0", "vault": str(vault.root)}
        if path == "/api/catalog" and method == "GET":
            return {"themes": THEMES, "llm_presets": LLM_PRESETS,
                    "translate": TRANSLATE_PROVIDERS, "actions": AI_ACTIONS,
                    "languages": LANGUAGES, "catalog": provider_catalog()}
        if path == "/api/stats" and method == "GET":
            return vault.stats()

        # --- 配置 ---
        if path == "/api/config" and method == "GET":
            return {"config": cfg.public(), "path": str(cfg.path),
                    "vault": str(vault.root), "web_dir": str(WEB_DIR)}
        if path == "/api/config" and method == "PUT":
            new = cfg.update(body.get("config") or body)
            configure_proxy(cfg.get())
            self._rebuild_vault(new)
            return {"config": new, "vault": str(self.state["vault"].root)}

        # --- 树 / 笔记 ---
        if path == "/api/tree" and method == "GET":
            return vault.tree()
        if path == "/api/note" and method == "GET":
            return vault.read_note(qs.get("path", ""))
        if path == "/api/note" and method == "PUT":
            return vault.write_note(body.get("path", ""), body.get("content", ""),
                                    body.get("sha256"))
        if path == "/api/note" and method == "POST":
            return vault.create_note(body.get("path", ""), body.get("content", ""),
                                     bool(body.get("overwrite")))
        if path == "/api/note" and method == "DELETE":
            return vault.delete_note(qs.get("path", "") or body.get("path", ""))
        if path == "/api/folder" and method == "POST":
            return vault.create_folder(body.get("path", ""))
        if path == "/api/folder" and method == "DELETE":
            return vault.delete_folder(qs.get("path", "") or body.get("path", ""))
        if path == "/api/move" and method == "POST":
            return vault.move(body.get("src", ""), body.get("dst", ""),
                              bool(body.get("overwrite")))
        if path == "/api/search" and method == "GET":
            return {"query": qs.get("q", ""), "hits": vault.search(qs.get("q", ""))}
        if path == "/api/export" and method == "GET":
            note = vault.read_note(qs.get("path", ""))
            return (note["content"].encode("utf-8"), "text/markdown; charset=utf-8",
                    {"Content-Disposition": f'attachment; filename="{urllib.parse.quote(note["path"].rsplit("/", 1)[-1])}"'})
        if path == "/api/backup" and method == "GET":
            return (vault.backup_zip(), "application/zip",
                    {"Content-Disposition": 'attachment; filename="mdflow-backup.zip"'})

        # --- 元数据 / 类别 ---
        if path == "/api/meta" and method == "GET":
            return vault.get_meta()
        if path == "/api/meta" and method == "PUT":
            return vault.set_note_meta(body.get("path", ""), body.get("meta") or {})
        if path == "/api/category" and method == "POST":
            return {"categories": vault.add_category(body.get("name", ""))}
        if path == "/api/category" and method == "DELETE":
            return {"categories": vault.remove_category(
                qs.get("name", "") or body.get("name", ""))}

        # --- 导入 ---
        if path == "/api/import/preview" and method == "POST":
            return vault.plan_import(**self._import_args(cfg, body))
        if path == "/api/import" and method == "POST":
            plan = body.get("plan") if "plan" in body else vault.plan_import(**self._import_args(cfg, body))
            result = vault.execute_import(plan)
            return {"result": result, "tree": vault.tree()}

        # --- 示例笔记 ---
        if path == "/api/examples" and method == "POST":
            return self._install_examples()

        # --- 外部服务 ---
        if path == "/api/translate" and method == "POST":
            return translate(cfg.get(), body)
        if path == "/api/llm" and method == "POST":
            return llm_complete(cfg.get(), body)
        if path == "/api/llm/test" and method == "POST":
            return llm_test(cfg.get(), body)

        # --- 本地静态资源清单 ---
        if path == "/api/assets" and method == "GET":
            vdir = WEB_DIR / "vendor"
            files = sorted(p.name for p in vdir.glob("*") if p.is_file())
            langs = sorted(p.name for p in (vdir / "languages").glob("*.min.js") if p.is_file())
            fonts = sorted(p.name for p in (vdir / "fonts").glob("*.woff2") if p.is_file())
            return {"vendor": files, "languages": langs, "fonts": fonts,
                    "has_local": len(files) > 0, "has_local_langs": bool(langs)}

        raise VaultError(f"未知接口：{method} {path}")

    def _import_args(self, cfg: Config, body: dict) -> dict:
        imp = cfg.get().get("import", {})
        return {
            "source": body.get("source", ""),
            "target": body.get("target", ""),
            "category": body.get("category", ""),
            "category_mode": body.get("category_mode") or imp.get("category_mode", "auto"),
            "recursive": bool(body.get("recursive", True)),
            "keep_top_dir": bool(body.get("keep_top_dir", imp.get("keep_top_dir", True))),
            "conflict": body.get("conflict") or imp.get("conflict", "skip"),
            "strip_space": bool(body.get("strip_space", imp.get("strip_space_in_filename", False))),
            "path_map": body.get("path_map") or imp.get("path_map", {}),
            "ignore_dirs": body.get("ignore_dirs") or imp.get("ignore_dirs"),
            "extensions": body.get("extensions") or imp.get("extensions"),
            "files": body.get("files"),
        }

    def _install_examples(self) -> dict:
        src = PROJECT_DIR / "examples" / "示例笔记"
        vault: Vault = self.state["vault"]
        if not src.is_dir():
            raise VaultError("示例目录不存在")
        dst = vault.root / "示例笔记"
        n = 0
        for p in src.rglob("*"):
            if p.is_file() and p.suffix.lower() in vault.exts:
                rel = p.relative_to(src).as_posix()
                t = dst / rel
                if not t.exists():
                    t.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(p, t)
                    n += 1
        return {"installed": n, "path": "示例笔记", "tree": vault.tree()}

    def _rebuild_vault(self, new_cfg: dict) -> None:
        """配置变更（数据目录 / 忽略规则 / 扩展名）时重建 Vault。"""
        imp = new_cfg.get("import", {})
        cfg = self.state["config"]
        path = cfg.vault_path()
        v: Vault = self.state["vault"]
        if (str(path) != str(v.root)
                or set(imp.get("ignore_dirs") or []) != v.ignore
                or set(imp.get("extensions") or []) != v.exts):
            self.state["vault"] = Vault(
                path, ignore_dirs=imp.get("ignore_dirs"),
                extensions=imp.get("extensions"))

    # ---------------------------------------------------------------- 静态 --

    def _static(self, path: str) -> None:
        rel = path.lstrip("/") or "index.html"
        if rel in ("", "/", "index.html"):
            rel = "index.html"
        # 防目录穿越
        try:
            target = (WEB_DIR / normalize_rel(rel)).resolve()
            target.relative_to(WEB_DIR.resolve())
        except (VaultError, ValueError):
            return self._err(VaultError("非法静态路径"), 403)
        if not target.is_file():
            if rel == "index.html":
                return self._err(FileNotFoundError("前端文件缺失"), 404)
            return self._err(FileNotFoundError(rel), 404)
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype)


class MdFlowServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr, config: Config, vault: Vault, verbose: bool = False):
        self.state = {"config": config, "vault": vault,
                      "lock": threading.RLock(), "verbose": verbose}
        configure_proxy(config.get())
        super().__init__(addr, ApiHandler)


def make_server(host: str, port: int, config: Config, vault: Vault,
                verbose: bool = False) -> MdFlowServer:
    return MdFlowServer((host, port), config, vault, verbose)
