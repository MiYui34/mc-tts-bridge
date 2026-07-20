#!/usr/bin/env bash
# 在服务器上、仓库根目录执行：bash deploy/bootstrap.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP="$ROOT/Python-Backend"
SVC_USER="${SVC_USER:-$USER}"

pick_python() {
  for c in python3.12 python3.11 python3.10 python3; do
    if command -v "$c" >/dev/null 2>&1; then
      ver="$("$c" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
      major="${ver%%.*}"
      minor="${ver#*.}"
      if [[ "$major" -gt 3 ]] || { [[ "$major" -eq 3 ]] && [[ "$minor" -ge 10 ]]; }; then
        echo "$c"
        return 0
      fi
    fi
  done
  return 1
}

api_key_ok() {
  python3 - <<'PY'
import json, sys
from pathlib import Path
p = Path("config.json")
if not p.exists():
    sys.exit(1)
cfg = json.loads(p.read_text(encoding="utf-8"))
key = str(cfg.get("api_key") or "").strip()
weak = {"change-me", "changeme", "secret", "password", "api-key", "apikey", "123456", "test"}
if not key or len(key) < 12 or key.lower() in weak:
    sys.exit(1)
sys.exit(0)
PY
}

echo "==> App dir: $APP"
cd "$APP"

PY="$(pick_python)" || {
  echo "ERROR: need Python 3.10+ (oopz-sdk). Install python3.12 and retry." >&2
  exit 1
}
echo "==> Using $($PY --version)"

if [[ ! -d .venv ]]; then
  "$PY" -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
pip install -U pip
pip install -r requirements.txt
if ! python -m playwright install chromium; then
  echo "WARNING: playwright install chromium failed — OOPZ voice may not work until fixed"
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "WARNING: ffmpeg not found on PATH — install before enabling OOPZ voice"
fi

if [[ ! -f config.json ]]; then
  cp config.example.json config.json
  echo "!! 已生成 config.json，请编辑填入强 api_key / TTS / OOPZ 后再重新运行本脚本"
fi
chmod 600 config.json 2>/dev/null || true

if ! api_key_ok; then
  echo "ERROR: config.json 的 api_key 仍是默认值或过短（至少 12 位，且不能是 change-me）。" >&2
  echo "       请编辑 $APP/config.json 后重新执行：bash deploy/bootstrap.sh" >&2
  exit 1
fi

echo "==> Installing systemd unit (User=$SVC_USER)"
TMP="$(mktemp)"
sed "s/User=ubuntu/User=$SVC_USER/; s/Group=ubuntu/Group=$SVC_USER/; s|/opt/mc-tts-bridge|$ROOT|g" \
  "$ROOT/deploy/mc-tts-bridge.service" > "$TMP"
sudo cp "$TMP" /etc/systemd/system/mc-tts-bridge.service
rm -f "$TMP"

sudo systemctl daemon-reload
sudo systemctl enable mc-tts-bridge
sudo systemctl restart mc-tts-bridge
sudo systemctl --no-pager status mc-tts-bridge || true

echo "==> Local status check"
sleep 1
API_KEY="$(python3 -c 'import json; print(json.load(open("config.json",encoding="utf-8"))["api_key"])')"
curl -fsS -H "X-API-Key: $API_KEY" http://127.0.0.1:8000/api/status \
  || echo "服务尚未就绪，请 journalctl -u mc-tts-bridge -e"

echo "下一步：配置 Nginx + certbot，见 deploy/README.md；宝塔见 deploy/BAOTA.md"
