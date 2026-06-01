"""
Báo cáo SALE — tổng hợp data theo tháng + xem hiệu suất nhân viên.

Chạy:
    LARK_BASE_APP_TOKEN=<token> python3 src/sales_report.py \\
        --table "DATA Khách hàng TT" \\
        --month 5 --year 2026 \\
        --week-end 2026-05-22
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.table import Table as RichTable

from lark_client import LarkClient

load_dotenv()
console = Console()


def parse_lark_date(v):
    """Chuyển field Date của Lark (timestamp ms) → datetime UTC+7."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v / 1000, tz=timezone.utc).astimezone(timezone(timedelta(hours=7)))
    return None


def extract_person_name(v):
    """Trích tên người từ Person field."""
    if v is None:
        return None
    if isinstance(v, list) and v:
        first = v[0]
        if isinstance(first, dict):
            return first.get("name") or first.get("en_name") or first.get("email")
    if isinstance(v, dict):
        return v.get("name") or v.get("en_name") or v.get("email")
    return str(v)


def extract_select(v):
    """Trích value từ Single/Multi-select."""
    if v is None:
        return None
    if isinstance(v, list):
        return ", ".join(x if isinstance(x, str) else x.get("name", str(x)) for x in v)
    if isinstance(v, dict):
        return v.get("name") or v.get("text") or v.get("value")
    return str(v)


def extract_text(v):
    if v is None:
        return ""
    if isinstance(v, list):
        return " | ".join(extract_text(x) for x in v)
    if isinstance(v, dict):
        return v.get("text") or v.get("value") or v.get("name") or ""
    return str(v)


