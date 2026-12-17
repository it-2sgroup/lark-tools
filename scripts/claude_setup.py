"""Cấu hình Claude cho lark-tools: đăng ký MCP `lark-base` và chèn quy tắc vào CLAUDE.md toàn máy.

Được scripts/install.sh gọi bằng python trong .venv của repo. Chạy lại nhiều lần an toàn:
chỉ ghi file khi có thay đổi, file cũ được sao lưu thành *.bak-lark-tools trước khi ghi.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

SERVER_NAME = "lark-base"
MARK_START = "<!-- lark-tools:start (tự sinh bởi lark-tools/scripts/install.sh, đừng sửa tay) -->"
MARK_END = "<!-- lark-tools:end -->"


def server_spec(repo: Path) -> dict:
    return {
        "command": os.path.abspath(sys.executable),  # python của .venv (không resolve symlink)
        "args": [str(repo / "src" / "mcp_server.py")],
        "env": {"LARK_ENV_FILE": str(repo / ".env")},
    }


def write_if_changed(path: Path, text: str) -> bool:
    old = path.read_text(encoding="utf-8") if path.exists() else None
    if old == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    if old is not None:
        shutil.copy2(path, path.with_name(path.name + ".bak-lark-tools"))
    tmp = path.with_name(path.name + ".tmp-lark-tools")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    return True


def upsert_mcp_json(path: Path, spec: dict) -> str:
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if data.get("mcpServers", {}).get(SERVER_NAME) == spec:
        return "đã có, giữ nguyên"
    data.setdefault("mcpServers", {})[SERVER_NAME] = spec
    write_if_changed(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    return "đã ghi"


def register_claude_code(spec: dict) -> None:
    claude = shutil.which("claude")
    if claude and not os.getenv("SKIP_CLAUDE_CLI"):
        subprocess.run([claude, "mcp", "remove", SERVER_NAME, "-s", "user"],
                       capture_output=True, text=True)
        res = subprocess.run(
            [claude, "mcp", "add-json", SERVER_NAME, json.dumps({"type": "stdio", **spec}), "-s", "user"],
            capture_output=True, text=True,
        )
        if res.returncode == 0:
            print(f"✓ Claude Code: đăng ký MCP {SERVER_NAME} bằng lệnh `claude mcp` (scope user)")
            return
        print(f"[!] `claude mcp add-json` lỗi, chuyển sang sửa file: {res.stderr.strip()[:200]}")
    path = Path(os.getenv("CLAUDE_JSON") or Path.home() / ".claude.json")
    print(f"✓ Claude Code ({path}): {upsert_mcp_json(path, {'type': 'stdio', **spec})}")


def desktop_config_path() -> Path | None:
    if os.getenv("CLAUDE_DESKTOP_CONFIG"):
        return Path(os.environ["CLAUDE_DESKTOP_CONFIG"])
    system = platform.system()
    if system == "Darwin":
        base = Path.home() / "Library" / "Application Support" / "Claude"
    elif system == "Windows":
        base = Path(os.getenv("APPDATA", Path.home() / "AppData" / "Roaming")) / "Claude"
    else:
        base = Path(os.getenv("XDG_CONFIG_HOME", Path.home() / ".config")) / "Claude"
    return base / "claude_desktop_config.json"


def register_claude_desktop(spec: dict) -> None:
    path = desktop_config_path()
    if path is None or not path.parent.exists():
        print("· Claude Desktop: chưa cài app trên máy → bỏ qua")
        return
    print(f"✓ Claude Desktop ({path}): {upsert_mcp_json(path, spec)}")


def update_claude_md(repo: Path) -> None:
    path = Path(os.getenv("CLAUDE_MD") or Path.home() / ".claude" / "CLAUDE.md")
    template = (repo / "scripts" / "claude-global-lark.md").read_text(encoding="utf-8")
    block = (
        MARK_START + "\n"
        + template.replace("{{REPO}}", str(repo)).replace("{{PYTHON}}", os.path.abspath(sys.executable)).strip()
        + "\n" + MARK_END
    )
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    if MARK_START.split(" (")[0] in old and MARK_END in old:
        head = old[: old.index(MARK_START.split(" (")[0])]
        tail = old[old.index(MARK_END) + len(MARK_END):]
        new = head + block + tail
    else:
        new = (old.rstrip() + "\n\n" if old.strip() else "") + block + "\n"
    changed = write_if_changed(path, new)
    print(f"✓ CLAUDE.md toàn máy ({path}): {'đã cập nhật' if changed else 'đã có, giữ nguyên'}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    repo = Path(ap.parse_args().repo).resolve()
    spec = server_spec(repo)
    register_claude_code(spec)
    register_claude_desktop(spec)
    update_claude_md(repo)


if __name__ == "__main__":
    main()
