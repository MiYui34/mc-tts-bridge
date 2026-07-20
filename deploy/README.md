# MC-TTS-Bridge 生产部署（speak.sgu-server.xin）

将 `Python-Backend`（控制台 + API）部署到域名 **speak.sgu-server.xin**。

默认方案：**Ubuntu/Debian + Nginx 反代 + systemd + Let's Encrypt**。

## 0. 前置条件

1. 域名 `speak.sgu-server.xin` 的 **A/AAAA** 记录指向服务器公网 IP。
2. 服务器已开放 **80 / 443**（以及你 SSH 用的端口）。
3. 本机可 SSH 登录服务器。
4. 准备好 `config.json` 内容：`api_key`、TTS、OOPZ 凭据。

## 1. 上传代码

在**服务器**上：

```bash
sudo mkdir -p /opt/mc-tts-bridge
sudo chown "$USER:$USER" /opt/mc-tts-bridge
# 从本机上传整个仓库，例如：
# scp -r d:\download\eazyspeak\* user@YOUR_SERVER:/opt/mc-tts-bridge/
cd /opt/mc-tts-bridge/Python-Backend
```

## 2. Python 环境

```bash
cd /opt/mc-tts-bridge/Python-Backend
sudo apt update
sudo apt install -y python3.12 python3.12-venv python3-pip ffmpeg

python3.12 -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install -r requirements.txt
python -m playwright install chromium
# 若 headless 缺库：
# sudo apt install -y libnss3 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 \
#   libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 libasound2
```

## 3. 配置

```bash
cp config.example.json config.json
nano config.json   # 填 api_key / tts / oopz
chmod 600 config.json
```

务必使用强随机 `api_key`，并与 MC Mod 的 `apiKey` 一致。

## 4. systemd 服务

```bash
sudo cp /opt/mc-tts-bridge/deploy/mc-tts-bridge.service /etc/systemd/system/
# 若运行用户不是 ubuntu，请编辑 service 里的 User/Group/路径
sudo systemctl daemon-reload
sudo systemctl enable --now mc-tts-bridge
sudo systemctl status mc-tts-bridge
```

自检：

```bash
curl -s -H "X-API-Key: 你的api_key" http://127.0.0.1:8000/api/status
```

应返回 JSON，且 `mock_mode` 为 `false`。

## 5. Nginx 反代

```bash
sudo apt install -y nginx
sudo cp /opt/mc-tts-bridge/deploy/nginx-speak.sgu-server.xin.conf \
  /etc/nginx/sites-available/speak.sgu-server.xin
sudo ln -sf /etc/nginx/sites-available/speak.sgu-server.xin \
  /etc/nginx/sites-enabled/speak.sgu-server.xin
sudo nginx -t && sudo systemctl reload nginx
```

## 6. HTTPS（Let's Encrypt）

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d speak.sgu-server.xin
```

证书续期一般由 certbot 定时任务自动处理。

## 7. 验收

浏览器打开：https://speak.sgu-server.xin/

```bash
curl -s -H "X-API-Key: 你的api_key" https://speak.sgu-server.xin/api/status
curl -s -X POST https://speak.sgu-server.xin/api/chat \
  -H "Content-Type: application/json" \
  -H "X-API-Key: 你的api_key" \
  -d '{"player_name":"Steve","message":"部署测试"}'
```

MC Mod 的 `endpoint` 改为：

```json
"endpoint": "https://speak.sgu-server.xin/api/chat"
```

## 8. 常用运维

```bash
sudo journalctl -u mc-tts-bridge -f          # 看日志
sudo systemctl restart mc-tts-bridge         # 改 config.json 后重启
sudo systemctl reload nginx
```

## 安全建议

- 仅本机监听 `127.0.0.1:8000`，公网只走 Nginx 443。
- 强 `api_key`；控制台写操作必须带 Key。
- 可选：在 Nginx 再加一层 Basic Auth（见 conf 内注释）。
- 不要把 `config.json` 提交到 Git。

## Windows Server？

见 [`deploy/WINDOWS.md`](WINDOWS.md) 与 [`deploy/install-windows.ps1`](install-windows.ps1)（NSSM + Caddy）。
