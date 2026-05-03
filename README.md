<!--
  README — bilingual (English first, 中文在后).
  English and Chinese sections are kept in sync.
-->

<h1 align="center">X-News</h1>

<p align="center">
  <em>Twitter / X hotspot monitoring with AI analysis and a web dashboard.</em><br/>
  <em>基于 Twitter / X 的热点监控与 AI 分析平台。</em>
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-blue">
  <img alt="React 19" src="https://img.shields.io/badge/react-19-61dafb">
  <img alt="Status" src="https://img.shields.io/badge/status-active-brightgreen">
</p>

<p align="center">
  <a href="#english">English</a> · <a href="#中文">中文</a>
</p>

---

## English

> ⚠️ **Disclaimer.** This project uses unofficial methods (Twikit + cookie session)
> to read X content for personal monitoring and research. It may violate X's Terms
> of Service. **Use at your own risk and only with accounts you own.** See
> [`DISCLAIMER.md`](DISCLAIMER.md).

### What it does

- **Continuous scanning** — Polls Twitter Global Trending, custom search topics,
  your home timeline, and curated lists on a schedule.
- **LLM analysis** — Clusters tweets into events, scores hotness, evaluates
  KOLs, and drafts Chinese summary tweets.
- **Web dashboard** — React 19 SPA showing events, tweets, KOL rankings, and
  AI-generated drafts; supports manual scan triggers and per-source drilldown.
- **Push integrations** — Lark/Feishu summary push, Bark iOS push, optional
  webhook fan-out.

### Tech stack

