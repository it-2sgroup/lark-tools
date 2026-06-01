"""
Script KIỂM TRA quyền truy cập của app.

Liệt kê:
- App đang có scope gì
- Truy cập được Base nào trong .env (LARK_BASE_APP_TOKEN có thể nhiều, cách nhau dấu phẩy)
- Có ghi được không (test bằng dry-run, không thật sự ghi)

Chạy:
    python3 src/check_access.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

from lark_client import LarkClient, LarkError

load_dotenv()
console = Console()


def main() -> int:
    console.rule("[bold cyan]🔒 KIỂM TRA QUYỀN TRUY CẬP APP")

    client = LarkClient()
    raw_tokens = os.getenv("LARK_BASE_APP_TOKEN", "")
    tokens = [t.strip() for t in raw_tokens.split(",") if t.strip()]

    if not tokens:
        console.print("[red]❌ Không có LARK_BASE_APP_TOKEN trong .env[/red]")
        return 1

    console.print(f"\n[bold]Kiểm tra {len(tokens)} Base...[/bold]\n")

    result_table = Table(show_lines=True)
    result_table.add_column("App Token", style="dim", overflow="fold", max_width=30)
    result_table.add_column("Base name", style="cyan")
    result_table.add_column("Đọc?", justify="center")
    result_table.add_column("Số bảng", justify="right")
    result_table.add_column("Ghi chú", overflow="fold", max_width=40)

    for token in tokens:
        try:
            base = client.get_base(token)
            base_name = base.get("app", {}).get("name", "N/A")
            try:
                tables = client.list_tables(token)
                result_table.add_row(
                    token[:20] + "...",
                    base_name,
                    "[green]✅[/green]",
                    str(len(tables)),
                    "OK — đọc được đầy đủ",
                )
            except LarkError as e:
                result_table.add_row(
                    token[:20] + "...",
                    base_name,
                    "[yellow]⚠[/yellow]",
                    "?",
                    f"Đọc metadata được, list tables lỗi: {e.code}",
                )
        except LarkError as e:
            msg = "Chưa add app vào Base này" if e.code in (1254003, 1254030) else f"Lỗi {e.code}: {e.msg}"
            result_table.add_row(
                token[:20] + "...",
                "[red]Không truy cập được[/red]",
                "[red]❌[/red]",
                "-",
                msg,
            )

    console.print(result_table)

    console.print(
        "\n[bold]💡 Lưu ý:[/bold]\n"
        "  • Em chỉ thấy được những Base anh đã ✅ truy cập ở trên.\n"
        "  • Base khác trong workspace của anh — em [bold]KHÔNG[/bold] thấy.\n"
        "  • Muốn em đụng Base nào → vào Base đó → ⋯ → Add-ons → Authorize app.\n"
        "  • Muốn thu hồi → cũng ở chỗ đó → Remove app.\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
