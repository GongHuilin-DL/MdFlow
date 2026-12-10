#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""MdFlow ↔ VNote ↔ LearnData 笔记互迁工具（只搬 .md，保持原目录树）。

三方的数据目录都是「纯 .md 目录树」，因此互迁就是按树拷贝笔记文件：

  VNote      F:\package\VNote-4.16.1-win64\data
  LearnData  F:\project\LearnData\src
  MdFlow     项目\data（可在设置里改）

VNote 自动生成的 vx_assets / vx_notebook / recycle_bin / config.json / vx.json
与 LearnData 的 .vuepress / node_modules 都会被忽略。

用法
----
  python scripts/migrate.py --src "F:\package\VNote-4.16.1-win64\data" --dst "F:\project\LearnData\src" --dry-run
  python scripts/migrate.py --src "...\data" --dst "...\src" --mode overwrite
  python scripts/migrate.py --src "...\src" --dst ".\data" --mode skip
  python scripts/migrate.py --src "...\data" --dst "...\src" --translate --path-map map.json

--path-map 指向 JSON 文件，内容为 {"中文目录名": "english-short", "中文文件名.md": "name.md"}；
不填则直接保留中文路径（VuePress / VitePress 都支持中文目录）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path, PurePosixPath

IGNORE_DIRS = {
    "vx_assets", "vx_notebook", "recycle_bin", ".git", ".github", ".vuepress",
    "node_modules", ".mdflow", "__pycache__", ".svn", "dist", "build",
}
NOTE_EXTS = {".md", ".markdown", ".mdown"}


def digest(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def collect(src: Path, ignore: set[str], exts: set[str]) -> list[Path]:
    out = []
    for cur, dirs, files in os.walk(src):
        dirs[:] = sorted(d for d in dirs if d not in ignore and not d.startswith("."))
        for f in sorted(files):
            if Path(f).suffix.lower() in exts:
                out.append(Path(cur) / f)
    return out


def mapped(rel: PurePosixPath, pmap: dict, strip: bool) -> PurePosixPath:
    parts = []
    for i, part in enumerate(rel.parts):
        if strip and i == len(rel.parts) - 1:
            stem, dot, ext = part.rpartition(".")
            part = (stem.strip() + dot + ext) if dot else part.strip()
        part = pmap.get(part, part)
        parts.append(part)
    return PurePosixPath(*parts)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description="MdFlow / VNote / LearnData 笔记互迁")
    ap.add_argument("--src", required=True, help="来源数据目录")
    ap.add_argument("--dst", required=True, help="目标数据目录")
    ap.add_argument("--mode", choices=("skip", "overwrite"), default="skip",
                    help="同名 .md 策略：跳过（默认）/ 覆盖")
    ap.add_argument("--dry-run", action="store_true", help="只预览，不写文件")
    ap.add_argument("--exclude-dir", action="append", default=[], help="追加忽略目录名")
    ap.add_argument("--path-map", default=None, help="中文→英文路径映射表 JSON 文件")
    ap.add_argument("--strip-space", action="store_true", help="去掉文件名首尾空格")
    ap.add_argument("--delete-extra", action="store_true",
                    help="危险：删除目标里来源没有的 .md（默认绝不删除）")
    args = ap.parse_args()

    src, dst = Path(args.src).expanduser().resolve(), Path(args.dst).expanduser().resolve()
    if not src.is_dir():
        print(f"[错误] 来源目录不存在：{src}")
        return 2
    if src == dst:
        print("[错误] 来源与目标不能相同")
        return 2
    ignore = set(IGNORE_DIRS) | set(args.exclude_dir)
    pmap = {}
    if args.path_map:
        p = Path(args.path_map).expanduser().resolve()
        if not p.is_file():
            print(f"[错误] 映射表不存在：{p}")
            return 2
        pmap = json.loads(p.read_text(encoding="utf-8"))

    files = collect(src, ignore, NOTE_EXTS)
    print(f"来源：{src}")
    print(f"目标：{dst}")
    print(f"发现 {len(files)} 篇笔记；同名策略：{args.mode}"
          + ("  [DRY-RUN]" if args.dry_run else ""))
    print("-" * 72)

    stat = {"new": 0, "overwrite": 0, "same": 0, "skip": 0, "fail": 0}
    seen: set[str] = set()
    for f in files:
        rel = PurePosixPath(f.relative_to(src).as_posix())
        new_rel = mapped(rel, pmap, args.strip_space)
        if str(new_rel) in seen:
            print(f"  [冲突] 映射后重名，跳过：{rel} -> {new_rel}")
            stat["skip"] += 1
            continue
        seen.add(str(new_rel))
        target = dst / Path(*new_rel.parts)
        if target.exists():
            if args.mode == "skip":
                stat["skip"] += 1
                continue
            if digest(f) == digest(target):
                stat["same"] += 1
                continue
            action, key = "覆盖", "overwrite"
        else:
            action, key = "新增", "new"
        if args.dry_run:
            print(f"  {action}   {new_rel}")
            stat[key] += 1
            continue
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, target)
            try:
                shutil.copystat(f, target)
            except OSError:
                pass
            print(f"  {action}   {new_rel}")
            stat[key] += 1
        except OSError as exc:
            print(f"  [失败] {new_rel} -> {exc}")
            stat["fail"] += 1

    if args.delete_extra and not args.dry_run:
        keep = {str(dst / Path(*mapped(PurePosixPath(f.relative_to(src).as_posix()),
                                       pmap, args.strip_space).parts)) for f in files}
        for cur, dirs, fs in os.walk(dst):
            dirs[:] = [d for d in dirs if d not in ignore and not d.startswith(".")]
            for name in fs:
                p = Path(cur) / name
                if p.suffix.lower() in NOTE_EXTS and str(p) not in keep:
                    p.unlink()
                    print(f"  删除多余  {p.relative_to(dst)}")

    print("-" * 72)
    print(f"新增 {stat['new']} | 覆盖 {stat['overwrite']} | 内容相同 {stat['same']} | "
          f"跳过 {stat['skip']} | 失败 {stat['fail']}")
    print("提示：本脚本只搬 .md，不删除、不改动目标目录里的其它文件（除非显式 --delete-extra）。")
    return 0 if stat["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
