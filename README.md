# MC-TTS-Bridge（OOPZ 版）

将 Minecraft 聊天异步转发到中转站，清洗/别名/排队后调用 ttspro.cn 合成语音，再经 OOPZ 语音频道**串行**播报。

```
Velocity 插件  →  POST /api/chat  →  FastAPI Queue  →  TTS  →  OOPZ Voice
Web Console    →  /api/broadcast · /api/config
```

本仓库包含：

1. **Python-Backend**：中转 API + Web UI + TTS + OOPZ Bot  
2. **Velocity-Plugin**：Velocity 代理聊天采集插件（推荐）  
3. **MC-Plugin**：旧 Fabric 版（已停用，仅单端无代理时可选用）

## 目录

```text
MC-TTS-Bridge/
├── README.md
├── deploy/                    # Linux / 宝塔 / Windows 部署
├── Velocity-Plugin/           # Velocity 聊天转发插件（推荐）
├── MC-Plugin/                 # 旧 Fabric Mod（停用）
└── Python-Backend/
```

## 环境要求

- Python **3.10+**（推荐 3.12；`oopz-sdk` 不支持 3.8/3.9）
- Java **21+** + Gradle（构建 Velocity-Plugin）
- Velocity **3.3+ / 3.4** 代理
- FFmpeg（系统 PATH 可用）
- Playwright Chromium（语音推流）
- OOPZ **专用小号**（平台无官方 Bot 申请，见下文）
- ttspro.cn 账号与积分

## 快速启动

```powershell
cd Python-Backend
# Windows 若默认 python 过旧，请显式使用 3.12：
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m playwright install chromium

copy config.example.json config.json
# 编辑 config.json：强 api_key（≥12，禁止 change-me）、oopz、tts_api_config

uvicorn main:app --host 127.0.0.1 --port 8000
```

浏览器打开 `http://127.0.0.1:8000/`，在顶部填入与 `config.json` 一致的 `api_key` 并保存。

无 TTS/OOPZ 凭据时可先验证队列与控制台：

```powershell
$env:MOCK_TTS = "1"
uvicorn main:app --host 127.0.0.1 --port 8000
```

## OOPZ Bot 接入（专用小号）

