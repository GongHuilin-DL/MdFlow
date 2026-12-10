"""MdFlow 启动入口。"""

from __future__ import annotations

import argparse
import sys
import webbrowser
from pathlib import Path

from .app import make_server
from .config import Config
from .vault import Vault


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="mdflow",
        description="MdFlow · 本地 Markdown 笔记系统（兼容 VNote / LearnData 目录）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""示例：
  python -m mdflow                                # 默认 127.0.0.1:8765
  python -m mdflow --vault F:/notes --port 9000
  python -m mdflow --no-browser --verbose
""",
    )
    ap.add_argument("--vault", default=None, help="笔记数据目录（覆盖配置里的 vault）")
    ap.add_argument("--config", default=None, help="指定 config.json 路径")
    ap.add_argument("--host", default=None, help="监听地址，默认 127.0.0.1")
    ap.add_argument("--port", type=int, default=None, help="端口，默认 8765")
    ap.add_argument("--no-browser", action="store_true", help="启动时不自动打开浏览器")
    ap.add_argument("--verbose", action="store_true", help="打印 HTTP 访问日志")
    ap.add_argument("--version", action="version", version="MdFlow 1.0.0")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cfg = Config(args.config)
    if args.vault:
        cfg.data["vault"] = str(Path(args.vault).expanduser().resolve())
        cfg.save()
    imp = cfg.data.get("import", {})
    vault = Vault(cfg.vault_path(),
                  ignore_dirs=imp.get("ignore_dirs"),
                  extensions=imp.get("extensions"))
    srv_cfg = cfg.data.get("server", {})
    host = args.host or srv_cfg.get("host", "127.0.0.1")
    port = args.port or int(srv_cfg.get("port", 8765))
    try:
        httpd = make_server(host, port, cfg, vault, verbose=args.verbose)
    except OSError as exc:
        print(f"[MdFlow] 端口 {port} 无法使用：{exc}", file=sys.stderr)
        print("         可改用 --port 9000 或在设置里改端口。", file=sys.stderr)
        return 1

    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '::') else host}:{port}/"
    print("=" * 62)
    print("  MdFlow · 墨流笔记")
    print("=" * 62)
    print(f"  地址      : {url}")
    print(f"  数据目录  : {vault.root}")
    print(f"  配置文件  : {cfg.path}")
    print(f"  笔记数量  : {vault.stats()['notes']}")
    print("  停止服务  : Ctrl+C")
    print("=" * 62)
    if srv_cfg.get("open_browser", True) and not args.no_browser:
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001
            pass
    try:
        httpd.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        print("\n[MdFlow] 已停止。")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
