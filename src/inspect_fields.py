"""
Script PHÂN TÍCH CHUYÊN SÂU một số field cụ thể.

Cho mỗi field:
- Đọc TẤT CẢ records (không chỉ sample)
- Liệt kê unique values + count
- Show 5 sample records để xem thực tế
- Detect dạng giá trị (số 0, chuỗi rỗng, link records...)
- Đề xuất: xoá / giữ / cần check thủ công

Chạy:
    LARK_BASE_APP_TOKEN=<token> python3 src/inspect_fields.py \\
        --table "Thông tin TIKTOKER" \\
        --fields "Tổng Cast BOOKING SAIZA,Cast SISMO,..."
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.table import Table as RichTable

from lark_client import LarkClient

load_dotenv()
console = Console()


TYPE_NAMES = {
    1: "Text", 2: "Number", 3: "Single-select", 4: "Multi-select",
    5: "Date", 7: "Checkbox", 11: "Person", 13: "Phone", 15: "URL",
    17: "Attachment", 18: "Link", 19: "Lookup", 20: "Formula",
    1001: "CreatedTime", 1005: "AutoNumber", 1101: "Currency", 1102: "Rating",
}


def stringify(v) -> str:
    if v is None:
        return "<NULL>"
    if isinstance(v, list):
        if not v:
            return "<empty list>"
        parts = []
        for x in v[:3]:
            parts.append(stringify(x))
        if len(v) > 3:
            parts.append(f"... +{len(v) - 3} more")
        return "[" + ", ".join(parts) + "]"
    if isinstance(v, dict):
        return v.get("text") or v.get("name") or v.get("value") or v.get("link") or json.dumps(v, ensure_ascii=False)[:80]
    return str(v)


def classify_value(v) -> str:
    """Xác định 'loại' của value để phân nhóm: empty, zero, text, link..."""
    if v is None:
        return "<NULL>"
    if isinstance(v, str) and not v.strip():
        return "<empty string>"
    if isinstance(v, list) and not v:
        return "<empty list>"
    if isinstance(v, (int, float)) and v == 0:
        return "<zero (0)>"
    if isinstance(v, list):
        return f"<list of {len(v)}>"
    if isinstance(v, dict):
        return "<dict>"
    return stringify(v)[:80]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--table", required=True)
    parser.add_argument("--fields", required=True, help="Tên field cách nhau dấu phẩy")
    parser.add_argument("--app-token", help="App token override")
    parser.add_argument("--limit", type=int, default=0, help="Limit records (0 = all)")
    parser.add_argument("--output", default="reports")
    args = parser.parse_args()

    field_names = [x.strip() for x in args.fields.split(",") if x.strip()]
    app_token = args.app_token or os.getenv("LARK_BASE_APP_TOKEN", "").split(",")[0].strip()
    if not app_token:
        console.print("[red]❌ Thiếu app token[/red]")
        return 1

    client = LarkClient()

    # Find table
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

    # Get fields metadata
    all_fields = client.list_fields(app_token, table_id)
    fields_info = {f["field_name"]: f for f in all_fields}

    # Check existence
    missing = [n for n in field_names if n not in fields_info]
    if missing:
        console.print(f"[red]Không tìm thấy field: {missing}[/red]")
        return 1

    console.rule(f"[bold cyan]🔬 Phân tích sâu {len(field_names)} cột — '{table_name}'")

    # Read all records
    console.print("Đang đọc tất cả records...")
    records = []
    for rec in client.iter_records(app_token, table_id, page_size=500):
        records.append(rec)
        if args.limit and len(records) >= args.limit:
            break
    n = len(records)
    console.print(f"[green]✅ Đọc {n:,} records[/green]\n")

    # Analyze each field
    report_data = []
    for fname in field_names:
        finfo = fields_info[fname]
        ftype = finfo.get("type")
        ftype_name = TYPE_NAMES.get(ftype, f"type{ftype}")
        prop = finfo.get("property") or {}

        values = [r.get("fields", {}).get(fname) for r in records]
        # Phân loại values
        category_counter = Counter()
        sample_records = []  # 5 record có giá trị "đặc biệt"
        for r, v in zip(records, values):
            cat = classify_value(v)
            category_counter[cat] += 1
            if len(sample_records) < 5 and cat not in ("<NULL>", "<empty string>", "<empty list>"):
                sample_records.append({
                    "record_id": r.get("record_id"),
                    "value_raw": v,
                    "value_str": stringify(v),
                })

        non_null_pct = (n - category_counter.get("<NULL>", 0)) / n * 100 if n else 0

        # Show in console
        console.rule(f"[bold yellow]{fname}  ({ftype_name})")
        meta_parts = []
        if ftype == 18:
            meta_parts.append(f"Target table_id: {prop.get('table_id', '?')}")
        if ftype == 19:
            meta_parts.append(f"Lookup target field: {prop.get('target_field_id') or prop.get('look_up_field_id') or '?'}")
        if ftype == 20:
            meta_parts.append(f"Formula: {prop.get('formatter') or prop.get('formula_expression') or '?'}")
        if meta_parts:
            console.print("[dim]Metadata: " + " | ".join(meta_parts) + "[/dim]")

        console.print(f"Non-null: [bold]{non_null_pct:.1f}%[/bold] ({n - category_counter.get('<NULL>', 0):,}/{n:,})")
        console.print(f"Số nhóm giá trị: [bold]{len(category_counter)}[/bold]\n")

        # Top 10 categories
        t = RichTable(show_lines=False)
        t.add_column("Giá trị (rút gọn)", style="cyan", overflow="fold", max_width=60)
        t.add_column("Số record", justify="right")
        t.add_column("%", justify="right")
        for cat, cnt in category_counter.most_common(10):
            t.add_row(cat, f"{cnt:,}", f"{cnt/n*100:.1f}%")
        console.print(t)

        if sample_records:
            console.print("\n[bold]5 record có giá trị thực:[/bold]")
            for s in sample_records:
                console.print(f"  • [dim]{s['record_id']}[/dim] → {s['value_str']}")
        else:
            console.print("\n[yellow]⚠ Tất cả records đều rỗng[/yellow]")
        console.print()

        # Đề xuất
        suggestion = ""
        if n - category_counter.get("<NULL>", 0) == 0:
            suggestion = "🟢 XOÁ — không có data"
        elif category_counter.get("<zero (0)>", 0) > n * 0.95:
            suggestion = "🟢 XOÁ — 95%+ là 0"
        elif len(category_counter) == 1:
            suggestion = "🟡 XEM — chỉ 1 giá trị, có thể constant"
        elif (n - category_counter.get("<NULL>", 0)) / n < 0.05:
            suggestion = "🟡 XEM — fill <5%, ít dùng"
        else:
            suggestion = "🔴 GIỮ — có data đa dạng"
        console.print(f"[bold]Đề xuất: {suggestion}[/bold]\n")

        report_data.append({
            "field_name": fname,
            "type": ftype_name,
            "non_null_pct": non_null_pct,
            "total_records": n,
            "categories": dict(category_counter),
            "sample_records": [{"record_id": s["record_id"], "value": s["value_str"]} for s in sample_records],
            "suggestion": suggestion,
            "metadata": {
                "type_code": ftype,
                "property": prop,
            },
        })

    # Save markdown report
    out_dir = Path(args.output)
    out_dir.mkdir(exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M")
    md_path = out_dir / f"inspect-fields-{ts}.md"

    md_lines = [
        f"# 🔬 Phân tích chuyên sâu {len(field_names)} cột",
        "",
        f"- Bảng: **{table_name}**",
        f"- Records đọc: **{n:,}**",
        f"- Thời gian: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
        "## 📊 Tổng kết đề xuất",
        "",
        "| Field | Type | Non-null | Số nhóm | Đề xuất |",
        "|---|---|---:|---:|---|",
    ]
    for rd in report_data:
        md_lines.append(
            f"| **{rd['field_name']}** | {rd['type']} | {rd['non_null_pct']:.1f}% | "
            f"{len(rd['categories'])} | {rd['suggestion']} |"
        )
    md_lines += ["", "---", ""]

    for rd in report_data:
        md_lines += [
            f"## {rd['field_name']} ({rd['type']})",
            "",
            f"- Non-null: **{rd['non_null_pct']:.1f}%**",
            f"- Số nhóm giá trị: **{len(rd['categories'])}**",
            f"- Đề xuất: **{rd['suggestion']}**",
            "",
            "### Phân bố giá trị (top 10)",
            "",
            "| Giá trị | Số record | % |",
            "|---|---:|---:|",
        ]
        sorted_cats = sorted(rd["categories"].items(), key=lambda x: -x[1])[:10]
        for cat, cnt in sorted_cats:
            cat_disp = cat.replace("|", "\\|").replace("\n", " ")[:100]
            md_lines.append(f"| `{cat_disp}` | {cnt:,} | {cnt/n*100:.1f}% |")
        md_lines.append("")

        if rd["sample_records"]:
            md_lines += ["### 5 sample record có data", ""]
            for s in rd["sample_records"]:
                md_lines.append(f"- `{s['record_id']}` → {s['value'][:200]}")
            md_lines.append("")

    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    console.print(f"[green]✅ Đã xuất:[/green] {md_path}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
