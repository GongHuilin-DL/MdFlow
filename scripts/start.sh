#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/.."
if ! command -v python3 >/dev/null 2>&1; then
  echo "[MdFlow] 需要 Python 3.9+ (python3)" >&2
  exit 1
fi
echo "[MdFlow] 启动中… 浏览器会自动打开，按 Ctrl+C 停止。"
exec python3 -m mdflow "$@"
