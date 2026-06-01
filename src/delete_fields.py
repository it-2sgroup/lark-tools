"""
Script XOÁ FIELD trong bảng Lark Base.

⚠️ THAO TÁC NGUY HIỂM — KHÔNG THỂ HOÀN TÁC.
⚠️ LUÔN BACKUP TRƯỚC KHI CHẠY.

Chạy:
    # Xoá theo file (mỗi dòng 1 tên field)
    LARK_BASE_APP_TOKEN=<token> python3 src/delete_fields.py \\
        --table "Thông tin TIKTOKER" --fields-file fields-to-delete.txt

    # Xoá theo tham số inline
    python3 src/delete_fields.py --table "..." \\
        --fields "Cột A,Cột B,Cột C"

    # Dry-run: chỉ in ra, không xoá thật
    python3 src/delete_fields.py --table "..." --fields "..." --dry-run
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table as RichTable

from lark_client import LarkClient, LarkError

load_dotenv()
console = Console()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--table", required=True, help="Tên bảng hoặc table_id")
    parser.add_argument("--app-token", help="App token override")
    parser.add_argument("--fields", help="Tên field cách nhau dấu phẩy")
    parser.add_argument("--fields-file", help="File text, mỗi dòng 1 tên field")
    parser.add_argument("--dry-run", action="store_true", help="Chỉ in, không xoá thật")
    parser.add_argument("--log-dir", default="reports", help="Folder log")
    args = parser.parse_args()

    # ────── Parse field list ──────
    fields_to_delete: list[str] = []
    if args.fields:
        fields_to_delete = [x.strip() for x in args.fields.split(",") if x.strip()]
    if args.fields_file:
        with open(args.fields_file, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    fields_to_delete.append(line)

    if not fields_to_delete:
        console.print("[red]❌ Phải truyền --fields hoặc --fields-file[/red]")
        return 1

    app_token = args.app_token or os.getenv("LARK_BASE_APP_TOKEN", "").split(",")[0].strip()
    if not app_token:
        console.print("[red]❌ Thiếu LARK_BASE_APP_TOKEN[/red]")
        return 1

    client = LarkClient()

    # ────── Find table ──────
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

    # ────── Get current fields, map name → field_id ──────
    all_fields = client.list_fields(app_token, table_id)
    name_to_id = {f["field_name"]: f["field_id"] for f in all_fields}
    name_to_type = {f["field_name"]: f.get("type") for f in all_fields}

    # ────── Resolve ──────
    resolved: list[tuple[str, str, int, str]] = []  # (name, field_id, type, status)
    for fname in fields_to_delete:
        if fname in name_to_id:
            resolved.append((fname, name_to_id[fname], name_to_type[fname], "READY"))
        else:
            resolved.append((fname, "", -1, "NOT_FOUND"))

    # ────── Show preview ──────
    mode_tag = "[yellow](DRY-RUN)[/yellow]" if args.dry_run else "[red](THẬT SỰ XOÁ)[/red]"
    console.rule(f"[bold]🗑  Chuẩn bị xoá {len(fields_to_delete)} field từ '{table_name}' {mode_tag}")

    t = RichTable(show_lines=False)
    t.add_column("#", style="dim", width=3)
    t.add_column("Tên field", style="cyan")
    t.add_column("Type", style="dim")
    t.add_column("Field ID", style="dim")
    t.add_column("Trạng thái")
    for i, (name, fid, ftype, status) in enumerate(resolved, 1):
        color = "yellow" if status == "READY" else "red"
        t.add_row(str(i), name, str(ftype) if ftype > 0 else "?", fid or "-", f"[{color}]{status}[/{color}]")
    console.print(t)
    console.print()

    not_found = [r for r in resolved if r[3] == "NOT_FOUND"]
    if not_found:
        console.print(f"[yellow]⚠ {len(not_found)} field không tìm thấy — sẽ bỏ qua[/yellow]\n")

    if args.dry_run:
        console.print("[yellow]Đây là dry-run — KHÔNG XOÁ thực sự. Bỏ --dry-run để xoá thật.[/yellow]")
        return 0

    # ────── Execute ──────
    console.print("[bold red]Bắt đầu xoá...[/bold red]\n")
    results = []
    for i, (name, fid, ftype, status) in enumerate(resolved, 1):
        if status != "READY":
            results.append({"name": name, "field_id": fid, "result": "skip", "error": status})
            continue
        try:
            client.delete_field(app_token, table_id, fid)
            console.print(f"  [green]✅ {i}/{len(resolved)}[/green] Đã xoá: [cyan]{name}[/cyan]")
            results.append({"name": name, "field_id": fid, "result": "ok", "error": ""})
        except LarkError as e:
            console.print(f"  [red]❌ {i}/{len(resolved)}[/red] {name}: [red]{e}[/red]")
            results.append({"name": name, "field_id": fid, "result": "fail", "error": str(e)})

    # ────── Summary ──────
    ok = sum(1 for r in results if r["result"] == "ok")
    fail = sum(1 for r in results if r["result"] == "fail")
    skip = sum(1 for r in results if r["result"] == "skip")

    console.print()
    console.rule(
        f"[bold green]✅ {ok} thành công[/bold green] · "
        f"[bold red]❌ {fail} lỗi[/bold red] · "
        f"[bold yellow]⏭ {skip} bỏ qua[/bold yellow]"
    )

    # ────── Log ──────
    log_dir = Path(args.log_dir)
    log_dir.mkdir(exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    log_path = log_dir / f"delete-log-{ts}.json"
    log_path.write_text(
        json.dumps({
            "timestamp": datetime.now().isoformat(),
            "table": table_name,
            "table_id": table_id,
            "app_token": app_token,
            "summary": {"ok": ok, "fail": fail, "skip": skip},
            "details": results,
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    console.print(f"\n[dim]📋 Log đã lưu: {log_path}[/dim]\n")
    return 0 if fail == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
