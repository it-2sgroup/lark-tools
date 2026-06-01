"""
Script PHÂN TÍCH ĐỘ QUAN TRỌNG của từng cột trong 1 bảng.

Cho mỗi field, đánh giá:
- Fill rate: % record có data
- Unique values: số giá trị khác nhau
- Có nằm trong Formula/Lookup của field khác? (dependency)
- Có name kiểu "Bản sao", "Copy of"?
- Có là Auto field (Created Time, Record ID...)?

Phân loại thành 4 mức:
  🟢 SAFE_TO_DELETE  - Gần như chắc chắn không dùng (fill <5%, hoặc tên Bản sao)
  🟡 LIKELY_UNUSED   - Có thể xoá nhưng cần check (fill thấp, không có dependency)
  🟠 REVIEW          - Cần anh review kỹ
  🔴 KEEP            - Có dùng (fill cao, hoặc là dependency)

Output: file Markdown trong reports/

Chạy:
    LARK_BASE_APP_TOKEN=<token> python3 src/analyze_columns.py \\
        --table "Thông tin TIKTOKER" --sample 500
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table as RichTable

from lark_client import LarkClient, LarkError

load_dotenv()
console = Console()


TYPE_NAMES = {
    1: "Text", 2: "Number", 3: "Single-select", 4: "Multi-select",
    5: "Date", 7: "Checkbox", 11: "Person", 13: "Phone", 15: "URL",
    17: "Attachment", 18: "Link", 19: "Lookup", 20: "Formula",
    21: "TwoWayLink", 22: "Location", 23: "GroupChat",
    1001: "CreatedTime", 1002: "ModifiedTime", 1003: "CreatedUser",
    1004: "ModifiedUser", 1005: "AutoNumber", 1100: "Progress",
    1101: "Currency", 1102: "Rating", 1103: "Email", 99: "Barcode",
}

# Field types không thể xoá an toàn (auto-managed)
AUTO_FIELD_TYPES = {1001, 1002, 1003, 1004, 1005}


def is_empty_value(v) -> bool:
    """Check value có rỗng không."""
    if v is None:
        return True
    if isinstance(v, str) and not v.strip():
        return True
    if isinstance(v, list) and len(v) == 0:
        return True
    if isinstance(v, dict) and not v:
        return True
    return False


def extract_value_for_uniqueness(v) -> str:
    """Convert value thành string để đếm unique."""
    if v is None:
        return ""
    if isinstance(v, list):
        return "|".join(extract_value_for_uniqueness(x) for x in v)
    if isinstance(v, dict):
        return v.get("text") or v.get("name") or v.get("value") or str(v)[:50]
    return str(v)[:100]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--table", required=True, help="Tên bảng hoặc table_id")
    parser.add_argument("--app-token", help="App token override")
    parser.add_argument("--sample", type=int, default=500, help="Số record sample (default 500)")
    parser.add_argument("--output", default="reports", help="Folder output")
    args = parser.parse_args()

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
    console.rule(f"[bold cyan]🔬 Phân tích cột bảng: {table_name}")

    # ────── Get fields ──────
    fields = client.list_fields(app_token, table_id)
    console.print(f"   Số cột: [bold]{len(fields)}[/bold]")

    # ────── Sample records ──────
    console.print(f"   Đang đọc {args.sample} records sample...")
    records = []
    for rec in client.iter_records(app_token, table_id, page_size=500):
        records.append(rec)
        if len(records) >= args.sample:
            break
    console.print(f"   [green]✅ Đọc {len(records)} records[/green]\n")

    if not records:
        console.print("[yellow]Bảng trống[/yellow]")
        return 0

    # ────── Tính fill rate / unique cho mỗi field ──────
    n = len(records)
    field_stats: dict[str, dict] = {}
    for f in fields:
        fname = f["field_name"]
        values = [r.get("fields", {}).get(fname) for r in records]
        non_empty = [v for v in values if not is_empty_value(v)]
        unique_vals = set(extract_value_for_uniqueness(v) for v in non_empty)
        field_stats[fname] = {
            "field_id": f.get("field_id"),
            "type": f.get("type"),
            "type_name": TYPE_NAMES.get(f.get("type"), f"type{f.get('type')}"),
            "property": f.get("property") or {},
            "fill_count": len(non_empty),
            "fill_rate": len(non_empty) / n * 100,
            "unique_count": len(unique_vals),
            "sample_values": list(unique_vals)[:3],
            "raw_field": f,
        }

    # ────── Phát hiện dependency: Formula/Lookup references field nào? ──────
    # Note: Lark API trả về formula chỉ dưới dạng expression. Mình parse chuỗi xem có nhắc tên field nào không.
    deps: dict[str, set[str]] = {fname: set() for fname in field_stats}  # field → list field nó được nhắc bởi
    for f in fields:
        prop = f.get("property") or {}
        ftype = f.get("type")
        formula_expr = ""
        if ftype == 20:  # Formula
            formula_expr = prop.get("formatter") or prop.get("formula_expression") or ""
        if ftype == 19:  # Lookup
            # Lookup tham chiếu field qua field_id, không chắc parse được tên
            target_fid = prop.get("target_field_id") or prop.get("look_up_field_id") or ""
            # tìm field có id đó
            for fname, info in field_stats.items():
                if info["field_id"] == target_fid:
                    deps[fname].add(f["field_name"])

        # Parse formula expression cho text reference
        if formula_expr:
            for other_name in field_stats:
                if other_name == f["field_name"]:
                    continue
                # Field references trong Lark formula thường là CurrentValue.[field name] hoặc [field name]
                if other_name in formula_expr:
                    deps[other_name].add(f["field_name"])

    # ────── Phân loại độ quan trọng ──────
    categorized = {"SAFE": [], "LIKELY": [], "REVIEW": [], "KEEP": []}
    for fname, stat in field_stats.items():
        ftype = stat["type"]
        fill = stat["fill_rate"]
        is_auto = ftype in AUTO_FIELD_TYPES
        is_dup_name = bool(re.match(r"^(bản sao|copy of)\b", fname.lower()))
        has_deps = bool(deps[fname])
        is_test_name = fname.lower() in ("test", "untitled", "field 1", "field")

        reason = []
        category = "KEEP"

        # Tier 🟢 SAFE
        if is_dup_name and fill < 50:
            category = "SAFE"
            reason.append("Tên 'Bản sao' + ít dùng")
        elif fill < 1 and not has_deps:
            category = "SAFE"
            reason.append(f"Trống 100% ({stat['fill_count']}/{n})")
        elif is_test_name:
            category = "SAFE"
            reason.append("Tên có vẻ là test")

        # Tier 🟡 LIKELY
        elif fill < 5 and not has_deps and not is_auto:
            category = "LIKELY"
            reason.append(f"Fill rate rất thấp: {fill:.1f}% ({stat['fill_count']}/{n})")
        elif is_dup_name and fill < 100:
            category = "LIKELY"
            reason.append("Tên 'Bản sao'")
        elif stat["unique_count"] <= 1 and fill > 0:
            category = "LIKELY"
            reason.append(f"Chỉ có 1 giá trị duy nhất, không phân biệt được")

        # Tier 🟠 REVIEW
        elif fill < 20 and not has_deps and not is_auto:
            category = "REVIEW"
            reason.append(f"Fill rate thấp: {fill:.1f}%")
        elif is_auto:
            category = "REVIEW"
            reason.append("Auto field (CreatedTime/ID...) - thường giữ lại")

        # Tier 🔴 KEEP
        else:
            category = "KEEP"
            if has_deps:
                reason.append(f"Có {len(deps[fname])} field khác phụ thuộc")
            if fill >= 50:
                reason.append(f"Fill rate cao: {fill:.1f}%")

        if has_deps:
            reason.append(f"Được dùng bởi: {', '.join(list(deps[fname])[:3])}")

        categorized[category].append({
            "field_name": fname,
            "type_name": stat["type_name"],
            "fill_rate": stat["fill_rate"],
            "fill_count": stat["fill_count"],
            "unique_count": stat["unique_count"],
            "sample": stat["sample_values"],
            "reason": " | ".join(reason),
            "field_id": stat["field_id"],
        })

    # ────── In console ──────
    console.print(f"[bold]Tổng {len(field_stats)} cột — phân loại:[/bold]")
    console.print(f"  🟢 [green]SAFE_TO_DELETE[/green]: {len(categorized['SAFE'])} cột")
    console.print(f"  🟡 [yellow]LIKELY_UNUSED[/yellow]: {len(categorized['LIKELY'])} cột")
    console.print(f"  🟠 [orange1]REVIEW[/orange1]:         {len(categorized['REVIEW'])} cột")
    console.print(f"  🔴 [red]KEEP[/red]:           {len(categorized['KEEP'])} cột")
    console.print()

    for tier_key, tier_label, tier_color in [
        ("SAFE", "🟢 SAFE_TO_DELETE — gần như chắc xoá được", "green"),
        ("LIKELY", "🟡 LIKELY_UNUSED — nên check qua", "yellow"),
        ("REVIEW", "🟠 REVIEW — cần xem kỹ", "orange1"),
    ]:
        items = categorized[tier_key]
        if not items:
            continue
        console.print(f"[bold {tier_color}]{tier_label}[/bold {tier_color}]")
        t = RichTable(show_lines=False)
        t.add_column("Tên field", style="cyan")
        t.add_column("Type", style="dim")
        t.add_column("Fill%", justify="right")
        t.add_column("# uniq", justify="right")
        t.add_column("Lý do", overflow="fold", max_width=50)
        for it in sorted(items, key=lambda x: x["fill_rate"]):
            t.add_row(
                it["field_name"],
                it["type_name"],
                f"{it['fill_rate']:.1f}",
                str(it["unique_count"]),
                it["reason"],
            )
        console.print(t)
        console.print()

    # ────── Xuất Markdown ──────
    out_dir = Path(args.output)
    out_dir.mkdir(exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M")
    safe_table_name = re.sub(r"[^\w\s-]", "", table_name).strip().replace(" ", "-").lower()
    md_path = out_dir / f"columns-analysis-{safe_table_name}-{ts}.md"

    md_lines = [
        f"# 🔬 Phân tích cột bảng: **{table_name}**",
        "",
        f"- App Token: `{app_token}`",
        f"- Table ID: `{table_id}`",
        f"- Tổng cột: **{len(field_stats)}**",
        f"- Records sample: {n}",
        f"- Thời gian phân tích: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
        "## 📊 Phân loại",
        "",
        f"- 🟢 **SAFE_TO_DELETE** ({len(categorized['SAFE'])}) — gần như chắc xoá được",
        f"- 🟡 **LIKELY_UNUSED** ({len(categorized['LIKELY'])}) — nên check qua",
        f"- 🟠 **REVIEW** ({len(categorized['REVIEW'])}) — cần xem kỹ",
        f"- 🔴 **KEEP** ({len(categorized['KEEP'])}) — giữ lại",
        "",
        "---",
        "",
    ]

    for tier_key, tier_label in [
        ("SAFE", "🟢 SAFE_TO_DELETE"),
        ("LIKELY", "🟡 LIKELY_UNUSED"),
        ("REVIEW", "🟠 REVIEW"),
        ("KEEP", "🔴 KEEP (giữ lại)"),
    ]:
        items = categorized[tier_key]
        md_lines += [f"## {tier_label} — {len(items)} cột", ""]
        if not items:
            md_lines += ["_(không có)_", ""]
            continue
        md_lines += [
            "| ✓ Xoá? | Field | Type | Fill% | # uniq | Lý do |",
            "|:---:|---|---|---:|---:|---|",
        ]
        for it in sorted(items, key=lambda x: x["fill_rate"]):
            check = "☐" if tier_key != "KEEP" else "🔒"
            md_lines.append(
                f"| {check} | **{it['field_name']}** | {it['type_name']} | "
                f"{it['fill_rate']:.1f}% | {it['unique_count']} | {it['reason']} |"
            )
        md_lines.append("")

    md_lines += [
        "---",
        "",
        "## ⚠️ Cách dùng báo cáo này",
        "",
        "1. Anh xem qua từng cột trong các tier 🟢🟡🟠",
        "2. Đánh dấu ✓ vào cột nào MUỐN XOÁ (vd: thay `☐` thành `✅`)",
        "3. Gửi file lại cho em, em sẽ:",
        "   - Backup bảng ra Excel trước",
        "   - Xoá đúng các cột anh đã ✅",
        "   - Báo cáo kết quả",
        "",
        "**Lưu ý an toàn:**",
        "- Cột 🟢 SAFE: gần như chắc chắn xoá được, nhưng vẫn nên check",
        "- Cột 🟡 LIKELY: có data nhưng ít — anh check kỹ giá trị mẫu",
        "- Cột 🟠 REVIEW: có nguy cơ ảnh hưởng nghiệp vụ, em không tự quyết",
        "- Cột 🔴 KEEP: em không cho xoá (đang được dùng)",
        "",
    ]

    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    console.print(f"[green]✅ Đã xuất:[/green] [cyan]{md_path}[/cyan]")
    console.print(f"   Mở: [cyan]open '{md_path}'[/cyan]\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
