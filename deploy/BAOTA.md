# 宝塔面板部署指南（speak.sgu-server.xin）

把本项目的 **Python-Backend**（控制台 + API）部署到已安装 [宝塔 Linux 面板](https://www.bt.cn/) 的服务器上。

> 前提：域名 `speak.sgu-server.xin` 的 **A 记录** 已指向服务器公网 IP；防火墙/安全组放行 **80、443**。  
> **应用端口**：下文以本机 **`8001`** 为例（只监听 `127.0.0.1`，不对公网开放）。若你改用别的端口，uvicorn / 进程守护 / 反代三处保持一致即可。

---

## 一、宝塔准备

1. 登录宝塔面板。
2. **软件商店**安装（若未装）：
   - **Nginx**（推荐）
   - **Python 项目管理器**（可选；下文用 Supervisor/手动命令更稳妥）
   - 或直接用面板的 **Supervisor 管理器** / **进程守护管理器**
3. **终端** 进入 SSH（面板左侧「终端」或本机 SSH）。

安装系统依赖（先看发行版：`cat /etc/os-release`）：

```bash
# —— Debian / Ubuntu ——
sudo apt update
sudo apt install -y python3.12 python3.12-venv python3-pip ffmpeg git

# —— Alibaba Cloud Linux 3 / CentOS 系 ——
sudo sed -i 's/^enabled=1/enabled=0/' /etc/yum.repos.d/nodesource*.repo 2>/dev/null || true
sudo yum -y install python3 python3-pip git --disablerepo='nodesource*'
```

系统自带常为 **Python 3.6**，不够用。推荐用 Miniconda（清华安装包 + 清华频道）：

```bash
# 若还没装 Miniconda：
cd /tmp
wget https://mirrors.tuna.tsinghua.edu.cn/anaconda/miniconda/Miniconda3-latest-Linux-x86_64.sh
bash Miniconda3-latest-Linux-x86_64.sh -b -p /opt/miniconda3

# 必须改成国内频道，否则 conda create 会卡在 repo.anaconda.com
cat > /root/.condarc << 'EOF'
channels:
  - defaults
show_channel_urls: true
default_channels:
  - https://mirrors.tuna.tsinghua.edu.cn/anaconda/pkgs/main
  - https://mirrors.tuna.tsinghua.edu.cn/anaconda/pkgs/r
  - https://mirrors.tuna.tsinghua.edu.cn/anaconda/pkgs/msys2
custom_channels:
  conda-forge: https://mirrors.tuna.tsinghua.edu.cn/anaconda/cloud
EOF

# 方案 A（最快）：直接用 Miniconda 自带解释器（一般已是 3.12+），不必 conda create
/opt/miniconda3/bin/python --version

# 方案 B：一定要 3.12 环境时再执行
# /opt/miniconda3/bin/conda create -y -n mctts python=3.12
# source /opt/miniconda3/bin/activate mctts
```

装完后确认：

```bash
/opt/miniconda3/bin/python --version   # 需要 3.10+
which ffmpeg || echo "稍后装 ffmpeg（OOPZ 推流需要）"
```

> 也可用宝塔 **Python 项目管理器** 装 3.12。pip 请用阿里云镜像。

---

## 二、上传代码

任选一种：

### 方式 A：宝塔文件管理

1. 打开 **文件** → 进入 `/www/wwwroot/`
2. 新建目录 `mc-tts-bridge`
3. 上传整个项目压缩包并解压，最终路径类似：

```text
/www/wwwroot/mc-tts-bridge/
├── Python-Backend/
├── MC-Plugin/
├── deploy/
└── README.md
```

> **重要：** 网站「根目录」不要指向 `Python-Backend` 或仓库根目录，以免误暴露 `config.json` / `.venv`。站点根可留空目录，流量全部走反向代理。
> 上传时尽量排除 `.venv`、`.git`、本机已有的 `config.json`。

### 方式 B：Git

```bash
cd /www/wwwroot
git clone <你的仓库地址> mc-tts-bridge
# 或用 scp/rsync 从本机上传
```

---

## 三、安装 Python 依赖

```bash
cd /www/wwwroot/mc-tts-bridge/Python-Backend

python3.12 -m venv .venv
# 若无 3.12：python3 -m venv .venv

source .venv/bin/activate
pip install -U pip
pip install -r requirements.txt
python -m playwright install chromium
python -m playwright install-deps chromium || true

cp config.example.json config.json
chmod 600 config.json
nano config.json   # 务必改成强 api_key（≥12 位，禁止 change-me）+ tts + oopz
```

若 Supervisor 以 `www` 用户运行，Playwright 也必须用同一用户安装，否则 Chromium 路径对不上：

```bash
sudo -u www -H bash -c 'cd /www/wwwroot/mc-tts-bridge/Python-Backend && source .venv/bin/activate && python -m playwright install chromium'
```

`config.json` 最少要改：

```json
{
  "api_key": "请换成很长的随机字符串",
  "tts_api_config": {
    "user_email": "你的ttspro邮箱",
    "user_pass": "密码"
  },
  "oopz": {
    "login_phone": "",
    "login_password": "",
    "server_id": "域ID",
    "voice_channel_id": "语音频道ID",
    "credentials": { "...四元组或留空用账号密码..." }
  }
}
```

先本地测一下：

```bash
source .venv/bin/activate
uvicorn main:app --host 127.0.0.1 --port 8001
# 另开终端：
curl -s -H "X-API-Key: 你的api_key" http://127.0.0.1:8001/api/status
# Ctrl+C 停掉后再做守护进程
```

---

## 四、用宝塔「进程守护」常驻运行（推荐）

1. 宝塔 → **软件商店** → 安装 **Supervisor 管理器**（或「进程守护管理器」）。
2. 添加守护进程：

| 项 | 填写 |
|----|------|
| 名称 | `mc-tts-bridge` |
| 启动用户 | `www`（或 root，按你环境） |
| 运行目录 | `/www/wwwroot/mc-tts-bridge/Python-Backend` |
| 启动命令 | `/www/wwwroot/mc-tts-bridge/Python-Backend/.venv/bin/uvicorn main:app --host 127.0.0.1 --port 8001 --workers 1` |
| 进程数量 | `1`（必须为 1，保证语音串行） |

3. 启动进程，状态为「运行中」。
4. 再执行：`curl -s -H "X-API-Key: 你的api_key" http://127.0.0.1:8001/api/status` 应返回 JSON。

> 不要用 `--workers` 大于 1；**不要把 8001 对公网开放**（安全组不必放行 8001）。

---

## 五、宝塔添加网站 + 反代

1. **网站** → **添加站点**
   - 域名：`speak.sgu-server.xin`
   - 根目录：可随便建（实际走反代，不放静态站也行）
   - PHP：纯静态 / 或不创建 PHP
2. 进入该站点 → **设置** → **反向代理** → **添加反代**

| 项 | 值 |
|----|-----|
| 代理名称 | `mc-tts` |
| 目标 URL | `http://127.0.0.1:8001` |
| 发送域名 | `$host` |
| 启用 | 开 |

3. （可选）点「配置文件」确认类似下面的反代头。  
   **仓库里的 [`nginx-speak.sgu-server.xin.conf`](nginx-speak.sgu-server.xin.conf) 仅作参考，不要整文件拷到宝塔 `sites-available`；在宝塔站点里改「反向代理 / 配置文件」即可。**

```nginx
location / {
    proxy_pass http://127.0.0.1:8001;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_connect_timeout 60s;
    proxy_read_timeout 60s;
}
```

4. **SSL** → 开启 **Let's Encrypt** → 勾选强制 HTTPS → 申请。

> **不要**对整站开启宝塔「密码访问」（HTTP Basic Auth）。MC Mod 只会带 `X-API-Key`，整站密码会导致聊天全部 401。  
> 若要保护控制台，仅对 `/` 页面加密码，并放行 `/api/`；或依赖已有的 `X-API-Key` 即可。

---

## 六、验收

浏览器打开：

```text
https://speak.sgu-server.xin/
```

应看到 MC-TTS-Bridge 控制台。顶部填入与 `config.json` 相同的 API Key。

```bash
curl -s -H "X-API-Key: 你的api_key" https://speak.sgu-server.xin/api/status
curl -s -X POST https://speak.sgu-server.xin/api/chat \
  -H "Content-Type: application/json" \
  -H "X-API-Key: 你的api_key" \
  -d '{"player_name":"Steve","message":"宝塔部署测试"}'
```

MC Mod 配置 `config/mc-tts-bridge.json`：

```json
{
  "endpoint": "https://speak.sgu-server.xin/api/chat",
  "apiKey": "与后端相同",
  "timeoutMs": 3000,
  "enabled": true,
  "debug": false
}
```

---

## 七、日常运维（宝塔）

| 操作 | 位置 |
|------|------|
| 看后端日志 | **进程守护 / Supervisor** → 对应进程的「日志」 |
| 改 config.json | 文件管理编辑后，在进程守护里 **重启** 该进程 |
| 更新代码 | 覆盖文件 → `pip install -r requirements.txt` → 重启进程 |
| 证书续期 | 宝塔 SSL 一般自动续期 |

---

## 八、常见问题

1. **502 Bad Gateway**  
   进程没起来或端口不是 **8001**。先 `curl -H "X-API-Key: …" 127.0.0.1:8001/api/status`。

2. **控制台能开但 API 401**  
   `X-API-Key` 与 `config.json` 的 `api_key` 不一致。

3. **Playwright / OOPZ 失败**  
   服务器需能装 Chromium 依赖；宝塔小内存机器可能吃紧。先不配 OOPZ，也能用 MOCK/`tts` 测 API。

4. **域名解析不到**  
   先 `ping speak.sgu-server.xin`；未生效前不要申请 SSL。

5. **安全**  
   - `api_key` 用长随机串（≥12，禁止 `change-me`）  
   - **8001 仅本机**（勿在安全组放行）  
   - **不要**对整站开「密码访问」（会挡掉 MC Mod）；API 已用 `X-API-Key`  
   - 站点根目录勿指向 `Python-Backend`

---

## 九、最短清单

1. 上传代码到 `/www/wwwroot/mc-tts-bridge`  
2. `venv`（Python ≥3.10）+ `pip install` + 编辑 `config.json`  
3. 进程守护跑 uvicorn（`127.0.0.1:8001`，workers=1）  
4. 宝塔站点绑定域名 → 反代到 **8001** → 申请 SSL  
5. 浏览器打开 https://speak.sgu-server.xin/ 验收  
