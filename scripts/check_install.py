"""Kiểm tra cài đặt lark-tools: MCP server khởi động được, key Lark đã có và đăng nhập được chưa.

Không in ra App Secret. Thoát với mã 1 nếu MCP server không chạy; còn thiếu key thì vẫn
thoát mã 0 (key do người dùng cấp sau), chỉ in hướng dẫn.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path


def check_mcp(repo: Path) -> list[str]:
    env = {**os.environ, "LARK_ENV_FILE": str(repo / ".env"), "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.Popen(
        [sys.executable, str(repo / "src" / "mcp_server.py")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", env=env,
    )
    lines: queue.Queue[str] = queue.Queue()
    threading.Thread(target=lambda: [lines.put(l) for l in proc.stdout], daemon=True).start()
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "lark-tools-check", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    try:
        for m in msgs:
            proc.stdin.write(json.dumps(m) + "\n")
        proc.stdin.flush()
        while True:
            msg = json.loads(lines.get(timeout=60))
            if msg.get("id") == 2:
                return [t["name"] for t in msg["result"]["tools"]]
    except queue.Empty:
        err = proc.stderr.read() if proc.poll() is not None else ""
        raise RuntimeError(f"MCP server không trả lời sau 60 giây. {err[-500:]}")
    finally:
        proc.kill()


def is_placeholder(value: str | None) -> bool:
    return not value or "xxxx" in value.lower()


def check_keys(repo: Path) -> None:
    sys.path.insert(0, str(repo / "src"))
    from dotenv import dotenv_values, load_dotenv

    env_path = repo / ".env"
    load_dotenv(env_path, override=True)
    vals = dotenv_values(env_path)
    from lark_client import LarkClient, load_lark_apps

    if is_placeholder(vals.get("LARK_APP_ID")) or is_placeholder(vals.get("LARK_APP_SECRET")):
        print("· Key Lark: CHƯA CÓ (LARK_APP_ID / LARK_APP_SECRET trong .env còn trống) → chờ người dùng cấp.")
    else:
        try:
            LarkClient()._get_tenant_access_token()
            print(f"✓ Key Lark mặc định ({vals['LARK_APP_ID'][:8]}…): đăng nhập OK")
        except Exception as exc:  # noqa: BLE001
            print(f"✗ Key Lark mặc định ({vals['LARK_APP_ID'][:8]}…): LỖI {exc}")

    try:
        apps = load_lark_apps()
    except ValueError as exc:
        print(f"✗ LARK_APPS: {exc}")
        return
    for key in apps:
        try:
            LarkClient(app=key)._get_tenant_access_token()
            print(f"✓ LARK_APPS[{key}]: đăng nhập OK")
        except Exception as exc:  # noqa: BLE001
            print(f"✗ LARK_APPS[{key}]: LỖI {exc}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=str(Path(__file__).resolve().parent.parent))
    repo = Path(ap.parse_args().repo).resolve()

    try:
        tools = check_mcp(repo)
        print(f"✓ MCP lark-base chạy được: {len(tools)} tool ({', '.join(tools[:4])}, …)")
    except Exception as exc:  # noqa: BLE001
        print(f"✗ MCP lark-base KHÔNG chạy: {exc}")
        sys.exit(1)

    check_keys(repo)
    print("\nXONG. Mở phiên Claude MỚI (hoặc khởi động lại Claude) để nạp MCP lark-base.")


if __name__ == "__main__":
    main()