| Layer | Choice |
|-------|--------|
| Backend | Python 3.12+, FastAPI, SQLAlchemy, APScheduler |
| Twitter | [Twikit](https://github.com/d60/twikit) + Playwright fallback |
| LLM | AsyncOpenAI-compatible (MiniMax / OpenAI / others) |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS |
| Storage | SQLite (WAL mode) |

### Quick start

```bash
# 1. Clone
git clone https://github.com/<your-org>/x-news.git && cd x-news

# 2. Configure
cp .env.example .env
$EDITOR .env                # fill in TWITTER_*, LLM_API_KEY, optional PROXY_URL

# 3. Install + build
chmod +x deploy/deploy.sh && ./deploy/deploy.sh

# 4. Authenticate X (one-time)
.venv/bin/python -m src.main setup-cookies

# 5. Run
.venv/bin/python run_web.py
# → http://localhost:8000
```

Detailed setup, configuration knobs, and operations are in [`docs/DEPLOY.md`](docs/DEPLOY.md).

### Project layout

```
.
├── src/                    # Python backend (FastAPI + scanners + LLM)
├── web/                    # React 19 frontend (Vite + Tailwind)
├── tests/                  # pytest suite
├── deploy/                 # one-click deploy script
├── docs/                   # public documentation (bilingual)
├── scripts/                # utility scripts
└── .env.example            # config template
```

> Internal dev journals (`0-local/`, `1-memory/`, `OPERATIONS.md`), runtime data
> (`data/`, `output/`, `input/`), build artifacts, and `.env` are gitignored.

### Configuration

All runtime config is loaded from `.env` (see [`.env.example`](.env.example) for
the full list with comments). Key entries:

| Key | Required | Description |
|-----|----------|-------------|
| `TWITTER_USERNAME` / `TWITTER_EMAIL` / `TWITTER_PASSWORD` | recommended | password fallback when cookies expire |
| `LLM_PROVIDER` / `LLM_API_KEY` / `LLM_MODEL` / `LLM_BASE_URL` | yes | OpenAI-compatible endpoint |
| `TWITTER_PROXY_URL` or `PROXY_URL` | yes | residential proxy for X traffic |
| `LARK_WEBHOOK_URL` | optional | Feishu hourly digest |
| `BARK_KEY` | optional | iOS push for high-importance events |
| `SCAN_INTERVAL_MINUTES` | default 30 | scan cadence |

### Contributing

PRs welcome. Please read [`CONTRIBUTING.md`](CONTRIBUTING.md) and
[`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) first. Found a security issue? See
[`SECURITY.md`](SECURITY.md) — please do **not** open a public issue.

### License

[MIT](LICENSE).

---

## 中文

> ⚠️ **免责声明。** 本项目通过非官方方式（Twikit + Cookie 会话）读取 X 内容，
> 仅用于个人监控与研究。这可能违反 X 服务条款，**风险自担，仅可使用你自己的账号**。
> 详见 [`DISCLAIMER.md`](DISCLAIMER.md)。

### 功能

- **持续扫描** — 定时拉取 Twitter Global Trending、自定义搜索话题、首页时间线、
  关注列表。
- **LLM 分析** — 推文聚类成事件、热度打分、KOL 评估、生成中文摘要草稿。
- **Web 仪表盘** — React 19 SPA 展示事件 / 推文 / KOL / 草稿，支持手动触发扫描
  与按来源下钻。
- **推送集成** — 飞书 / Lark 摘要推送、Bark iOS 推送、可选 webhook 扇出。

### 技术栈

| 层 | 选型 |
|----|------|
| 后端 | Python 3.12+、FastAPI、SQLAlchemy、APScheduler |
| Twitter | [Twikit](https://github.com/d60/twikit) + Playwright 兜底 |
| LLM | AsyncOpenAI 兼容接口（MiniMax / OpenAI 等） |
| 前端 | React 19、TypeScript、Vite、Tailwind CSS |
| 存储 | SQLite（WAL 模式） |

### 快速开始

```bash
# 1. 克隆
git clone https://github.com/<your-org>/x-news.git && cd x-news

# 2. 配置
cp .env.example .env
$EDITOR .env                # 填入 TWITTER_*、LLM_API_KEY，按需要写 PROXY_URL

# 3. 安装并构建
chmod +x deploy/deploy.sh && ./deploy/deploy.sh

# 4. 认证 X（一次性）
.venv/bin/python -m src.main setup-cookies

# 5. 启动
.venv/bin/python run_web.py
# → http://localhost:8000
```

完整部署 / 配置 / 运维细节见 [`docs/DEPLOY.md`](docs/DEPLOY.md)。

### 目录结构

```
.
├── src/                    # Python 后端（FastAPI + 扫描器 + LLM）
├── web/                    # React 19 前端（Vite + Tailwind）
├── tests/                  # pytest 测试
├── deploy/                 # 一键部署脚本
├── docs/                   # 公开文档（双语）
├── scripts/                # 工具脚本
└── .env.example            # 配置模板
```

> 个人开发记录（`0-local/`、`1-memory/`、`OPERATIONS.md`）、运行时数据
> （`data/`、`output/`、`input/`）、构建产物以及 `.env` 都已通过 .gitignore 隔离。

### 配置说明

所有运行时配置在 `.env` 中（完整字段见 [`.env.example`](.env.example)，含注释）。
关键字段：

| 字段 | 必填 | 说明 |
|------|------|------|
| `TWITTER_USERNAME` / `TWITTER_EMAIL` / `TWITTER_PASSWORD` | 推荐 | Cookie 失效时密码兜底 |
| `LLM_PROVIDER` / `LLM_API_KEY` / `LLM_MODEL` / `LLM_BASE_URL` | 是 | OpenAI 兼容端点 |
| `TWITTER_PROXY_URL` 或 `PROXY_URL` | 是 | X 流量专用住宅代理 |
| `LARK_WEBHOOK_URL` | 可选 | 飞书摘要推送 |
| `BARK_KEY` | 可选 | iOS 高重要度事件推送 |
| `SCAN_INTERVAL_MINUTES` | 默认 30 | 扫描间隔（分钟） |

### 贡献

欢迎 PR。请先阅读 [`CONTRIBUTING.md`](CONTRIBUTING.md) 与
[`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)。发现安全问题请按
[`SECURITY.md`](SECURITY.md) 流程私下报告，**请不要直接开公开 issue**。

### 许可证

[MIT](LICENSE)。
