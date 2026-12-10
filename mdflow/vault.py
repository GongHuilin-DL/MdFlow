"""MdFlow 笔记仓库（Vault）。

设计原则：**笔记就是磁盘上的 .md 文件，目录就是分类树**。
因此 MdFlow 的 data/ 目录与 VNote 的 data/、LearnData 的 src/ 可以直接互相对拷，
不需要任何数据库或专有格式。类别/标签等附加信息放在 ``.mdflow/meta.json``，
该目录以点开头且不含 .md，VuePress 与 VNote 都会自动忽略它。
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

DEFAULT_IGNORE = {
    "vx_assets", "vx_notebook", "recycle_bin", ".git", ".github", ".vuepress",
    "node_modules", ".mdflow", "__pycache__", ".svn", ".hg", "dist", "build",
}
NOTE_EXTS = {".md", ".markdown", ".mdown"}
META_DIR = ".mdflow"
META_FILE = "meta.json"


class VaultError(Exception):
    pass


def normalize_rel(rel: str | Path) -> str:
    """统一成 POSIX 风格相对路径；拒绝绝对路径、盘符、UNC 与 .. 逃逸。"""
    raw = str(rel).strip()
    if re.match(r"^[A-Za-z]:", raw) or raw.startswith("\\\\") or raw.startswith("//"):
        raise VaultError(f"不允许绝对路径：{rel}")
    if raw.startswith("/"):
        raise VaultError(f"不允许绝对路径：{rel}")
    s = raw.replace("\\", "/").lstrip("/")
    parts = []
    for part in s.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            raise VaultError(f"路径越界：{rel}")
        if part.startswith("\x00"):
            raise VaultError("非法路径")
        parts.append(part)
    return "/".join(parts)


def is_note(name: str, exts: set[str] | None = None) -> bool:
    exts = exts or NOTE_EXTS
    return Path(name).suffix.lower() in exts


def sha256(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


class Vault:
    def __init__(self, root: str | Path, ignore_dirs: list[str] | None = None,
                 extensions: list[str] | None = None):
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.ignore = set(ignore_dirs) if ignore_dirs is not None else set(DEFAULT_IGNORE)
        self.exts = set(e.lower() if e.startswith(".") else "." + e.lower()
                        for e in (extensions or sorted(NOTE_EXTS)))
        self.meta_path = self.root / META_DIR / META_FILE

    # ------------------------------------------------------------ 元数据 --

    def _read_meta(self) -> dict:
        if self.meta_path.is_file():
            try:
                d = json.loads(self.meta_path.read_text(encoding="utf-8"))
                if isinstance(d, dict):
                    d.setdefault("notes", {})
                    d.setdefault("categories", [])
                    return d
            except (OSError, json.JSONDecodeError):
                pass
        return {"notes": {}, "categories": []}

    def _write_meta(self, meta: dict) -> None:
        self.meta_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.meta_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.meta_path)

    def get_meta(self) -> dict:
        return self._read_meta()

    def set_note_meta(self, rel: str, patch: dict) -> dict:
        rel = normalize_rel(rel)
        meta = self._read_meta()
        cur = meta["notes"].get(rel, {})
        cur.update({k: v for k, v in patch.items() if v is not None})
        cur["updated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        meta["notes"][rel] = cur
        if cur.get("category") and cur["category"] not in meta["categories"]:
            meta["categories"].append(cur["category"])
        self._write_meta(meta)
        return cur

    def delete_note_meta(self, rel: str) -> None:
        rel = normalize_rel(rel)
        meta = self._read_meta()
        meta["notes"].pop(rel, None)
        self._write_meta(meta)

    def add_category(self, name: str) -> list[str]:
        meta = self._read_meta()
        name = (name or "").strip()
        if name and name not in meta["categories"]:
            meta["categories"].append(name)
            self._write_meta(meta)
        return meta["categories"]

    def remove_category(self, name: str) -> list[str]:
        meta = self._read_meta()
        meta["categories"] = [c for c in meta["categories"] if c != name]
        for rel, m in meta["notes"].items():
            if m.get("category") == name:
                m["category"] = ""
        self._write_meta(meta)
        return meta["categories"]

    # -------------------------------------------------------------- 路径 --

    def abs_of(self, rel: str | Path, must_exist: bool = False) -> Path:
        rel_n = normalize_rel(rel)
        p = (self.root / rel_n).resolve()
        try:
            p.relative_to(self.root)
        except ValueError as exc:
            raise VaultError(f"路径越界：{rel}") from exc
        if must_exist and not p.exists():
            raise VaultError(f"文件不存在：{rel_n}")
        return p

    # ---------------------------------------------------------------- 树 --

    def tree(self) -> dict:
        """返回 {name, type, path, children} 嵌套树 + 扁平笔记列表。"""
        meta = self._read_meta()
        root_node: dict[str, Any] = {"name": self.root.name, "type": "dir", "path": "", "children": []}
        index: dict[str, dict] = {"": root_node}
        notes: list[dict] = []

        for cur, dirs, files in os.walk(self.root):
            dirs[:] = sorted(d for d in dirs
                             if d not in self.ignore and not d.startswith("."))
            rel_dir = os.path.relpath(cur, self.root).replace(os.sep, "/")
            rel_dir = "" if rel_dir == "." else rel_dir
            parent = index.get(rel_dir)
            if parent is None:
                parent = {"name": rel_dir.rsplit("/", 1)[-1], "type": "dir",
                          "path": rel_dir, "children": []}
                # 补齐中间层级（正常 os.walk 顺序不会缺失，这里做防御）
                up = rel_dir.rsplit("/", 1)[0] if "/" in rel_dir else ""
                (index.get(up) or root_node)["children"].append(parent)
                index[rel_dir] = parent
            for d in dirs:
                path = f"{rel_dir}/{d}" if rel_dir else d
                node = {"name": d, "type": "dir", "path": path, "children": []}
                parent["children"].append(node)
                index[path] = node
            for f in sorted(files):
                if not is_note(f, self.exts):
                    continue
                path = f"{rel_dir}/{f}" if rel_dir else f
                st = (Path(cur) / f).stat()
                m = meta["notes"].get(path, {})
                item = {
                    "name": f, "type": "note", "path": path,
                    "size": st.st_size,
                    "mtime": int(st.st_mtime),
                    "category": m.get("category", ""),
                    "tags": m.get("tags", []),
                    "starred": bool(m.get("starred", False)),
                }
                parent["children"].append(item)
                notes.append(item)

        def sort_node(node: dict) -> None:
            # 目录在前、笔记在后；各自按名称（中文按 Unicode 码点，稳定可预期）
            node["children"].sort(key=lambda x: (x["type"] != "dir", x["name"]))
            for c in node["children"]:
                if c["type"] == "dir":
                    sort_node(c)

        sort_node(root_node)
        return {
            "root": self.root.name,
            "path": str(self.root),
            "tree": root_node,
            "notes": notes,
            "categories": meta["categories"],
            "count": len(notes),
        }

    # -------------------------------------------------------------- CRUD --

    def read_note(self, rel: str) -> dict:
        p = self.abs_of(rel, must_exist=True)
        if p.suffix.lower() not in self.exts:
            raise VaultError(f"不是笔记文件：{rel}")
        raw = p.read_bytes()
        text = raw.decode("utf-8-sig", errors="replace")
        meta = self._read_meta()["notes"].get(normalize_rel(rel), {})
        return {
            "path": normalize_rel(rel), "content": text,
            "size": len(raw), "sha256": sha256(raw), "meta": meta,
            "mtime": int(p.stat().st_mtime),
        }

    def write_note(self, rel: str, content: str, expected_sha: str | None = None) -> dict:
        rel = normalize_rel(rel)
        if Path(rel).suffix.lower() not in self.exts:
            raise VaultError(f"文件扩展名必须是笔记类型：{rel}")
        p = self.abs_of(rel)
        if p.exists() and expected_sha and sha256(p.read_bytes()) != expected_sha:
            raise VaultError("文件已在别处被修改（内容冲突），请刷新后再保存")
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(content, encoding="utf-8")
        os.replace(tmp, p)
        return self.read_note(rel)

    def create_note(self, rel: str, content: str = "", overwrite: bool = False) -> dict:
        rel = normalize_rel(rel)
        if not rel:
            raise VaultError("路径不能为空")
        p = self.abs_of(rel)
        if p.exists() and not overwrite:
            raise VaultError(f"已存在：{rel}")
        return self.write_note(rel, content)

    def delete_note(self, rel: str) -> dict:
        p = self.abs_of(rel, must_exist=True)
        if p.is_dir():
            raise VaultError("删除目录请用 /api/folder")
        p.unlink()
        self.delete_note_meta(rel)
        return {"deleted": normalize_rel(rel)}

    def delete_folder(self, rel: str) -> dict:
        p = self.abs_of(rel, must_exist=True)
        if not p.is_dir():
            raise VaultError("不是目录")
        n = sum(1 for f in p.rglob("*") if f.is_file() and is_note(f.name, self.exts))
        shutil.rmtree(p)
        meta = self._read_meta()
        r = normalize_rel(rel)
        meta["notes"] = {k: v for k, v in meta["notes"].items()
                         if not (k == r or k.startswith(r + "/"))}
        self._write_meta(meta)
        return {"deleted": r, "notes": n}

    def create_folder(self, rel: str) -> dict:
        rel = normalize_rel(rel)
        if not rel:
            raise VaultError("路径不能为空")
        self.abs_of(rel).mkdir(parents=True, exist_ok=True)
        return {"created": rel}

    def move(self, src: str, dst: str, overwrite: bool = False) -> dict:
        s, d = self.abs_of(src, must_exist=True), normalize_rel(dst)
        t = self.abs_of(d)
        if t.exists() and not overwrite:
            raise VaultError(f"目标已存在：{d}")
        t.parent.mkdir(parents=True, exist_ok=True)
        was_dir = s.is_dir()  # 必须在移动前判定，移动后原路径已不存在
        shutil.move(str(s), str(t))
        # 迁移元数据
        meta = self._read_meta()
        s_n = normalize_rel(src)
        if was_dir:
            for k in list(meta["notes"]):
                if k.startswith(s_n + "/"):
                    meta["notes"][d + k[len(s_n):]] = meta["notes"].pop(k)
        elif s_n in meta["notes"]:
            meta["notes"][d] = meta["notes"].pop(s_n)
        self._write_meta(meta)
        return {"from": s_n, "to": d}

    # -------------------------------------------------------------- 搜索 --

    def search(self, query: str, limit: int = 50) -> list[dict]:
        q = (query or "").strip().lower()
        if not q:
            return []
        hits = []
        for cur, dirs, files in os.walk(self.root):
            dirs[:] = [d for d in dirs if d not in self.ignore and not d.startswith(".")]
            for f in sorted(files):
                if not is_note(f, self.exts):
                    continue
                p = Path(cur) / f
                rel = p.relative_to(self.root).as_posix()
                score = 3 if q in f.lower() else 0
                try:
                    text = p.read_text(encoding="utf-8-sig", errors="replace")
                except OSError:
                    continue
                low = text.lower()
                if q in low:
                    score += 1
                    i = low.find(q)
                    snippet = text[max(0, i - 60):i + 140].replace("\n", " ")
                else:
                    if not score:
                        continue
                    snippet = text[:140].replace("\n", " ")
                hits.append({"path": rel, "name": f, "score": score,
                             "snippet": snippet, "matches": low.count(q)})
        hits.sort(key=lambda x: (-x["score"], x["path"]))
        return hits[:limit]

    # -------------------------------------------------------------- 导入 --

    def detect_source(self, source: Path) -> str:
        """智能识别来源类型，用于前端给友好提示。"""
        if not source.is_dir():
            return "single"
        names = {p.name.lower() for p in source.iterdir() if p.is_dir()}
        if "vx_notebook" in names or "vx_assets" in names:
            return "vnote"
        if ".vuepress" in {p.name for p in source.iterdir() if p.is_dir()}:
            return "learndata"
        if (source / ".mdflow").is_dir():
            return "mdflow"
        return "directory"

    def collect_files(self, source: Path, recursive: bool,
                      ignore_dirs: set[str], exts: set[str]) -> list[Path]:
        source = Path(source).expanduser().resolve()
        if source.is_file():
            return [source] if is_note(source.name, exts) else []
        if not source.is_dir():
            return []
        out: list[Path] = []
        for cur, dirs, files in os.walk(source):
            dirs[:] = sorted(d for d in dirs
                             if d not in ignore_dirs and not d.startswith("."))
            rel = os.path.relpath(cur, source)
            if not recursive and rel != ".":
                dirs[:] = []
                continue
            for f in sorted(files):
                if is_note(f, exts):
                    out.append(Path(cur) / f)
        return out

    def _map_rel(self, rel: PurePosixPath, path_map: dict[str, str],
                 strip_space: bool) -> PurePosixPath:
        parts = []
        for i, part in enumerate(rel.parts):
            if strip_space and i == len(rel.parts) - 1:
                stem, dot, ext = part.rpartition(".")
                part = (stem.strip() + dot + ext) if dot else part.strip()
            if path_map:
                part = path_map.get(part, part)
            parts.append(part)
        return PurePosixPath(*parts)

    def _conflict_target(self, target: Path, conflict: str,
                         reserved: set[str] | None = None) -> tuple[Path, str]:
        """reserved 是同一次导入计划里已经占用的目标路径，避免两个源文件撞到同一个 -1。"""
        def occupied(p: Path) -> bool:
            return p.exists() or (reserved is not None and p.as_posix() in reserved)

        if not occupied(target):
            return target, "new"
        if conflict == "skip":
            return target, "skip"
        if conflict == "overwrite":
            return target, "overwrite"
        if conflict == "rename":
            stem, ext = target.stem, target.suffix
            i = 1
            while True:
                cand = target.with_name(f"{stem}-{i}{ext}")
                if not occupied(cand):
                    return cand, "renamed"
                i += 1
        return target, "skip"

    def plan_import(self, *, source: str, target: str = "", category: str = "",
                    category_mode: str = "auto", recursive: bool = True,
                    keep_top_dir: bool = True, conflict: str = "skip",
                    strip_space: bool = False, path_map: dict | None = None,
                    ignore_dirs: list[str] | None = None,
                    extensions: list[str] | None = None,
                    files: list[dict] | None = None) -> dict:
        """生成导入计划（不落盘）。files 为浏览器上传的 [{rel, content}]。"""
        ignore = set(ignore_dirs) if ignore_dirs is not None else set(self.ignore)
        exts = set(e.lower() if e.startswith(".") else "." + e.lower()
                   for e in (extensions or sorted(self.exts)))
        pmap = path_map or {}
        target_n = normalize_rel(target or "")
        items: list[dict] = []
        detected = "upload"

        if files is not None:
            for f in files:
                rel = normalize_rel(f.get("rel", ""))
                if not rel or not is_note(rel, exts):
                    continue
                cat = (category or "").strip()
                if category_mode == "auto" and not cat:
                    cat = rel.split("/")[0] if "/" in rel else "未分类"
                dst = normalize_rel("/".join(x for x in [target_n, rel] if x))
                items.append({"src": rel, "dst": dst, "category": cat,
                              "size": len(f.get("content", "").encode("utf-8")),
                              "content": f.get("content", "")})
        else:
            src = Path(source).expanduser().resolve()
            if not src.exists():
                raise VaultError(f"来源不存在：{source}")
            detected = self.detect_source(src)
            collected = self.collect_files(src, recursive, ignore, exts)
            for f in collected:
                rel = f.relative_to(src if src.is_dir() else src.parent).as_posix()
                rel_p = self._map_rel(PurePosixPath(rel), pmap, strip_space)
                cat = (category or "").strip()
                if category_mode == "auto" and not cat:
                    cat = rel_p.parts[0] if len(rel_p.parts) > 1 else "未分类"
                # keep_top_dir=True：目录导入保留源目录名；单文件导入直接放 target 下
                if src.is_dir() and keep_top_dir:
                    base = src.name
                    dst = normalize_rel("/".join(x for x in [target_n, base, str(rel_p)] if x))
                else:
                    dst = normalize_rel("/".join(x for x in [target_n, str(rel_p)] if x))
                items.append({"src": str(f), "src_rel": rel, "dst": dst,
                              "category": cat, "size": f.stat().st_size})

        reserved: set[str] = set()
        for it in items:
            final, state = self._conflict_target(self.abs_of(it["dst"]), conflict, reserved)
            it["status"] = state
            if state == "renamed":
                it["original_dst"] = it["dst"]
                it["dst"] = final.relative_to(self.root).as_posix()
            if state != "skip":
                reserved.add(final.as_posix())
        return {
            "detected": detected, "source": source, "target": target_n,
            "category": category, "category_mode": category_mode,
            "conflict": conflict, "recursive": recursive,
            "keep_top_dir": keep_top_dir, "total": len(items),
            "counts": {
                "new": sum(1 for i in items if i["status"] == "new"),
                "skip": sum(1 for i in items if i["status"] == "skip"),
                "overwrite": sum(1 for i in items if i["status"] == "overwrite"),
                "renamed": sum(1 for i in items if i["status"] == "renamed"),
            },
            "items": items,
        }

    def execute_import(self, plan: dict) -> dict:
        stat = {"created": 0, "overwritten": 0, "skipped": 0, "renamed": 0, "failed": 0}
        errors: list[str] = []
        meta = self._read_meta()
        for it in plan.get("items", []):
            if it.get("status") == "skip":
                stat["skipped"] += 1
                continue
            dst_n = it["dst"]
            try:
                target, state = self._conflict_target(self.abs_of(dst_n), plan["conflict"])
                if state == "skip":
                    stat["skipped"] += 1
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                if "content" in it:  # 浏览器上传
                    tmp = target.with_suffix(target.suffix + ".tmp")
                    tmp.write_text(it["content"], encoding="utf-8")
                    os.replace(tmp, target)
                else:                # 本地路径
                    shutil.copyfile(it["src"], target)
                    try:
                        shutil.copystat(it["src"], target)
                    except OSError:
                        pass
                cat = it.get("category", "")
                if cat:
                    final_rel = target.relative_to(self.root).as_posix()
                    m = meta["notes"].get(final_rel, {})
                    m["category"] = cat
                    m["imported"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                    meta["notes"][final_rel] = m
                    if cat not in meta["categories"]:
                        meta["categories"].append(cat)
                stat[{"new": "created", "overwrite": "overwritten",
                      "renamed": "renamed"}[state]] += 1
            except (OSError, VaultError, KeyError) as exc:
                stat["failed"] += 1
                errors.append(f"{dst_n}: {exc}")
        self._write_meta(meta)
        return {"stat": stat, "errors": errors, "total": plan.get("total", 0)}

    # -------------------------------------------------------------- 备份 --

    def backup_zip(self) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for cur, dirs, files in os.walk(self.root):
                dirs[:] = [d for d in dirs if d not in self.ignore]
                for f in sorted(files):
                    p = Path(cur) / f
                    rel = p.relative_to(self.root).as_posix()
                    z.write(p, rel)
        return buf.getvalue()

    def stats(self) -> dict:
        data = self.tree()
        total_size = sum(n["size"] for n in data["notes"])
        by_cat: dict[str, int] = {}
        for n in data["notes"]:
            by_cat[n["category"] or "未分类"] = by_cat.get(n["category"] or "未分类", 0) + 1
        return {"notes": data["count"], "categories": data["categories"],
                "by_category": by_cat, "size": total_size,
                "root": str(self.root)}
