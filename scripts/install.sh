#!/usr/bin/env bash
# ──────────────────────────────────────────────────────────────────────────────
# Cài lark-tools + MCP server `lark-base` cho Claude, từ A đến Z, không hỏi gì.
#
#   curl -fsSL https://raw.githubusercontent.com/it-2sgroup/lark-tools/main/scripts/install.sh | bash
#
# Chạy lại bao nhiêu lần cũng được (idempotent): repo được cập nhật, gói được cài
# bù, cấu hình Claude được ghi đè đúng chỗ, file .env có sẵn KHÔNG bị đụng tới.
#
# Biến môi trường tuỳ chọn (để mặc định là được):
#   LARK_TOOLS_DIR      nơi cài          (mặc định: ~/code/it-2sgroup/lark-tools)
#   LARK_TOOLS_REPO     URL repo         (mặc định: https://github.com/it-2sgroup/lark-tools.git)
#   LARK_TOOLS_BRANCH   nhánh            (mặc định: main)
#   CLAUDE_JSON         config Claude Code      (mặc định: ~/.claude.json)
#   CLAUDE_MD           CLAUDE.md toàn máy      (mặc định: ~/.claude/CLAUDE.md)
#   CLAUDE_DESKTOP_CONFIG  config Claude Desktop (mặc định: theo hệ điều hành)
#   SKIP_CLAUDE_CLI=1   không dùng lệnh `claude mcp`, sửa thẳng file JSON
# ──────────────────────────────────────────────────────────────────────────────
set -euo pipefail

REPO_URL="${LARK_TOOLS_REPO:-https://github.com/it-2sgroup/lark-tools.git}"
BRANCH="${LARK_TOOLS_BRANCH:-main}"
DIR="${LARK_TOOLS_DIR:-$HOME/code/it-2sgroup/lark-tools}"
PY_VERSION="3.12"

step() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[33m[!] %s\033[0m\n' "$*" >&2; }
die()  { printf '\033[31m[x] %s\033[0m\n' "$*" >&2; exit 1; }

case "$(uname -s)" in
  Darwin) OS=mac ;;
  Linux) OS=linux ;;
  MINGW*|MSYS*|CYGWIN*) OS=windows ;;
  *) OS=other ;;
esac

# ── 1. uv (quản lý Python) ───────────────────────────────────────────────────
step "1/7 Kiểm tra uv"
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
if ! command -v uv >/dev/null 2>&1; then
  command -v curl >/dev/null 2>&1 || die "Máy chưa có curl để tải uv."
  echo "Chưa có uv → cài từ astral.sh"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
  command -v uv >/dev/null 2>&1 || die "Cài uv xong nhưng không tìm thấy lệnh uv."
fi
uv --version

# ── 2. Tải / cập nhật repo ───────────────────────────────────────────────────
step "2/7 Tải repo vào $DIR"
mkdir -p "$(dirname "$DIR")"
if [ -d "$DIR/.git" ]; then
  if command -v git >/dev/null 2>&1; then
    git -C "$DIR" pull --ff-only origin "$BRANCH" \
      || warn "Không cập nhật được repo (có thay đổi cục bộ?) → dùng bản đang có."
  fi
elif [ -e "$DIR" ] && [ -n "$(ls -A "$DIR" 2>/dev/null)" ]; then
  [ -f "$DIR/src/mcp_server.py" ] || die "$DIR đã có file khác, không phải lark-tools. Đặt LARK_TOOLS_DIR khác."
  echo "Thư mục đã có lark-tools (không phải git clone) → dùng bản đang có."
elif command -v git >/dev/null 2>&1; then
  git clone --branch "$BRANCH" "$REPO_URL" "$DIR"
else
  # Không có git (thường gặp trên Mac mới): tải bản nén, không cần Xcode tools
  echo "Máy chưa có git → tải bản nén từ GitHub"
  TARBALL="${REPO_URL%.git}/archive/refs/heads/$BRANCH.tar.gz"
  mkdir -p "$DIR"
  curl -fsSL "$TARBALL" | tar -xz -C "$DIR" --strip-components=1
fi
[ -f "$DIR/src/mcp_server.py" ] || die "Không thấy $DIR/src/mcp_server.py sau khi tải."
cd "$DIR"

# ── 3. Python + môi trường ảo ────────────────────────────────────────────────
step "3/7 Tạo môi trường Python $PY_VERSION (.venv)"
if [ "$OS" = windows ]; then VENV_PY="$DIR/.venv/Scripts/python.exe"; else VENV_PY="$DIR/.venv/bin/python"; fi
if [ -x "$VENV_PY" ] && "$VENV_PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
  echo "Đã có .venv ($("$VENV_PY" --version))"
else
  rm -rf "$DIR/.venv"
  uv venv --python "$PY_VERSION" "$DIR/.venv"
fi

step "4/7 Cài thư viện"
uv pip install --python "$VENV_PY" -r requirements.txt

# ── 5. File .env (key do người dùng cấp sau) ────────────────────────────────
step "5/7 Chuẩn bị file .env"
if [ -f .env ]; then
  echo "Đã có .env → giữ nguyên."
else
  cp .env.example .env
  echo "Đã tạo .env từ .env.example (key để trống, người dùng sẽ cấp sau)."
fi
chmod 600 .env 2>/dev/null || true

# ── 6. Đăng ký MCP + CLAUDE.md toàn máy ─────────────────────────────────────
step "6/7 Cấu hình Claude (MCP lark-base + CLAUDE.md toàn máy)"
"$VENV_PY" scripts/claude_setup.py --repo "$DIR"

# ── 7. Kiểm tra ─────────────────────────────────────────────────────────────
step "7/7 Kiểm tra cài đặt"
"$VENV_PY" scripts/check_install.py --repo "$DIR"
