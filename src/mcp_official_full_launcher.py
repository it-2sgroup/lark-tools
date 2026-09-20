#!/usr/bin/env python3
"""
Launcher "full" cho MCP chính thức của Lark (@larksuiteoapi/lark-mcp) —
bật TOÀN BỘ tool có trong gói (đọc từ lark_all_tools.txt), không chỉ 2
preset doc+calendar như mcp_official_launcher.py.

CẢNH BÁO: rất nhiều tool trong danh sách này thuộc domain mà app Lark
"KOC Booking Tools" CHƯA được cấp scope (app hiện chỉ có scope bitable:app
+ những gì preset.doc/preset.calendar cần). Bật tool ở đây không tự cấp
quyền — gọi các domain chưa được scope (hire, corehr, mail, admin, attendance...)
sẽ lỗi 403/permission denied cho tới khi bạn cấp thêm scope trong Lark
Developer Console rồi xin duyệt lại app.

Dùng để dò xem tool nào thực sự chạy được với scope hiện có, hoặc làm
tài liệu tham khảo — không nên dùng làm server mặc định vì danh sách
quá lớn (1255 tool) sẽ tốn context mỗi khi liệt kê tool.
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

tools_file = Path(__file__).resolve().parent / "lark_all_tools.txt"
tool_names = [line.strip() for line in tools_file.read_text(encoding="utf-8").splitlines() if line.strip()]
TOOLS = ",".join(tool_names)

os.execvp("npx", ["npx", "-y", "@larksuiteoapi/lark-mcp", "mcp", "-t", TOOLS])