def fmt_num(n):
    return f"{n:,}".replace(",", ".")  # định dạng VN: 1.234


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--table", default="DATA Khách hàng TT")
    parser.add_argument("--app-token", help="App token override")
    parser.add_argument("--month", type=int, required=True)
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--week-end", help="Ngày cuối tuần báo cáo (yyyy-mm-dd). Mặc định hôm nay")
    parser.add_argument("--output", default="reports")
    args = parser.parse_args()

    app_token = args.app_token or os.getenv("LARK_BASE_APP_TOKEN", "").split(",")[0].strip()
    if not app_token:
        console.print("[red]❌ Thiếu LARK_BASE_APP_TOKEN[/red]")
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

    # Setup period
    tz7 = timezone(timedelta(hours=7))
    month_start = datetime(args.year, args.month, 1, tzinfo=tz7)
    if args.month == 12:
        month_end = datetime(args.year + 1, 1, 1, tzinfo=tz7)
    else:
        month_end = datetime(args.year, args.month + 1, 1, tzinfo=tz7)

    if args.week_end:
        week_end = datetime.strptime(args.week_end, "%Y-%m-%d").replace(tzinfo=tz7)
    else:
        week_end = datetime.now(tz7)
    week_end_eod = week_end.replace(hour=23, minute=59, second=59)
    week_start = (week_end - timedelta(days=6)).replace(hour=0, minute=0, second=0)

    console.rule(f"[bold cyan]📊 BÁO CÁO SALE — Tháng {args.month}/{args.year}")
    console.print(f"   Khoảng tháng: [cyan]{month_start.strftime('%Y-%m-%d')}[/cyan] → "
                  f"[cyan]{(month_end - timedelta(seconds=1)).strftime('%Y-%m-%d')}[/cyan]")
    console.print(f"   Tuần báo cáo: [cyan]{week_start.strftime('%Y-%m-%d')}[/cyan] → "
                  f"[cyan]{week_end_eod.strftime('%Y-%m-%d')}[/cyan]\n")

    # Read all records
    console.print("Đang đọc tất cả records...")
    records = list(client.iter_records(app_token, table_id, page_size=500))
    console.print(f"[green]✅ {fmt_num(len(records))} records[/green]\n")

    # ────── Filter theo tháng ──────
    month_records = []
    week_records = []
    for r in records:
        f = r.get("fields") or {}
        # Dùng "Ngày tạo" (CreatedTime) làm mốc
        dt = parse_lark_date(f.get("Ngày tạo"))
        if dt is None:
            continue
        if month_start <= dt < month_end:
            month_records.append((r, dt))
            if week_start <= dt <= week_end_eod:
                week_records.append((r, dt))

    console.rule(f"[bold]📅 Tháng {args.month}/{args.year}")
    console.print(f"   Tổng lead trong tháng: [bold green]{fmt_num(len(month_records))}[/bold green]")
    console.print(f"   Trong đó tuần báo cáo: [bold yellow]{fmt_num(len(week_records))}[/bold yellow]\n")

    if not month_records:
        console.print("[yellow]Không có data trong tháng này[/yellow]")
        return 0

    # ────── Phân tích tháng ──────
    sales_counter = Counter()
    nguon_counter = Counter()
    trang_thai_counter = Counter()
    nganh_hang_counter = Counter()
    tinh_trang_counter = Counter()
    closed_count = 0
    by_day = defaultdict(int)

    for r, dt in month_records:
        f = r.get("fields") or {}
        # Ưu tiên: 1) Tài khoản Sales (Person), 2) Sales phụ trách (Select),
        # 3) NGƯỜI GỌI (ModifiedUser - thực tế ai đã chỉnh sửa cuối cùng),
        # 4) Người chỉnh sửa, 5) Created By
        sale = extract_person_name(f.get("Tài khoản Sales")) or \
               extract_select(f.get("Chọn Sales phụ trách-KO XOÁ")) or \
               extract_person_name(f.get("NGƯỜI GỌI")) or \
               extract_person_name(f.get("Người chỉnh sửa")) or \
               extract_person_name(f.get("Created By")) or \
               "(chưa gán)"
        sales_counter[sale] += 1

        nguon = extract_select(f.get("Nguồn Lead")) or "(unknown)"
        nguon_counter[nguon] += 1

        tt = extract_select(f.get("Trạng thái LEAD")) or "(chưa đặt)"
        trang_thai_counter[tt] += 1

        nganh = extract_select(f.get("Ngành Hàng")) or "(không rõ)"
        nganh_hang_counter[nganh] += 1

        tinh_trang = extract_select(f.get("Tình trạng")) or "(chưa đặt)"
        tinh_trang_counter[tinh_trang] += 1

        # Có hợp đồng?
        ngay_hd = f.get("Ngày tạo HĐ")
        if ngay_hd:
            closed_count += 1
        else:
            so_hd = extract_text(f.get("Số hợp đồng")).strip()
            if so_hd:
                closed_count += 1

        by_day[dt.strftime("%Y-%m-%d")] += 1

    # ────── In báo cáo tháng ──────
    console.print(f"[bold]📈 Tỷ lệ chốt HĐ:[/bold] "
                  f"{fmt_num(closed_count)} / {fmt_num(len(month_records))} = "
                  f"[bold green]{closed_count/len(month_records)*100:.1f}%[/bold green]\n")

    # Top sale
    console.print(f"[bold]👥 Hiệu suất Sales (theo số lead nhận trong tháng):[/bold]")
    t = RichTable(show_lines=False)
    t.add_column("#", style="dim", width=3)
    t.add_column("Sale", style="cyan")
    t.add_column("Số lead", justify="right", style="bold")
    t.add_column("%", justify="right")
    for i, (sale, cnt) in enumerate(sales_counter.most_common(), 1):
        t.add_row(str(i), sale, fmt_num(cnt), f"{cnt/len(month_records)*100:.1f}%")
    console.print(t)
    console.print()

    # Nguồn Lead
    console.print(f"[bold]🌐 Nguồn Lead:[/bold]")
    t = RichTable(show_lines=False)
    t.add_column("Nguồn", style="cyan")
    t.add_column("Số lead", justify="right")
    t.add_column("%", justify="right")
    for nguon, cnt in nguon_counter.most_common():
        t.add_row(nguon, fmt_num(cnt), f"{cnt/len(month_records)*100:.1f}%")
    console.print(t)
    console.print()

    # Trạng thái LEAD
    console.print(f"[bold]📋 Trạng thái LEAD:[/bold]")
    t = RichTable(show_lines=False)
    t.add_column("Trạng thái", style="cyan")
    t.add_column("Số lead", justify="right")
    t.add_column("%", justify="right")
    for tt, cnt in trang_thai_counter.most_common():
        t.add_row(tt, fmt_num(cnt), f"{cnt/len(month_records)*100:.1f}%")
    console.print(t)
    console.print()

    # Ngành hàng
    console.print(f"[bold]🏷️ Ngành hàng top:[/bold]")
    t = RichTable(show_lines=False)
    t.add_column("Ngành", style="cyan")
    t.add_column("Số lead", justify="right")
    for nganh, cnt in nganh_hang_counter.most_common(10):
        t.add_row(nganh, fmt_num(cnt))
    console.print(t)
    console.print()

    # ────── Phân tích tuần ──────
    console.rule(f"[bold yellow]📅 TUẦN VỪA RỒI ({week_start.strftime('%d/%m')} - {week_end.strftime('%d/%m')})")

    if not week_records:
        console.print("[yellow]Không có data trong tuần báo cáo[/yellow]")
    else:
        # Per-sale performance in week
        week_sale_stats = defaultdict(lambda: {
            "total": 0,
            "by_status": Counter(),
            "by_tinh_trang": Counter(),
            "closed": 0,
            "have_meeting": 0,
            "have_recap": 0,
        })

        for r, dt in week_records:
            f = r.get("fields") or {}
            sale = extract_person_name(f.get("Tài khoản Sales")) or \
                   extract_select(f.get("Chọn Sales phụ trách-KO XOÁ")) or \
                   extract_person_name(f.get("NGƯỜI GỌI")) or \
                   extract_person_name(f.get("Người chỉnh sửa")) or \
                   extract_person_name(f.get("Created By")) or \
                   "(chưa gán)"
            s = week_sale_stats[sale]
            s["total"] += 1
            s["by_status"][extract_select(f.get("Trạng thái LEAD")) or "(chưa đặt)"] += 1
            s["by_tinh_trang"][extract_select(f.get("Tình trạng")) or "(chưa đặt)"] += 1

            ngay_hd = f.get("Ngày tạo HĐ")
            so_hd = extract_text(f.get("Số hợp đồng")).strip()
            if ngay_hd or so_hd:
                s["closed"] += 1

            lich_hop = f.get("Lên lịch họp")
            if lich_hop:
                s["have_meeting"] += 1

            recap = extract_text(f.get("RECAP MEETING")).strip()
            if recap:
                s["have_recap"] += 1

        console.print(f"\n[bold]Tổng lead tuần: {fmt_num(len(week_records))}[/bold]\n")

        console.print(f"[bold]👥 Hiệu suất từng Sale trong tuần:[/bold]\n")
        t = RichTable(show_lines=True)
        t.add_column("Sale", style="cyan", overflow="fold", max_width=20)
        t.add_column("Lead", justify="right", style="bold")
        t.add_column("Có lịch họp", justify="right")
        t.add_column("Có recap", justify="right")
        t.add_column("Chốt HĐ", justify="right", style="green")
        t.add_column("Trạng thái LEAD top")

        for sale, stats in sorted(week_sale_stats.items(), key=lambda x: -x[1]["total"]):
            top_status = ", ".join(f"{k}: {v}" for k, v in stats["by_status"].most_common(3))
            t.add_row(
                sale,
                fmt_num(stats["total"]),
                fmt_num(stats["have_meeting"]),
                fmt_num(stats["have_recap"]),
                fmt_num(stats["closed"]),
                top_status,
            )
        console.print(t)
        console.print()

        # Phân bố theo ngày
        week_by_day = defaultdict(int)
        for r, dt in week_records:
            week_by_day[dt.strftime("%A %d/%m")] += 1
        console.print(f"[bold]📊 Phân bố theo ngày trong tuần:[/bold]")
        t = RichTable(show_lines=False)
        t.add_column("Ngày", style="cyan")
        t.add_column("Số lead", justify="right")
        # Sort theo thứ tự ngày
        for d in sorted(week_by_day.keys(), key=lambda x: datetime.strptime(x.split()[-1], "%d/%m")):
            t.add_row(d, fmt_num(week_by_day[d]))
        console.print(t)

    # ────── Save markdown report ──────
    out_dir = Path(args.output)
    out_dir.mkdir(exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M")
    md_path = out_dir / f"sales-report-{args.year}-{args.month:02d}-{ts}.md"

    md_lines = [
        f"# 📊 BÁO CÁO SALE — Tháng {args.month}/{args.year}",
        "",
        f"- Bảng: **DATA Khách hàng TT**",
        f"- Tổng records: **{fmt_num(len(records))}**",
        f"- Tổng lead trong tháng: **{fmt_num(len(month_records))}**",
        f"- Tổng lead tuần báo cáo: **{fmt_num(len(week_records))}** ({week_start.strftime('%d/%m')}-{week_end.strftime('%d/%m')})",
        f"- Sinh: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
        "---",
        "",
        "## 📈 Tỷ lệ chốt hợp đồng tháng",
        "",
        f"- Đã có HĐ: **{fmt_num(closed_count)}** / **{fmt_num(len(month_records))}**",
        f"- Tỷ lệ chốt: **{closed_count/len(month_records)*100:.1f}%**",
        "",
        "## 👥 Hiệu suất Sales theo tháng",
        "",
        "| # | Sale | Số lead | % |",
        "|---:|---|---:|---:|",
    ]
    for i, (sale, cnt) in enumerate(sales_counter.most_common(), 1):
        md_lines.append(f"| {i} | {sale} | {fmt_num(cnt)} | {cnt/len(month_records)*100:.1f}% |")

    md_lines += ["", "## 🌐 Nguồn Lead", "", "| Nguồn | Số lead | % |", "|---|---:|---:|"]
    for nguon, cnt in nguon_counter.most_common():
        md_lines.append(f"| {nguon} | {fmt_num(cnt)} | {cnt/len(month_records)*100:.1f}% |")

    md_lines += ["", "## 📋 Trạng thái LEAD tháng", "", "| Trạng thái | Số | % |", "|---|---:|---:|"]
    for tt, cnt in trang_thai_counter.most_common():
        md_lines.append(f"| {tt} | {fmt_num(cnt)} | {cnt/len(month_records)*100:.1f}% |")

    md_lines += ["", "## 🏷️ Top ngành hàng", "", "| Ngành | Số lead |", "|---|---:|"]
    for nganh, cnt in nganh_hang_counter.most_common(10):
        md_lines.append(f"| {nganh} | {fmt_num(cnt)} |")

    md_lines += [
        "",
        "---",
        "",
        f"## 📅 BÁO CÁO TUẦN {week_start.strftime('%d/%m')} - {week_end.strftime('%d/%m')}",
        "",
        f"- Tổng lead trong tuần: **{fmt_num(len(week_records))}**",
        "",
    ]
    if week_records:
        md_lines += [
            "### 👥 Hiệu suất từng Sale",
            "",
            "| Sale | Lead | Có lịch họp | Có recap | Chốt HĐ |",
            "|---|---:|---:|---:|---:|",
        ]
        for sale, stats in sorted(week_sale_stats.items(), key=lambda x: -x[1]["total"]):
            md_lines.append(
                f"| {sale} | {fmt_num(stats['total'])} | {fmt_num(stats['have_meeting'])} | "
                f"{fmt_num(stats['have_recap'])} | {fmt_num(stats['closed'])} |"
            )

        md_lines += ["", "### 📊 Phân bố theo ngày", "", "| Ngày | Số lead |", "|---|---:|"]
        for d in sorted(week_by_day.keys(), key=lambda x: datetime.strptime(x.split()[-1], "%d/%m")):
            md_lines.append(f"| {d} | {fmt_num(week_by_day[d])} |")

    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    console.print(f"\n[green]✅ Báo cáo đã lưu: [cyan]{md_path}[/cyan]\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
