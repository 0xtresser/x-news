# Deployment Guide / 部署指南

> Bilingual: [English](#english) · [中文](#中文). Commands and configuration are
> identical across both sections.

---

## English

### Quick deploy

```bash
# 1. Clone
git clone git@github.com:0xtresser/x-news.git && cd x-news

# 2. One-shot install + build
chmod +x deploy/deploy.sh
./deploy/deploy.sh

# 3. First-time configuration
nano .env                                  # fill TWITTER_*, LLM_API_KEY, PROXY

# 4. Start
.venv/bin/python run_web.py                # http://localhost:8000
```

### System requirements

| Component | Minimum | Notes |
|-----------|---------|-------|
| OS | macOS 12+ / Linux | Tested on macOS 14+ and Ubuntu 22.04+ |
| Python | 3.12+ | `deploy.sh` checks; install via `brew install python@3.12` on macOS |
| Node.js | 20+ | Frontend build only; `brew install node` |
| Disk | 500 MB+ | Includes deps + SQLite database |

### Configuration

Edit `.env` (template in `.env.example`).

**Required:**

```ini
# Twitter login (used as fallback when cookies expire)
TWITTER_USERNAME=your_username
TWITTER_EMAIL=your_email@example.com
TWITTER_PASSWORD=your_password

# LLM API
LLM_PROVIDER=minimax
LLM_API_KEY=sk-your-api-key
LLM_MODEL=MiniMax-M2.5
LLM_BASE_URL=https://api.minimax.io/v1

# Residential proxy (REQUIRED for Twitter traffic)
TWITTER_PROXY_URL=http://USER:PASS@your-proxy-host:port
# or generic fallback:
PROXY_URL=http://127.0.0.1:7897
```

**Optional:**

```ini
SCAN_INTERVAL_MINUTES=30
SCAN_TOPICS=["ai","crypto","finance","invest"]
SCAN_LIST_IDS=["123456","789012"]

LARK_WEBHOOK_URL=https://open.feishu.cn/open-apis/bot/v2/hook/xxx
LARK_WEBHOOK_SECRET=your_secret

BARK_PUSH_ENABLED=true
BARK_KEY=your_bark_device_key
```

After editing `.env`, authenticate X once:

```bash
.venv/bin/python -m src.main setup-cookies      # auto via Brave
# or
.venv/bin/python -m src.main setup-cookies --manual
```

### Run modes

```bash
# Standard (API + scheduler + frontend)
.venv/bin/python run_web.py

# Dev mode (backend hot reload)
.venv/bin/python run_web.py --reload
cd web && npm run dev                            # frontend HMR on :5173

# API-only (no scheduled scans)
.venv/bin/python run_web.py --no-scheduler

# Custom port
.venv/bin/python run_web.py --port 3001
```

### External access

**Recommended — Cloudflare Tunnel** (no port forwarding, free):

```bash
brew install cloudflared
cloudflared tunnel --url http://localhost:8000
# → https://xxx-xxx-xxx.trycloudflare.com
```

**Alternative — ngrok:**

```bash
brew install ngrok
ngrok config add-authtoken YOUR_TOKEN
ngrok http 8000
```

**LAN access:** find IP via `ifconfig | grep "inet "`, then visit
`http://<your-ip>:8000` from another device. macOS firewall must allow incoming
connections.

### Run as a background service

**macOS — launchd (auto-start at login):**

Create `~/Library/LaunchAgents/com.xnews.server.plist`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.xnews.server</string>
    <key>ProgramArguments</key>
    <array>
        <string>/path/to/x-news/.venv/bin/python</string>
        <string>/path/to/x-news/run_web.py</string>
    </array>
    <key>WorkingDirectory</key>
    <string>/path/to/x-news</string>
    <key>RunAtLoad</key><true/>
    <key>KeepAlive</key><true/>
    <key>StandardOutPath</key>
    <string>/path/to/x-news/data/xnews.log</string>
    <key>StandardErrorPath</key>
    <string>/path/to/x-news/data/xnews-error.log</string>
</dict>
</plist>
```

```bash
launchctl load   ~/Library/LaunchAgents/com.xnews.server.plist
launchctl unload ~/Library/LaunchAgents/com.xnews.server.plist
launchctl list | grep xnews
```

**Quick — `nohup`:**

```bash
nohup .venv/bin/python run_web.py > data/xnews.log 2>&1 &
echo $! > data/xnews.pid
kill $(cat data/xnews.pid)                       # to stop
```

**Detached terminal — tmux:**

```bash
tmux new-session -d -s xnews ".venv/bin/python run_web.py"
tmux attach -t xnews                             # attach
# Ctrl+B then D = detach
```

### Project layout

```
x-news/
├── deploy/deploy.sh        # one-click install + build script
├── run_web.py              # FastAPI + scheduler entrypoint
├── pyproject.toml
├── requirements.txt
├── .env.example            # config template (commit-safe)
├── .env                    # your real config (gitignored)
├── src/
│   ├── config.py
│   ├── auth.py             # X cookie / login
│   ├── twitter.py          # Twikit + Playwright wrappers
│   ├── ai_analyzer.py      # LLM analysis core
│   ├── scanner.py          # scheduled scan tasks
│   ├── scheduler.py        # APScheduler jobs
│   ├── hotness.py          # hotness decay algorithm
│   ├── lark.py             # Feishu webhook
│   ├── bark_push.py        # iOS push
│   ├── db/                 # SQLAlchemy models + CRUD
│   └── api/                # FastAPI routes
├── web/                    # React 19 + Vite frontend
└── data/                   # SQLite DB + cookies (gitignored)
```

### Troubleshooting

**X login fails:**

```bash
.venv/bin/python -m src.main login                  # verify session
.venv/bin/python -m src.main setup-cookies          # re-extract
rm data/cookies.json && python -m src.main setup-cookies   # full reset
```

**Reset database:**

```bash
rm data/x_news.db
.venv/bin/python -c "from src.db.engine import init_db; init_db()"
```

**Rebuild frontend:**

```bash
cd web && npm run build
```

**View logs:**

```bash
.venv/bin/python run_web.py 2>&1 | tee data/xnews.log
grep -i error data/xnews.log
```

---

## 中文

### 快速部署

```bash
# 1. 克隆
git clone git@github.com:0xtresser/x-news.git && cd x-news

# 2. 一键安装与构建
chmod +x deploy/deploy.sh
./deploy/deploy.sh

# 3. 首次配置
nano .env                                  # 填入 TWITTER_*、LLM_API_KEY、代理

# 4. 启动
.venv/bin/python run_web.py                # http://localhost:8000
```

### 系统要求

| 组件 | 最低版本 | 备注 |
|------|---------|------|
| 操作系统 | macOS 12+ / Linux | 在 macOS 14+ 与 Ubuntu 22.04+ 上验证过 |
| Python | 3.12+ | `deploy.sh` 会检查；macOS 用 `brew install python@3.12` |
| Node.js | 20+ | 仅构建前端需要；`brew install node` |
| 磁盘 | 500 MB+ | 含依赖与 SQLite 数据库 |

### 配置说明

编辑 `.env`（模板在 `.env.example`）。

**必填：**

```ini
# Twitter 登录（Cookie 过期时作为兜底）
TWITTER_USERNAME=your_username
TWITTER_EMAIL=your_email@example.com
TWITTER_PASSWORD=your_password

# LLM API
LLM_PROVIDER=minimax
LLM_API_KEY=sk-your-api-key
LLM_MODEL=MiniMax-M2.5
LLM_BASE_URL=https://api.minimax.io/v1

# 住宅代理（Twitter 流量必填）
TWITTER_PROXY_URL=http://USER:PASS@your-proxy-host:port
# 或通用兜底：
PROXY_URL=http://127.0.0.1:7897
```

**可选：**

```ini
SCAN_INTERVAL_MINUTES=30
SCAN_TOPICS=["ai","crypto","finance","invest"]
SCAN_LIST_IDS=["123456","789012"]

LARK_WEBHOOK_URL=https://open.feishu.cn/open-apis/bot/v2/hook/xxx
LARK_WEBHOOK_SECRET=your_secret

BARK_PUSH_ENABLED=true
BARK_KEY=your_bark_device_key
```

编辑完 `.env` 后，进行一次 X 登录：

```bash
.venv/bin/python -m src.main setup-cookies      # 通过 Brave 自动提取
# 或
.venv/bin/python -m src.main setup-cookies --manual
```

### 启动方式

```bash
# 标准（API + 调度器 + 前端）
.venv/bin/python run_web.py

# 开发模式（后端热重载）
.venv/bin/python run_web.py --reload
cd web && npm run dev                            # 前端 HMR 在 :5173

# 仅 API（不跑定时扫描）
.venv/bin/python run_web.py --no-scheduler

# 自定义端口
.venv/bin/python run_web.py --port 3001
```

### 外网访问

**推荐 — Cloudflare Tunnel**（无需端口转发，免费）：

```bash
brew install cloudflared
cloudflared tunnel --url http://localhost:8000
# → https://xxx-xxx-xxx.trycloudflare.com
```

**备选 — ngrok：**

```bash
brew install ngrok
ngrok config add-authtoken YOUR_TOKEN
ngrok http 8000
```

**局域网访问：** 用 `ifconfig | grep "inet "` 查到本机 IP，然后从其它设备
访问 `http://<本机 IP>:8000`。macOS 防火墙需放行入站连接。

### 后台常驻

**macOS — launchd（开机自启）：**

新建 `~/Library/LaunchAgents/com.xnews.server.plist`：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.xnews.server</string>
    <key>ProgramArguments</key>
    <array>
        <string>/path/to/x-news/.venv/bin/python</string>
        <string>/path/to/x-news/run_web.py</string>
    </array>
    <key>WorkingDirectory</key>
    <string>/path/to/x-news</string>
    <key>RunAtLoad</key><true/>
    <key>KeepAlive</key><true/>
    <key>StandardOutPath</key>
    <string>/path/to/x-news/data/xnews.log</string>
    <key>StandardErrorPath</key>
    <string>/path/to/x-news/data/xnews-error.log</string>
</dict>
</plist>
```

```bash
launchctl load   ~/Library/LaunchAgents/com.xnews.server.plist
launchctl unload ~/Library/LaunchAgents/com.xnews.server.plist
launchctl list | grep xnews
```

**简单 — `nohup`：**

```bash
nohup .venv/bin/python run_web.py > data/xnews.log 2>&1 &
echo $! > data/xnews.pid
kill $(cat data/xnews.pid)                       # 停止
```

**断开终端不退出 — tmux：**

```bash
tmux new-session -d -s xnews ".venv/bin/python run_web.py"
tmux attach -t xnews                             # 重新接上
# Ctrl+B 然后 D = 断开
```

### 项目结构

```
x-news/
├── deploy/deploy.sh        # 一键安装 + 构建
├── run_web.py              # FastAPI + 调度器入口
├── pyproject.toml
├── requirements.txt
├── .env.example            # 配置模板（可入仓）
├── .env                    # 你的真实配置（已 gitignore）
├── src/
│   ├── config.py
│   ├── auth.py             # X cookie / 登录
│   ├── twitter.py          # Twikit + Playwright 封装
│   ├── ai_analyzer.py      # LLM 分析核心
│   ├── scanner.py          # 定时扫描任务
│   ├── scheduler.py        # APScheduler 作业
│   ├── hotness.py          # 热度衰减算法
│   ├── lark.py             # 飞书 webhook
│   ├── bark_push.py        # iOS 推送
│   ├── db/                 # SQLAlchemy 模型 + CRUD
│   └── api/                # FastAPI 路由
├── web/                    # React 19 + Vite 前端
└── data/                   # SQLite DB + cookies（已 gitignore）
```

### 故障排查

**X 登录失败：**

```bash
.venv/bin/python -m src.main login                  # 验证会话
.venv/bin/python -m src.main setup-cookies          # 重新提取 cookie
rm data/cookies.json && python -m src.main setup-cookies   # 完全重置
```

**重置数据库：**

```bash
rm data/x_news.db
.venv/bin/python -c "from src.db.engine import init_db; init_db()"
```

**重新构建前端：**

```bash
cd web && npm run build
```

**查看日志：**

```bash
.venv/bin/python run_web.py 2>&1 | tee data/xnews.log
grep -i error data/xnews.log
```
