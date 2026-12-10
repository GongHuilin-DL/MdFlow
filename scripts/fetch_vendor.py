#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""把前端渲染库下载到本地 web/vendor/，让 MdFlow 完全离线可用。

用法：
  python scripts/fetch_vendor.py            # 只下载缺失文件
  python scripts/fetch_vendor.py --force   # 全部重新下载
  python scripts/fetch_vendor.py --mirror https://unpkg.com

下载完成后，在「设置 → 渲染」把「渲染资源来源」设为「仅本地 vendor」即可断网使用。
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "mdflow" / "web" / "vendor"
CDN = "https://cdn.jsdelivr.net/npm"

FILES: dict[str, str] = {
    "marked.min.js": f"{CDN}/marked@12.0.2/marked.min.js",
    "purify.min.js": f"{CDN}/dompurify@3.1.6/dist/purify.min.js",
    "highlight.min.js": f"{CDN}/@highlightjs/cdn-assets@11.9.0/highlight.min.js",
    "highlight-light.min.css": f"{CDN}/@highlightjs/cdn-assets@11.9.0/styles/github.min.css",
    "highlight-dark.min.css": f"{CDN}/@highlightjs/cdn-assets@11.9.0/styles/github-dark.min.css",
    "katex.min.js": f"{CDN}/katex@0.16.11/dist/katex.min.js",
    "katex.min.css": f"{CDN}/katex@0.16.11/dist/katex.min.css",
    "auto-render.min.js": f"{CDN}/katex@0.16.11/dist/contrib/auto-render.min.js",
    # UMD 单文件是离线首选：+esm 模块内部含指向 CDN 的相对 import，
    # 单独存成本地文件后断网会失效；UMD 用 <script> 直接加载即可。
    "mermaid.min.js": f"{CDN}/mermaid@10.9.1/dist/mermaid.min.js",
    "mermaid.mjs": f"{CDN}/mermaid@10.9.1/+esm",
}

LANGS = [
    "kotlin", "swift", "scala", "dart", "r", "lua", "powershell", "toml", "ini",
    "dockerfile", "makefile", "cmake", "nginx", "apache", "properties", "gradle",
    "graphql", "protobuf", "latex", "diff", "elixir", "erlang", "haskell",
    "julia", "matlab", "perl", "clojure", "fsharp", "groovy", "objective-c",
    "solidity", "verilog", "vhdl", "awk", "sas", "stata", "zig", "nim", "vbscript",
]

FONTS = [
    "KaTeX_AMS-Regular", "KaTeX_Caligraphic-Bold", "KaTeX_Caligraphic-Regular",
    "KaTeX_Fraktur-Bold", "KaTeX_Fraktur-Regular", "KaTeX_Main-Bold",
    "KaTeX_Main-BoldItalic", "KaTeX_Main-Italic", "KaTeX_Main-Regular",
    "KaTeX_Math-BoldItalic", "KaTeX_Math-Italic", "KaTeX_Math-Regular",
    "KaTeX_SansSerif-Bold", "KaTeX_SansSerif-Italic", "KaTeX_SansSerif-Regular",
    "KaTeX_Script-Regular", "KaTeX_Size1-Regular", "KaTeX_Size2-Regular",
    "KaTeX_Size3-Regular", "KaTeX_Size4-Regular", "KaTeX_Typewriter-Regular",
]


def build_jobs(mirror: str) -> list[tuple[Path, str]]:
    jobs = [(VENDOR / name, url.replace(CDN, mirror)) for name, url in FILES.items()]
    for lang in LANGS:
        jobs.append((VENDOR / "languages" / f"{lang}.min.js",
                     f"{mirror}/@highlightjs/cdn-assets@11.9.0/languages/{lang}.min.js"))
    for font in FONTS:
        jobs.append((VENDOR / "fonts" / f"{font}.woff2",
                     f"{mirror}/katex@0.16.11/dist/fonts/{font}.woff2"))
    return jobs


def fetch(job: tuple[Path, str], timeout: int) -> tuple[Path, bool, str]:
    path, url = job
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "MdFlow-vendor/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
        if len(data) < 100:
            return path, False, f"内容过短（{len(data)} 字节）"
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
        return path, True, f"{len(data):,} 字节"
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        return path, False, str(exc)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description="下载 MdFlow 离线渲染资源")
    ap.add_argument("--force", action="store_true", help="已存在也重新下载")
    ap.add_argument("--mirror", default=CDN, help="CDN 镜像，如 https://unpkg.com")
    ap.add_argument("--timeout", type=int, default=30, help="单个文件超时秒数")
    ap.add_argument("--workers", type=int, default=8, help="并发数")
    args = ap.parse_args()

    VENDOR.mkdir(parents=True, exist_ok=True)
    jobs = [(p, u) for p, u in build_jobs(args.mirror.rstrip("/"))
            if args.force or not p.exists()]
    print(f"目标目录：{VENDOR}")
    print(f"待下载 {len(jobs)} 个文件{'(强制重新下载)' if args.force else '（跳过已存在）'}")
    if not jobs:
        print("全部资源已就绪。")
        return 0
    ok = fail = 0
    with cf.ThreadPoolExecutor(max_workers=args.workers) as pool:
        for path, success, msg in pool.map(lambda j: fetch(j, args.timeout), jobs):
            if success:
                ok += 1
            else:
                fail += 1
                print(f"  ✗ {path.relative_to(VENDOR)}: {msg}")
    print("-" * 62)
    print(f"成功 {ok} | 失败 {fail} | 共 {len(jobs)}")
    if fail:
        print("失败的文件会在下次运行时重试；联网环境下也可把「渲染资源来源」设为「自动」或「仅 CDN」。")
    print("下载完成后：设置 → 渲染 → 渲染资源来源 → 仅本地 vendor。")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
