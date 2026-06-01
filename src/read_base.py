"""
Script ĐỌC DỮ LIỆU từ Lark Base.

Chạy:
    python3 src/read_base.py
    python3 src/read_base.py --table "Booking"    # Đọc table cụ thể theo tên
    python3 src/read_base.py --table tblxxx --limit 50

Output:
    - In ra terminal danh sách bảng + sample data
    - (Tuỳ chọn) Export ra Excel: --export data.xlsx
"""

from __future__ import annotations

import argparse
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


def format_cell(value):
    """Format giá trị cell cho dễ đọc trong terminal."""
    if value is None:
        return "-"
    if isinstance(value, list):
        # Person field, multi-select, attachment...
        parts = []
        for v in value:
            if isinstance(v, dict):
                parts.append(v.get("name") or v.get("text") or v.get("value") or str(v)[:30])
            else:
                parts.append(str(v))
        return ", ".join(parts)
    if isinstance(value, dict):
        return value.get("text") or value.get("value") or str(value)[:50]
    s = str(value)
    return s[:80] + "..." if len(s) > 80 else s


def main() -> int:
    parser = argparse.ArgumentParser(description="Đọc dữ liệu từ Lark Base")
    parser.add_argument("--table", help="Tên bảng hoặc Table ID (mặc định: bảng đầu tiên)")
    parser.add_argument("--limit", type=int, default=10, help="Số record tối đa (default 10)")
    parser.add_argument("--export", help="Xuất ra file Excel/CSV (ví dụ: data.xlsx)")
    parser.add_argument("--all", action="store_true", help="Đọc tất cả record (bỏ qua --limit)")
    args = parser.parse_args()

    app_token = os.getenv("LARK_BASE_APP_TOKEN")
    if not app_token:
        console.print("[red]❌ Thiếu LARK_BASE_APP_TOKEN trong .env[/red]")
        return 1

    client = LarkClient()

    # ────── List tables ──────
    console.rule(f"[bold cyan]📂 Base: {app_token}")
    try:
        tables = client.list_tables(app_token)
    except LarkError as e:
        console.print(f"[red]❌ Lỗi list tables: {e}[/red]")
        return 1

    if not tables:
        console.print("[yellow]Base này không có bảng nào[/yellow]")
        return 0

    console.print(f"\n[bold]Tổng số bảng:[/bold] {len(tables)}")
    for i, t in enumerate(tables, 1):
        console.print(f"  {i}. [cyan]{t['name']}[/cyan]  [dim]{t['table_id']}[/dim]")

    # ────── Chọn bảng ──────
    target_table = None
    if args.table:
        for t in tables:
            if t["name"] == args.table or t["table_id"] == args.table:
                target_table = t
                break
        if not target_table:
            console.print(f"[red]❌ Không tìm thấy bảng '{args.table}'[/red]")
            return 1
    else:
        target_table = tables[0]

    table_id = target_table["table_id"]
    table_name = target_table["name"]
    console.rule(f"[bold green]📋 Đọc bảng: {table_name}")

    # ────── List fields ──────
    try:
        fields = client.list_fields(app_token, table_id)
    except LarkError as e:
        console.print(f"[red]❌ Lỗi đọc fields: {e}[/red]")
        return 1

    console.print(f"\n[bold]Các cột ({len(fields)}):[/bold]")
    field_table = Table(show_lines=False)
    field_table.add_column("Tên cột", style="cyan")
    field_table.add_column("Type", style="yellow")
    field_table.add_column("Field ID", style="dim")
    for f in fields:
        field_table.add_row(
            f.get("field_name", "?"),
            str(f.get("type", "?")),
            f.get("field_id", "?"),
        )
    console.print(field_table)

    # ────── Read records ──────
    console.print("\n[bold]Đang đọc records...[/bold]")
    limit = 100_000 if args.all else args.limit
    records = []
    try:
        for rec in client.iter_records(app_token, table_id):
            records.append(rec)
            if len(records) >= limit:
                break
    except LarkError as e:
        console.print(f"[red]❌ Lỗi đọc records: {e}[/red]")
        return 1

    console.print(f"[green]✅ Đọc được {len(records)} records[/green]\n")

    if not records:
        console.print("[yellow]Bảng rỗng[/yellow]")
        return 0

    # ────── Hiển thị sample ──────
    show_n = min(10, len(records))
    console.print(f"[bold]Sample {show_n} records đầu:[/bold]\n")
    field_names = [f["field_name"] for f in fields[:6]]  # tối đa 6 cột cho dễ nhìn
    sample_table = Table(show_lines=True)
    sample_table.add_column("#", style="dim", width=3)
    for name in field_names:
        sample_table.add_column(name, overflow="fold", max_width=25)
    for i, rec in enumerate(records[:show_n], 1):
        row_fields = rec.get("fields", {})
        row = [str(i)]
        for name in field_names:
            row.append(format_cell(row_fields.get(name)))
        sample_table.add_row(*row)
    console.print(sample_table)

    if len(fields) > 6:
        console.print(f"[dim](Còn {len(fields)-6} cột khác không hiển thị)[/dim]")

    # ────── Export ──────
    if args.export:
        try:
            import pandas as pd
        except ImportError:
            console.print("[red]Cần cài pandas: pip install pandas openpyxl[/red]")
            return 1

        rows = []
        for rec in records:
            row = {"_record_id": rec.get("record_id", "")}
            for name, value in rec.get("fields", {}).items():
                row[name] = format_cell(value)
            rows.append(row)
        df = pd.DataFrame(rows)

        if args.export.endswith(".csv"):
            df.to_csv(args.export, index=False, encoding="utf-8-sig")
        else:
            df.to_excel(args.export, index=False)
        console.print(f"\n[green]✅ Đã xuất {len(rows)} records → {args.export}[/green]")

    return 0


if __name__ == "__main__":
    sys.exit(main())
