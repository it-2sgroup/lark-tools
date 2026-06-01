"""
Script AUDIT toàn diện 1 Base Lark.

Quét:
- Cấu trúc tất cả bảng (fields + types)
- Số lượng record mỗi bảng
- Quan hệ Link giữa các bảng
- Field duplicate / nghi ngờ thừa
- Bảng trống / có vẻ test
- Field nâng cao: Formula, Lookup, Rollup

Output: Báo cáo Markdown trong folder ./reports/

Chạy:
    LARK_BASE_APP_TOKEN=<token> python3 src/audit_base.py
    # hoặc đặt sẵn trong .env

    python3 src/audit_base.py --sample 0   # chỉ đọc cấu trúc, không đếm record (nhanh)
    python3 src/audit_base.py --sample 100 # đọc 100 record mỗi bảng (lấy stats)
"""

from __future__ import annotations

import argparse
import os
import sys
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from dotenv import load_dotenv
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn

from lark_client import LarkClient, LarkError

load_dotenv()
console = Console()


# Map type code → tên dễ đọc
TYPE_NAMES = {
    1: "Text",
    2: "Number",
    3: "Single-select",
    4: "Multi-select",
    5: "Date/DateTime",
    7: "Checkbox",
    11: "Person",
    13: "Phone",
    15: "URL",
    17: "Attachment",
    18: "Link to record",
    19: "Lookup",
    20: "Formula",
    21: "Two-way link",
    22: "Location",
    23: "Group chat",
    1001: "Created Time",
    1002: "Modified Time",
    1003: "Created User",
    1004: "Modified User",
    1005: "Auto Number",
    1100: "Progress",
    1101: "Currency",
    1102: "Rating",
    1103: "Email",
    99: "Barcode",
}


def safe_str(s: str) -> str:
    """Escape pipes và newlines cho markdown table."""
    return str(s).replace("|", "\\|").replace("\n", " ")


def slugify(s: str) -> str:
    s = re.sub(r"[^\w\s-]", "", s, flags=re.UNICODE)
    s = re.sub(r"[\s_-]+", "-", s).strip("-").lower()
    return s or "unnamed"


