"""
Script BACKUP toàn bộ 1 bảng ra file (Excel + JSON).

- Excel: anh dễ xem, in ra, tra cứu
- JSON:  raw đầy đủ, dùng để restore nếu cần

Chạy:
    LARK_BASE_APP_TOKEN=<token> python3 src/backup_table.py \\
        --table "Thông tin TIKTOKER"
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import pandas as pd
from dotenv import load_dotenv
from rich.console import Console
from rich.progress import Progress, BarColumn, TextColumn, TimeElapsedColumn

from lark_client import LarkClient, LarkError

load_dotenv()
console = Console()


def flatten_value(v):
    """Convert giá trị cell phức tạp thành dạng đơn giản cho Excel."""
    if v is None:
        return ""
    if isinstance(v, list):
        parts = []
        for x in v:
            if isinstance(x, dict):
                parts.append(x.get("name") or x.get("text") or x.get("value") or x.get("link") or str(x))
            else:
                parts.append(str(x))
        return " | ".join(parts)
    if isinstance(v, dict):
        return v.get("text") or v.get("name") or v.get("value") or v.get("link") or str(v)
    return v


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--table", required=True, help="Tên bảng hoặc table_id")
    parser.add_argument("--app-token", help="App token override")
    parser.add_argument("--output", default="backups", help="Folder output")
    args = parser.parse_args()

    app_token = args.app_token or os.getenv("LARK_BASE_APP_TOKEN", "").split(",")[0].strip()
    if not app_token:
        console.print("[red]❌ Thiếu LARK_BASE_APP_TOKEN[/red]")
        return 1

    client = LarkClient()

    # ────── Find table ──────
    base = client.get_base(app_token)
    base_name = base.get("app", {}).get("name", "base")
    tables = client.list_tables(app_token)
    target = None
    for t in tables:
        if t["name"] == args.table or t["table_id"] == args.table:
            target = t
            break
    if not target:
        console.print(f"[red]Không tìm thấy bảng: {args.table}[/red]")
        return 1

    table_id = target["table_id"]
    table_name = target["name"]
    console.rule(f"[bold cyan]💾 BACKUP bảng: {table_name}")

    # ────── Get fields ──────
    fields = client.list_fields(app_token, table_id)
    field_names = [f["field_name"] for f in fields]
    console.print(f"   Cột: {len(fields)}")

    # ────── Read ALL records with progress ──────
    console.print("   Đang đọc TẤT CẢ records...")
    records: list[dict] = []
    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(bar_width=40),
        TextColumn("{task.completed} records"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("  Đọc...", total=None)
        for rec in client.iter_records(app_token, table_id, page_size=500):
            records.append(rec)
            progress.update(task, completed=len(records))

    total = len(records)
    console.print(f"   [green]✅ Đọc xong {total:,} records[/green]\n")

    # ────── Output paths ──────
    out_dir = Path(args.output)
    out_dir.mkdir(exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M")
    safe_name = re.sub(r"[^\w\s-]", "", table_name).strip().replace(" ", "-").lower()
    base_safe = re.sub(r"[^\w\s-]", "", base_name).strip().replace(" ", "-").lower()

    xlsx_path = out_dir / f"{base_safe}--{safe_name}--{ts}.xlsx"
    json_path = out_dir / f"{base_safe}--{safe_name}--{ts}.json"

    # ────── Save raw JSON (full fidelity) ──────
    console.print(f"   💾 Lưu JSON: [cyan]{json_path}[/cyan]")
    json_payload = {
        "base_name": base_name,
        "base_app_token": app_token,
        "table_name": table_name,
        "table_id": table_id,
        "backup_time": datetime.now().isoformat(),
        "field_count": len(fields),
        "record_count": total,
        "fields": fields,  # full field schema
        "records": records,  # full raw records
    }
    json_path.write_text(
        json.dumps(json_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    json_size_mb = json_path.stat().st_size / 1024 / 1024
    console.print(f"      Kích thước: {json_size_mb:.1f} MB")

    # ────── Save Excel (human-readable) ──────
    console.print(f"   💾 Lưu Excel: [cyan]{xlsx_path}[/cyan]")
    rows = []
    for r in records:
        row = {"_record_id": r.get("record_id", "")}
        rec_fields = r.get("fields") or {}
        for fname in field_names:
            row[fname] = flatten_value(rec_fields.get(fname))
        rows.append(row)
    df = pd.DataFrame(rows)
    # Excel có giới hạn 32k ký tự / cell, truncate nếu cần
    for col in df.columns:
        if df[col].dtype == object:
            df[col] = df[col].astype(str).str.slice(0, 32000)
    df.to_excel(xlsx_path, index=False)
    xlsx_size_mb = xlsx_path.stat().st_size / 1024 / 1024
    console.print(f"      Kích thước: {xlsx_size_mb:.1f} MB\n")

    console.rule("[bold green]✅ BACKUP HOÀN TẤT")
    console.print(
        f"\n[bold]Đã backup {total:,} records × {len(fields)} cột[/bold]\n"
        f"  📊 Excel: [cyan]{xlsx_path}[/cyan]\n"
        f"  📦 JSON:  [cyan]{json_path}[/cyan]\n\n"
        "[yellow]→ Hai file này là backup an toàn của anh.[/yellow]\n"
        "[yellow]  Nếu sau này có lỡ xoá data, dùng JSON để restore.[/yellow]\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
