#!/usr/bin/env bash
# ============================================================
#  X-News — One-click Mac deployment script
#  Usage:  bash deploy/deploy.sh
# ============================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

# ---- Colors ----
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

info()  { echo -e "${GREEN}[✓]${NC} $*"; }
warn()  { echo -e "${YELLOW}[!]${NC} $*"; }
fail()  { echo -e "${RED}[✗]${NC} $*"; exit 1; }

# ---- Step 0: Prerequisites ----
echo ""
echo "========================================="
echo "  X-News 部署脚本 v0.3.0"
echo "========================================="
echo ""

# Check Python 3.11+
if ! command -v python3 &>/dev/null; then
  fail "未找到 python3。请安装 Python 3.11+：brew install python@3.12"
fi

PY_VERSION=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
PY_MAJOR=$(echo "$PY_VERSION" | cut -d. -f1)
PY_MINOR=$(echo "$PY_VERSION" | cut -d. -f2)
if [ "$PY_MAJOR" -lt 3 ] || [ "$PY_MINOR" -lt 11 ]; then
  fail "Python 版本 $PY_VERSION 过低，需要 >= 3.11。运行: brew install python@3.12"
fi
info "Python $PY_VERSION ✓"

# Check Node.js 18+
if ! command -v node &>/dev/null; then
  fail "未找到 node。请安装 Node.js 18+：brew install node"
fi

NODE_MAJOR=$(node -v | sed 's/v//' | cut -d. -f1)
if [ "$NODE_MAJOR" -lt 18 ]; then
  fail "Node.js 版本过低 ($(node -v))，需要 >= 18。运行: brew install node"
fi
info "Node.js $(node -v) ✓"

# ---- Step 1: Python venv + dependencies ----
echo ""
info "正在配置 Python 虚拟环境..."

cd "$PROJECT_DIR"

if [ ! -f ".venv/bin/python" ] || ! .venv/bin/python --version &>/dev/null; then
  [ -d ".venv" ] && rm -rf .venv
  python3 -m venv .venv
  info "创建虚拟环境 .venv/"
fi


.venv/bin/pip install --upgrade pip -q
.venv/bin/pip install -e "." -q
info "Python 依赖安装完成"

# ---- Step 2: Build React frontend ----
echo ""
info "正在构建 React 前端..."

cd "$PROJECT_DIR/web"

if ! npm install 2>&1; then
  warn "npm install 失败，清理 node_modules 后重试..."
  rm -rf node_modules package-lock.json
  npm install || fail "npm install 重试仍然失败"
fi
info "npm 依赖安装完成"

npm run build || fail "前端构建失败"
info "React 前端构建完成 → web/dist/"

# ---- Step 3: Initialize database ----
echo ""
info "正在初始化数据库..."

cd "$PROJECT_DIR"
python3 -c "from src.db.engine import init_db; init_db()"
info "数据库就绪 → data/x_news.db"

# ---- Step 4: Check .env ----
echo ""
if [ ! -f "$PROJECT_DIR/.env" ]; then
  warn "未找到 .env 文件！请复制 .env.example 并填写配置。"
  if [ -f "$PROJECT_DIR/.env.example" ]; then
    cp "$PROJECT_DIR/.env.example" "$PROJECT_DIR/.env"
    warn "已从 .env.example 创建 .env，请编辑填写真实配置。"
  fi
else
  info ".env 配置文件已存在"

  # Validate critical keys
  source_env() {
    while IFS='=' read -r key value; do
      # Skip comments and empty lines
      [[ "$key" =~ ^#.*$ ]] && continue
      [[ -z "$key" ]] && continue
      key=$(echo "$key" | xargs)
      value=$(echo "$value" | xargs)
      export "$key=$value" 2>/dev/null || true
    done < "$PROJECT_DIR/.env"
  }
  source_env

  [ -z "${TWITTER_USERNAME:-}" ] && warn "TWITTER_USERNAME 未配置"
  [ -z "${LLM_API_KEY:-}" ]      && warn "LLM_API_KEY 未配置"
fi

# ---- Step 5: Create data directory ----
mkdir -p "$PROJECT_DIR/data"
info "数据目录就绪 → data/"

# ---- Summary ----
echo ""
echo "========================================="
echo "  部署完成！"
echo "========================================="
echo ""
echo "启动方式："
echo ""
echo "  1. 启动 Web 服务（含自动扫描）："
echo "     .venv/bin/python run_web.py"
echo ""
echo "  2. 仅启动 API（不自动扫描）："
echo "     .venv/bin/python run_web.py --no-scheduler"
echo ""
echo "  3. 使用 CLI 工具："
echo "     .venv/bin/python -m src --help"
echo ""
echo "  4. 开发模式（前端热更新）："
echo "     .venv/bin/python run_web.py &          # 后端"
echo "     cd web && npm run dev        # 前端 (localhost:5173)"
echo ""
echo "访问地址："
echo "  Web 界面:  http://localhost:${WEB_PORT:-8000}"
echo "  API 文档:  http://localhost:${WEB_PORT:-8000}/docs"
echo ""
echo "外网访问推荐："
echo "  - Cloudflare Tunnel: cloudflared tunnel --url http://localhost:${WEB_PORT:-8000}"
echo "  - ngrok:             ngrok http ${WEB_PORT:-8000}"
echo ""
