# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [SemVer 2.0.0](https://semver.org/lang/zh-CN/spec/v2.0.0.html)。

## [Unreleased]

### Added / 新增
- Open-source project scaffolding: `LICENSE` (MIT), bilingual `README.md`,
  `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `DISCLAIMER.md`,
  `.editorconfig`, `.gitattributes`, GitHub issue / PR templates, CI workflow,
  Dependabot config.
- `trending:ai` global trending category (mirrors crypto / technology / news
  flow against X's Global Trending page).

### Changed / 变更
- Hardened `.gitignore`: explicitly excludes `1-memory/`, `OPERATIONS.md`,
  `input/`, `.claude/`, additional secret-shaped patterns.
- Renamed `2-docs/` → `docs/` for OSS convention.
- Moved `OPERATIONS.md` (internal Chinese ops manual with personal paths)
  into `0-local/`; public deploy guide remains at `docs/DEPLOY.md`.

### Removed / 移除
- Stale `.env.bak.014` backup, root-level `__pycache__/`, root-level
  `.DS_Store`.

### Security / 安全
- See `SECURITY.md` for the disclosure process and hardening checklist.
