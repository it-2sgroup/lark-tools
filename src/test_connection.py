"""
Script TEST KẾT NỐI Lark API.

Chạy:
    python3 src/test_connection.py

Kiểm tra:
1. ✅ Lấy được tenant_access_token (App ID + Secret đúng)
2. ✅ Truy cập được Base (đã add app vào Base)
3. ✅ List được các bảng trong Base
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Thêm folder src vào path để import được khi chạy từ root
sys.path.insert(0, str(Path(__file__).parent))

from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

from lark_client import LarkClient, LarkError

load_dotenv()
console = Console()


def main() -> int:
    console.rule("[bold cyan]🔌 TEST KẾT NỐI LARK API")

    # ────────── Kiểm tra biến môi trường ──────────
    app_id = os.getenv("LARK_APP_ID")
    app_secret = os.getenv("LARK_APP_SECRET")
    app_token = os.getenv("LARK_BASE_APP_TOKEN")
    domain = os.getenv("LARK_DOMAIN", "https://open.larksuite.com")

    if not app_id or app_id.startswith("cli_xxx"):
        console.print("[red]❌ Chưa điền LARK_APP_ID vào file .env[/red]")
        console.print("[yellow]   → Copy .env.example thành .env và điền credential thật[/yellow]")
        return 1
    if not app_secret or "xxxx" in app_secret:
        console.print("[red]❌ Chưa điền LARK_APP_SECRET vào file .env[/red]")
        return 1
    if not app_token or app_token.startswith("bascnXXX"):
        console.print("[red]❌ Chưa điền LARK_BASE_APP_TOKEN vào file .env[/red]")
        return 1

    console.print(f"   Domain:    [cyan]{domain}[/cyan]")
    console.print(f"   App ID:    [cyan]{app_id[:10]}...{app_id[-4:]}[/cyan]")
    console.print(f"   App Token: [cyan]{app_token}[/cyan]")
    console.print()

    client = LarkClient()

    # ────────── Test 1: Tenant Access Token ──────────
    console.print("[bold]Bước 1/3:[/bold] Lấy tenant_access_token...")
    try:
        token = client._get_tenant_access_token()
        console.print(f"[green]✅ OK[/green] — Token: {token[:20]}...{token[-6:]}")
    except LarkError as e:
        console.print(f"[red]❌ FAIL[/red] — {e}")
        if e.code == 10003:
            console.print("[yellow]   → App ID hoặc App Secret sai. Kiểm tra lại .env[/yellow]")
        elif e.code == 99991663:
            console.print("[yellow]   → App Secret sai[/yellow]")
        return 1
    console.print()

    # ────────── Test 2: Đọc Base metadata ──────────
    console.print("[bold]Bước 2/3:[/bold] Truy cập Base...")
    try:
        base_info = client.get_base(app_token)
        app = base_info.get("app", {})
        console.print(f"[green]✅ OK[/green]")
        console.print(f"   Tên Base:  [cyan]{app.get('name', 'N/A')}[/cyan]")
        console.print(f"   Revision:  {app.get('revision', 'N/A')}")
    except LarkError as e:
        console.print(f"[red]❌ FAIL[/red] — {e}")
        if e.code in (1254003, 1254030, 91402):
            console.print(
                "[yellow]   → App CHƯA được add vào Base này.[/yellow]\n"
                "[yellow]   → Mở Base trên Lark → ⋯ → Add-ons → tìm app → Authorize[/yellow]"
            )
        elif e.code == 1254004:
            console.print("[yellow]   → App Token sai. Kiểm tra URL Base lại[/yellow]")
        return 1
    console.print()

    # ────────── Test 3: List tables ──────────
    console.print("[bold]Bước 3/3:[/bold] Liệt kê các bảng trong Base...")
    try:
        tables = client.list_tables(app_token)
        console.print(f"[green]✅ OK[/green] — Tìm thấy [bold]{len(tables)}[/bold] bảng\n")

        tbl = Table(title="📋 Danh sách bảng", show_lines=True)
        tbl.add_column("#", style="dim", width=3)
        tbl.add_column("Tên bảng", style="cyan")
        tbl.add_column("Table ID", style="yellow")
        tbl.add_column("Revision", style="dim")
        for i, t in enumerate(tables, 1):
            tbl.add_row(
                str(i),
                t.get("name", "N/A"),
                t.get("table_id", "N/A"),
                str(t.get("revision", "")),
            )
        console.print(tbl)
    except LarkError as e:
        console.print(f"[red]❌ FAIL[/red] — {e}")
        return 1

    console.print()
    console.rule("[bold green]🎉 KẾT NỐI THÀNH CÔNG")
    console.print(
        "\n[bold]Bước tiếp theo:[/bold]\n"
        "  • Đọc dữ liệu thử:  [cyan]python3 src/read_base.py[/cyan]\n"
        "  • Tạo Base mới:     [cyan]python3 src/design_base.py[/cyan]\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
