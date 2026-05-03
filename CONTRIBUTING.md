# Contributing / 贡献指南

## English

Thanks for your interest in contributing! This document covers the basics.

### Before you start

1. **Open an issue first** for non-trivial changes (new features, refactors).
   For typo fixes or small bugfixes, a PR is fine.
2. Read [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md).
3. Make sure you can run the project locally (see [`README.md`](README.md) →
   Quick Start).

### Development setup

```bash
git clone https://github.com/<your-fork>/x-news.git && cd x-news
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e .[dev]   # or: pip install -r requirements.txt

cd web && npm install && cd ..
```

Run the app:

```bash
.venv/bin/python run_web.py --reload     # backend with hot reload
cd web && npm run dev                    # frontend dev server (separate shell)
```

### Coding standards

- **Python**: target 3.12+, use type hints, run `ruff check src/ tests/`
  before committing. Format with `ruff format` if installed.
- **TypeScript / React**: follow the existing patterns in `web/src/`. Run
  `npm run build` to catch type errors.
- **Code comments**: write in **English** even if the surrounding UI is Chinese.
- **UI copy / user-visible strings**: keep both English and Chinese in sync via
  `web/src/i18n/messages.ts`.

### Commits

- Use clear, imperative subject lines: `Add ai-trending category`,
  `Fix scan_run race when cookies expire`.
- Reference issues with `#NNN` in the body.
- Squash trivial fixup commits before opening a PR.

### Pull requests

A good PR:

- Has a focused scope (one feature / one bug). Split larger changes.
- Updates documentation if behavior changed (`README.md`, `docs/DEPLOY.md`).
- Adds or updates tests in `tests/` if logic changed.
- Passes `ruff check` and `pytest` locally.

### Tests

```bash
.venv/bin/pytest tests/                       # full suite
.venv/bin/pytest tests/test_proxy.py -v       # single file
.venv/bin/pytest -k "trending"                # by name
```

### Reporting bugs

Use the [Bug report template](.github/ISSUE_TEMPLATE/bug_report.yml). Include:

- Python version, OS, relevant `.env` settings (with secrets redacted)
- Exact command and full error output
- What you expected vs what happened

---

## 中文

感谢有兴趣贡献！本文档说明基础流程。

### 开始之前

1. **改动较大时请先开 issue** 讨论（新功能、重构）。错别字或小修小补可以直接 PR。
2. 阅读 [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)。
3. 确保能在本地跑起来（见 [`README.md`](README.md) 快速开始）。

### 本地开发

```bash
git clone https://github.com/<your-fork>/x-news.git && cd x-news
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e .[dev]   # 或：pip install -r requirements.txt

cd web && npm install && cd ..
```

运行：

```bash
.venv/bin/python run_web.py --reload     # 后端热重载
cd web && npm run dev                    # 前端 dev server（另开一个终端）
```

### 代码规范

- **Python**：3.12+，写类型注解；提交前跑 `ruff check src/ tests/`；
  装了 `ruff format` 的话也格式化一下。
- **TypeScript / React**：跟 `web/src/` 现有写法保持一致；
  跑 `npm run build` 检查类型错误。
- **代码注释**：用**英文**，即便周围 UI 是中文。
- **UI 文案 / 用户可见字符串**：通过 `web/src/i18n/messages.ts` 双语保持同步。

### 提交信息

- 主题行用祈使句、清晰：`Add ai-trending category`、
  `Fix scan_run race when cookies expire`。
- body 里用 `#NNN` 引用 issue。
- 开 PR 前把无意义的 fixup commit squash 掉。

### Pull Request

好的 PR：

- 范围聚焦（一个功能 / 一个 bug），更大的改动请拆分。
- 行为变化时更新文档（`README.md`、`docs/DEPLOY.md`）。
- 逻辑变化时在 `tests/` 加 / 改测试。
- 本地跑通 `ruff check` 与 `pytest`。

### 测试

```bash
.venv/bin/pytest tests/                       # 全量
.venv/bin/pytest tests/test_proxy.py -v       # 单文件
.venv/bin/pytest -k "trending"                # 按名字
```

### 报 Bug

请用 [Bug report 模板](.github/ISSUE_TEMPLATE/bug_report.yml)。包含：

- Python 版本、操作系统、相关 `.env` 设置（密钥要脱敏）
- 完整命令与完整报错输出
- 预期行为 vs 实际行为
