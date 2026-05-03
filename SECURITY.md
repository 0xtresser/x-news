# Security Policy / 安全策略

## English

### Reporting a vulnerability

**Please do not open a public issue for security vulnerabilities.**

Instead, send a private report to the maintainer (contact details will be added
once a maintainer is designated — until then, use GitHub's
[private vulnerability reporting](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)
on this repository).

A good report includes:

- Affected component (file path, function, or feature)
- Reproduction steps (commands, inputs, environment)
- Impact (what an attacker can achieve)
- Suggested fix, if any

We aim to acknowledge reports within **72 hours** and ship a fix or mitigation
within **30 days** of triage. Coordinated disclosure is appreciated.

### Scope

In scope:

- Code in `src/`, `web/src/`, `scripts/`, `deploy/`
- Dependency advisories that meaningfully impact this project

Out of scope:

- Vulnerabilities in upstream dependencies (report those upstream first)
- Issues that require physical access to the machine running X-News
- Anti-bot detection by X / Twitter (this is by design — see `DISCLAIMER.md`)
- Findings that depend on misconfigured `.env` (e.g. committing real secrets)

### Hardening checklist for self-hosters

- Never commit `.env` or `data/cookies.json`. The repo's `.gitignore` already
  blocks both — verify with `git status` before any push.
- Use a dedicated X account, not your main one.
- Use a residential proxy with rotating IPs to reduce account flag risk.
- Restrict the FastAPI port (default `8000`) to localhost or a tunnel; do not
  expose it directly to the public internet without auth in front.
- Rotate API keys (LLM, Lark, Bark) and proxy credentials periodically.

---

## 中文

### 漏洞上报

**请不要直接开公开 issue 报告安全漏洞。**

请通过私下渠道联系维护者（联系方式确定后会更新；在此之前请使用 GitHub
[私密漏洞报告](https://docs.github.com/zh/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)
功能）。

一份合格的报告包含：

- 受影响组件（文件路径、函数或功能）
- 复现步骤（命令、输入、环境）
- 影响（攻击者能做什么）
- 建议的修复方案（如果有）

我们会在 **72 小时**内确认收到，**30 天**内 triage 完成并发布修复或缓解。
鼓励协同披露。

### 范围

在范围内：

- `src/`、`web/src/`、`scripts/`、`deploy/` 中的代码
- 实际影响本项目的依赖告警

不在范围内：

- 上游依赖自身的漏洞（请先向上游报告）
- 需要物理接触运行机器才能复现的问题
- X / Twitter 的反爬检测（这是预期的，见 `DISCLAIMER.md`）
- `.env` 配置错误导致的问题（如真实密钥被提交）

### 自部署加固清单

- 永远不要提交 `.env` 或 `data/cookies.json`。仓库的 `.gitignore` 已默认拦截，
  推送前请用 `git status` 验证。
- 使用专门的 X 账号，不要用日常主号。
- 使用带轮换 IP 的住宅代理，降低封号风险。
- 把 FastAPI 端口（默认 `8000`）限制在 localhost 或反向隧道里，不要直接暴露
  公网且无认证。
- 定期轮换 API key（LLM、Lark、Bark）和代理凭证。
