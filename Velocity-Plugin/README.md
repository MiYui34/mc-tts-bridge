# Velocity-Plugin（MC-TTS-Bridge）

在 **Velocity 代理** 上监听玩家聊天，异步 `POST` 到 MC-TTS-Bridge，**不阻塞**代理主线程。

> 已替代原 Fabric `MC-Plugin`（若仍用单端 Fabric，可继续用旧目录；群组请用本插件）。

## 要求

- Velocity **3.3+ / 3.4**
- Java **21+**
- Gradle 8.5+（构建）

## 构建

```powershell
cd Velocity-Plugin
# 需本机已装 JDK 21+ 与 Gradle，或使用 IDE 构建
gradle build
```

产物：`build/libs/mc-tts-bridge-velocity-1.0.0.jar`  
（忽略 `-sources.jar`）

## 安装

1. 将 jar 放入 Velocity 的 `plugins/`
2. 启动一次代理，生成 `plugins/mc-tts-bridge/config.json`
3. 编辑配置：

```json
{
  "endpoint": "http://127.0.0.1:8002/api/chat",
  "apiKey": "与 Python-Backend 的 api_key 一致",
  "timeoutMs": 3000,
  "enabled": true,
  "debug": false
}
```

| 字段 | 说明 |
|------|------|
| `endpoint` | 中转站 `/api/chat`；同机可用 `127.0.0.1:8002`，跨机用 `http(s)://speak.sgu-server.xin/api/chat` |
| `apiKey` | 与后端一致（禁止留 `change-me`） |
| `timeoutMs` | HTTP 超时毫秒 |
| `enabled` | 插件总开关 |
| `debug` | 成功转发也打日志；失败会限频 warn |
| `defaultSpeakEnabled` | 未用过 `/speak` 时默认是否开启（建议 `false`：先设称呼再开） |

4. **重启 Velocity**（配置仅启动时加载）

## 玩家指令

首次开启流程：

1. `/speak name <称呼>` — 必填，最多 16 字（如 `/speak name 小鱼`）
2. `/speak on` — 开启播报  
之后聊天会以该称呼朗读（不是游戏 ID）。

| 命令 | 说明 |
|------|------|
| `/speak name <称呼>` | 设置/修改称呼（开启前必做；同时写入网页「说话人别名」） |
| `/speak on` | 开启（未设称呼会拒绝） |
| `/speak off` | 关闭 |
| `/speak` / `/speak toggle` | 开关切换（开时同样要求已有称呼） |
| `/speak status` | 查看开关与称呼 |

偏好保存在 `plugins/mc-tts-bridge/speak-prefs.json`。

## 行为说明

- 监听 `PlayerChatEvent`，**不拦截、不改写**聊天（避免 1.19.1+ 因 deny 被踢）
- 剥离 `§` 颜色码后异步转发；已关闭 `/speak` 或未设称呼的玩家不转发
- 以英文 `!` 开头的句子自动忽略（不朗读），中文 `！` 不受影响
- 后端子服 **不必**再装 Fabric 聊天 Mod（避免重复播报）

## 联调

1. 后端 `speak` / `8002` 已运行  
2. Velocity 装好本插件并配好 `apiKey`  
3. 玩家经代理进服后聊天  
4. 控制台日志应出现入队记录，OOPZ 可听到播报  