def count_records(client: LarkClient, app_token: str, table_id: str, sample_limit: int) -> int:
    """Đếm record bằng cách iter. Nếu sample_limit > 0 thì dừng ở đó (ước lượng)."""
    if sample_limit == 0:
        return -1  # skip
    count = 0
    try:
        for _ in client.iter_records(app_token, table_id, page_size=500):
            count += 1
            if sample_limit > 0 and count >= sample_limit:
                # vẫn iter để đếm thật, nhưng break sớm
                return count
    except LarkError:
        return -2  # error
    return count


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--app-token", help="App token override (mặc định lấy từ .env)")
    parser.add_argument(
        "--sample",
        type=int,
        default=-1,
        help="Limit đếm record/bảng. 0 = bỏ qua đếm, -1 = đếm hết, N = stop khi >= N",
    )
    parser.add_argument("--output", default="reports", help="Folder lưu report")
    args = parser.parse_args()

    app_token = args.app_token or os.getenv("LARK_BASE_APP_TOKEN", "").split(",")[0].strip()
    if not app_token:
        console.print("[red]❌ Thiếu LARK_BASE_APP_TOKEN[/red]")
        return 1

    client = LarkClient()
    console.rule(f"[bold cyan]🔍 AUDIT BASE: {app_token}")

    # ────── Base info ──────
    try:
        base = client.get_base(app_token)
        base_name = base.get("app", {}).get("name", "N/A")
        base_url = base.get("app", {}).get("url", "")
    except LarkError as e:
        console.print(f"[red]❌ {e}[/red]")
        return 1

    console.print(f"   Tên Base: [cyan]{base_name}[/cyan]")
    console.print(f"   URL:      {base_url}\n")

    # ────── List tables ──────
    tables = client.list_tables(app_token)
    console.print(f"📋 Tổng số bảng: [bold]{len(tables)}[/bold]\n")

    # ────── Audit từng bảng ──────
    table_data: list[dict] = []  # list các info bảng
    table_id_to_name: dict[str, str] = {t["table_id"]: t["name"] for t in tables}

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        for tbl in tables:
            tname = tbl["name"]
            tid = tbl["table_id"]
            task = progress.add_task(f"  → Đang audit: {tname}", total=None)

            try:
                fields = client.list_fields(app_token, tid)
            except LarkError as e:
                console.print(f"   [red]Lỗi đọc fields {tname}: {e}[/red]")
                fields = []

            # Đếm record
            rec_count = count_records(client, app_token, tid, args.sample)

            # Phân loại field
            type_counter = Counter()
            link_fields = []  # (field_name, target_table_id, target_table_name)
            lookup_fields = []
            formula_fields = []
            duplicate_suspects = []

            field_names_seen = []
            for f in fields:
                ftype = f.get("type")
                fname = f.get("field_name", "?")
                type_counter[ftype] += 1
                field_names_seen.append(fname.lower().strip())

                prop = f.get("property") or {}
                if ftype == 18:  # Link to record
                    target_tid = prop.get("table_id", "")
                    link_fields.append({
                        "field_name": fname,
                        "target_table_id": target_tid,
                        "target_table_name": table_id_to_name.get(target_tid, "(bảng ngoài/unknown)"),
                    })
                elif ftype == 19:  # Lookup
                    lookup_fields.append(fname)
                elif ftype == 20:  # Formula
                    formula_fields.append(fname)

                # Phát hiện duplicate-looking
                if fname.lower().startswith("bản sao") or fname.lower().startswith("copy of"):
                    duplicate_suspects.append(fname)

            # Tìm field tên gần giống nhau
            name_groups = defaultdict(list)
            for n in field_names_seen:
                # bỏ qua các từ phổ biến để gom lại
                key = re.sub(r"\s+\d+$", "", n)  # bỏ số cuối: "abc 2" → "abc"
                key = re.sub(r"^bản sao\s*", "", key)
                key = re.sub(r"^copy of\s*", "", key)
                name_groups[key.strip()].append(n)
            similar_groups = [v for v in name_groups.values() if len(v) > 1]

            table_data.append({
                "name": tname,
                "table_id": tid,
                "field_count": len(fields),
                "record_count": rec_count,
                "type_counter": type_counter,
                "link_fields": link_fields,
                "lookup_fields": lookup_fields,
                "formula_fields": formula_fields,
                "duplicate_suspects": duplicate_suspects,
                "similar_field_groups": similar_groups,
                "fields": fields,
            })
            progress.remove_task(task)

    # ────── Vẽ overview ──────
    console.print("\n[bold]📊 Tổng hợp:[/bold]\n")
    overview_rows = []
    for td in table_data:
        rec_str = "?" if td["record_count"] == -1 else (
            "skip" if td["record_count"] == -2 else str(td["record_count"])
        )
        if args.sample == 0:
            rec_str = "-"
        flags = []
        if td["record_count"] == 0:
            flags.append("EMPTY")
        if td["duplicate_suspects"]:
            flags.append(f"DUP({len(td['duplicate_suspects'])})")
        if td["similar_field_groups"]:
            flags.append(f"SIMILAR({len(td['similar_field_groups'])})")
        if td["name"].lower() in ("bảng", "table", "bảng 2", "bảng 3", "untitled"):
            flags.append("TEST?")
        overview_rows.append({
            "name": td["name"],
            "fields": td["field_count"],
            "records": rec_str,
            "flags": ", ".join(flags) if flags else "OK",
        })

    from rich.table import Table as RichTable
    rt = RichTable(show_lines=False)
    rt.add_column("Bảng", style="cyan")
    rt.add_column("# fields", justify="right")
    rt.add_column("# records", justify="right")
    rt.add_column("Flags", style="yellow")
    for r in overview_rows:
        rt.add_row(r["name"], str(r["fields"]), r["records"], r["flags"])
    console.print(rt)

    # ────── Vẽ quan hệ Link ──────
    console.print("\n[bold]🔗 Quan hệ Link giữa các bảng:[/bold]\n")
    link_graph = defaultdict(list)  # source_table → [target_table]
    for td in table_data:
        for lf in td["link_fields"]:
            link_graph[td["name"]].append(
                (lf["field_name"], lf["target_table_name"])
            )
    if link_graph:
        for src, links in link_graph.items():
            console.print(f"  [cyan]{src}[/cyan]")
            for fname, target in links:
                console.print(f"    └─ {fname}  →  [magenta]{target}[/magenta]")
    else:
        console.print("  [dim](Không có link nào)[/dim]")

    # ────── Xuất Markdown report ──────
    out_dir = Path(args.output)
    out_dir.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M")
    md_path = out_dir / f"audit-{slugify(base_name)}-{timestamp}.md"

    md_lines = [
        f"# 📊 Báo cáo Audit Base: **{base_name}**",
        "",
        f"- **App Token:** `{app_token}`",
        f"- **URL Base:** {base_url}",
        f"- **Tổng số bảng:** {len(tables)}",
        f"- **Thời gian audit:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
        "---",
        "",
        "## 📋 Tổng quan các bảng",
        "",
        "| # | Tên bảng | # Fields | # Records | Cờ cảnh báo |",
        "|---|---|---:|---:|---|",
    ]
    for i, td in enumerate(table_data, 1):
        flags_text = []
        if td["record_count"] == 0:
            flags_text.append("⚠️ EMPTY")
        if td["duplicate_suspects"]:
            flags_text.append(f"⚠️ DUP({len(td['duplicate_suspects'])})")
        if td["similar_field_groups"]:
            flags_text.append(f"⚠️ SIMILAR({len(td['similar_field_groups'])})")
        if td["name"].lower() in ("bảng", "table", "bảng 2", "bảng 3"):
            flags_text.append("🗑 TEST?")
        rec_display = (
            "n/a"
            if args.sample == 0
            else "?" if td["record_count"] < 0 else str(td["record_count"])
        )
        md_lines.append(
            f"| {i} | **{safe_str(td['name'])}** | {td['field_count']} | {rec_display} | {', '.join(flags_text) or '✅'} |"
        )

    # Link graph
    md_lines += ["", "---", "", "## 🔗 Sơ đồ quan hệ giữa các bảng (Link to record)", ""]
    if link_graph:
        md_lines.append("```")
        for src, links in link_graph.items():
            md_lines.append(f"{src}")
            for fname, target in links:
                md_lines.append(f"  └─ [{fname}]  →  {target}")
        md_lines.append("```")
    else:
        md_lines.append("_(Không phát hiện link nào giữa các bảng)_")

    # Chi tiết từng bảng
    md_lines += ["", "---", "", "## 📂 Chi tiết từng bảng", ""]
    for i, td in enumerate(table_data, 1):
        md_lines += [
            f"### {i}. **{safe_str(td['name'])}**",
            "",
            f"- Table ID: `{td['table_id']}`",
            f"- Số field: **{td['field_count']}**",
        ]
        if args.sample != 0:
            rec_display = "?" if td["record_count"] < 0 else str(td["record_count"])
            md_lines.append(f"- Số record: **{rec_display}**")

        # Type breakdown
        type_summary = ", ".join(
            f"{TYPE_NAMES.get(t, f'type{t}')}: {n}"
            for t, n in sorted(td["type_counter"].items(), key=lambda x: -x[1])
        )
        md_lines += [
            f"- Phân bố loại field: {type_summary}",
            "",
        ]

        # Field details
        md_lines += [
            "| Field | Type | Ghi chú |",
            "|---|---|---|",
        ]
        for f in td["fields"]:
            ftype = f.get("type")
            ftype_name = TYPE_NAMES.get(ftype, f"type{ftype}")
            prop = f.get("property") or {}
            note = ""
            if ftype == 18:  # Link
                target = table_id_to_name.get(prop.get("table_id", ""), "?")
                note = f"→ {target}"
            elif ftype == 3 or ftype == 4:  # select
                opts = prop.get("options") or []
                if opts:
                    note = f"{len(opts)} options: " + ", ".join(o.get("name", "?") for o in opts[:5])
                    if len(opts) > 5:
                        note += "..."
            elif ftype == 1101:  # currency
                note = prop.get("currency_code", "")
            md_lines.append(
                f"| {safe_str(f.get('field_name', '?'))} | {ftype_name} | {safe_str(note)} |"
            )

        # Cảnh báo
        warnings = []
        if td["duplicate_suspects"]:
            warnings.append(
                "**Field có vẻ là bản sao:** "
                + ", ".join(f"`{x}`" for x in td["duplicate_suspects"])
            )
        if td["similar_field_groups"]:
            for grp in td["similar_field_groups"]:
                warnings.append(
                    "**Field tên gần giống:** " + ", ".join(f"`{x}`" for x in grp)
                )
        if td["record_count"] == 0:
            warnings.append("**Bảng trống** — có thể là bảng test/chưa dùng")

        if warnings:
            md_lines += ["", "**⚠️ Cảnh báo:**", ""]
            for w in warnings:
                md_lines.append(f"- {w}")

        md_lines.append("")

    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    console.print(f"\n[green]✅ Đã xuất báo cáo:[/green] [cyan]{md_path}[/cyan]")
    console.print(f"   Mở bằng: [cyan]open {md_path}[/cyan]\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