Oopz **没有** Discord 式开发者后台。Bot = 普通账号 + [`oopz-sdk`](https://pypi.org/project/oopz-sdk/)。

1. 注册专用小号，拉入服务器并授予目标语音频道权限。
2. 填写 `oopz.server_id`（域 ID）与 `oopz.voice_channel_id`。
3. 凭据二选一：

### 方式 A：`oopz-login`（推荐）

```powershell
$env:OOPZ_LOGIN_PHONE = "小号手机号"
oopz-login --phone $env:OOPZ_LOGIN_PHONE --print-env powershell
# 遇验证码：
oopz-login --phone $env:OOPZ_LOGIN_PHONE --headful --print-env powershell
```

将输出的 `OOPZ_DEVICE_ID` / `OOPZ_PERSON_UID` / `OOPZ_JWT_TOKEN` / `OOPZ_PRIVATE_KEY` 写入环境变量，或填入 `config.json` → `oopz.credentials`。

### 方式 B：账号密码

在 `config.json` 填写 `oopz.login_phone` / `oopz.login_password`（或环境变量 `OOPZ_LOGIN_PHONE` / `OOPZ_LOGIN_PASSWORD`）。需要人工验证时设 `OOPZ_LOGIN_HEADFUL=1`。

**优先级：** 完整四元组凭据 > 账号密码。环境变量覆盖 `config.json` 同名字段。JWT 过期时若配置了密码会自动重登一次，否则重新执行 `oopz-login`。

参考：[认证与凭据](https://tangqingfeng7.github.io/Oopzbot-SDK/reference/auth/) · [密码登录](https://tangqingfeng7.github.io/Oopzbot-SDK/recipes/password-login/)

## TTS（ttspro.cn）

在 `tts_api_config` 填写账号，并在控制台 **自定义音色** 面板热更新：

| 字段 | 说明 |
|------|------|
| `voice` | Azure Neural 语音名，如 `zh-CN-XiaoxiaoNeural`；也可填官网任意语音 |
| `style` / `role` / `style_degree` | 感情、角色、强度（写入 SSML `mstts:express-as`） |
| `rate` / `pitch` / `volume` | 语速、音调、音量（`prosody`） |
| `kbitrate` | 音质，对应官网质量选项 |

页面与 API 文档：[在线文字转语音](https://ttspro.cn/tts/) · [接口说明](https://ttspro.cn/35.html)

```http
POST /api/config
X-API-Key: ...
{"tts_voice":{"voice":"zh-CN-XiaoxiaoNeural","style":"cheerful","rate":"+10%"}}
```

账号密码仍只写在 `config.json` / 环境变量，不可经 Web 热更新。

## API 一览

| 方法 | 路径 | 鉴权 | 说明 |
|------|------|------|------|
| POST | `/api/chat` | `X-API-Key` | MC 聊天入队 `{"player_name","message"}` |
| POST | `/api/alias` | `X-API-Key` | 写入单个别名 `{"player_name","alias"}`（Velocity `/speak name`） |
| POST | `/api/broadcast` | `X-API-Key` | 管理员广播 `{"text"}` |
| GET | `/api/status` | `X-API-Key` | 队列长度、Bot/Worker 状态 |
| GET | `/api/config` | `X-API-Key` | 别名与脱敏配置 |
| POST | `/api/config` | `X-API-Key` | 热更新 `speaker_aliases` 和/或 `tts_voice` |
| GET | `/api/logs` | `X-API-Key` | 最近日志（内存 deque） |

`oopz_*`、TTS 凭据、`api_key` **不支持**热更新，修改后需重启进程。弱密钥（空 / 过短 / `change-me`）会导致写接口与鉴权接口返回 500。

## 生产部署建议

完整步骤见：

- **宝塔面板（推荐）**：[`deploy/BAOTA.md`](deploy/BAOTA.md)
- Linux 通用（systemd + Nginx）：[`deploy/README.md`](deploy/README.md)
- Windows：[`deploy/WINDOWS.md`](deploy/WINDOWS.md)

目标域名 **speak.sgu-server.xin**（需先加 DNS A 记录）。

### 宝塔摘要

1. 代码放到 `/www/wwwroot/mc-tts-bridge`，venv + 依赖 + Playwright（与守护进程同一用户）。
2. 填写强 `api_key` + TTS + OOPZ，`chmod 600 config.json`。
3. 进程守护：`uvicorn … --host 127.0.0.1 --port 8000 --workers 1`
4. 宝塔添加站点 → 反代到 `127.0.0.1:8000` → SSL；**勿**整站「密码访问」。
5. Velocity 插件：`endpoint` = `https://speak.sgu-server.xin/api/chat`，`apiKey` 与后端一致。

### 裸机 systemd 摘要

1. 代码放到 `/opt/mc-tts-bridge`（或任意路径），venv + 依赖。
2. `bash deploy/bootstrap.sh`（检测到弱 `api_key` 会拒绝启动）。
3. Nginx 参考 `deploy/nginx-speak.sgu-server.xin.conf` + certbot。

## Velocity 插件（推荐）

```powershell
cd Velocity-Plugin
gradle build
# 将 build/libs/mc-tts-bridge-velocity-1.0.0.jar 放入 Velocity 的 plugins/
```

首次启动后编辑 `plugins/mc-tts-bridge/config.json`，使 `apiKey` 与后端一致，然后重启代理。详见 [`Velocity-Plugin/README.md`](Velocity-Plugin/README.md)。

旧 Fabric 单端版见 [`MC-Plugin/README.md`](MC-Plugin/README.md)（群组服请勿与 Velocity 插件同时启用，以免重复播报）。

## 设计要点

- 全局**单 Worker**，TTS → 推流 → 等播完 → 删临时文件，保证无叠音。
- 文本清洗：去颜色码/控制字符/URL、截断 100 字、5 秒去重。
- 失败最多重试 1 次；`finally` 删除临时 mp3。
- Velocity 插件仅异步转发聊天，超时丢弃，不碰游戏逻辑。

## License

MIT — 见根目录 [`LICENSE`](LICENSE)。
