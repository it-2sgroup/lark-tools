#!/usr/bin/env python3
"""
Launcher cho MCP chính thức của Lark (@larksuiteoapi/lark-mcp).

Chỉ để map tên biến môi trường — .env dùng LARK_APP_ID/LARK_APP_SECRET (khớp
với lark_client.py), còn CLI chính thức đọc APP_ID/APP_SECRET/LARK_DOMAIN.
Không đặt secret trực tiếp trong .mcp.json, tương tự cách mcp_server.py load .env.

Preset dùng preset.doc.default + preset.calendar.default — Bitable đã có
mcp_server.py (lark-base) phụ trách riêng, tránh hai server cùng tranh tool
tên gần giống nhau.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

REPO_DIR = Path(__file__).resolve().parent.parent
env_file = os.getenv("LARK_ENV_FILE") or str(REPO_DIR / ".env")
load_dotenv(env_file)

os.environ["APP_ID"] = os.environ.get("LARK_APP_ID", "")
os.environ["APP_SECRET"] = os.environ.get("LARK_APP_SECRET", "")
os.environ["LARK_DOMAIN"] = os.environ.get("LARK_DOMAIN", "https://open.larksuite.com")

if not os.environ["APP_ID"] or not os.environ["APP_SECRET"]:
    sys.exit("Thiếu LARK_APP_ID/LARK_APP_SECRET trong .env — kiểm tra lark-tools/.env")

TOOLS = "preset.doc.default,preset.calendar.default"

os.execvp("npx", ["npx", "-y", "@larksuiteoapi/lark-mcp", "mcp", "-t", TOOLS])
