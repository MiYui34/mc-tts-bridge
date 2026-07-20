# MC-TTS-Bridge Windows 部署（speak.sgu-server.xin）

适用于 Windows Server。推荐用 **NSSM** 守护 uvicorn，再用 **Caddy** 或 **Nginx for Windows** 做 HTTPS 反代。

## 1. 准备

1. 安装 [Python 3.12+](https://www.python.org/downloads/)（勾选 Add to PATH）
2. 安装 [FFmpeg](https://ffmpeg.org/) 并加入 PATH
3. 安装 [NSSM](https://nssm.cc/download)
4. 域名 A 记录指向本机公网 IP，防火墙放行 80/443

## 2. 安装依赖

在管理员 PowerShell：

```powershell
cd D:\apps\mc-tts-bridge\Python-Backend   # 按实际路径
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -U pip
pip install -r requirements.txt
python -m playwright install chromium
copy config.example.json config.json
notepad config.json   # 填密钥
```

或直接运行：

```powershell
cd D:\apps\mc-tts-bridge
powershell -ExecutionPolicy Bypass -File .\deploy\install-windows.ps1
```

## 3. NSSM 注册服务

```powershell
nssm install MC-TTS-Bridge "D:\apps\mc-tts-bridge\Python-Backend\.venv\Scripts\uvicorn.exe"
nssm set MC-TTS-Bridge AppDirectory "D:\apps\mc-tts-bridge\Python-Backend"
nssm set MC-TTS-Bridge AppParameters "main:app --host 127.0.0.1 --port 8000 --workers 1"
nssm set MC-TTS-Bridge AppEnvironmentExtra "PYTHONUNBUFFERED=1"
nssm set MC-TTS-Bridge Start SERVICE_AUTO_START
nssm start MC-TTS-Bridge
```

自检：`curl -H "X-API-Key: 你的api_key" http://127.0.0.1:8000/api/status`

## 4. Caddy HTTPS（推荐，自动证书）

安装 Caddy 后，使用仓库内 `deploy/Caddyfile`：

```powershell
caddy run --config D:\apps\mc-tts-bridge\deploy\Caddyfile
# 或注册为 Windows 服务
```

## 5. 验收

浏览器：https://speak.sgu-server.xin/

MC Mod `endpoint`：`https://speak.sgu-server.xin/api/chat`
