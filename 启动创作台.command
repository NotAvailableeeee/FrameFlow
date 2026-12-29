#!/bin/zsh
DIR="$(cd -- "$(dirname -- "$0")" && pwd)"
PORT="${BC_STUDIO_PORT:-8765}"
URL="http://127.0.0.1:${PORT}/"

# 已有健康助手时复用，避免重复启动造成端口冲突。
if /usr/bin/env python3 -I -c 'import json,sys,urllib.request; data=json.load(urllib.request.urlopen(sys.argv[1],timeout=2)); raise SystemExit(0 if data.get("app")=="bc-studio" and data.get("workspace") else 1)' "$URL/health" 2>/dev/null; then
  open "$URL"
  exit 0
fi

if [[ -x "$DIR/.venv/bin/python" ]]; then
  PYTHON="$DIR/.venv/bin/python"
else
  PYTHON="/usr/bin/env python3"
fi

# 固定走 HuggingFace 镜像，跳过每次启动时的 4 秒可达性探测。
export HF_ENDPOINT="${HF_ENDPOINT:-https://hf-mirror.com}"

"$PYTHON" -I -u "$DIR/download_helper.py" --port "$PORT"
STATUS=$?
print -u2 "\n创作台助手已退出（状态码 $STATUS）。请保留此窗口中的错误信息。"
print -n "按回车关闭窗口… "
read
exit "$STATUS"
