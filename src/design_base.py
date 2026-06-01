"""
Script TẠO BASE MỚI tự động — KOC Booking Management.

Tạo:
- 1 Base mới: "KOC Booking Management"
- 7 bảng: KOC, Chiến dịch, Booking, Thanh toán, Brand, Nội dung, Nhân sự
- Các field với đúng type (text, number, select, date, link, currency, ...)

Chạy:
    python3 src/design_base.py                    # Dry-run: in schema, không tạo
    python3 src/design_base.py --create           # Thật sự tạo Base
    python3 src/design_base.py --create --folder <folder_token>
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table as RichTable

from lark_client import FieldType as FT
from lark_client import LarkClient, LarkError

load_dotenv()
console = Console()


# ═══════════════════════════════════════════════════════════════════
# SCHEMA: 7 bảng KOC Booking
# ═══════════════════════════════════════════════════════════════════
# Lưu ý:
# - Field "Link to record" (type 18) cần biết table_id của bảng đích,
#   nên ta phải tạo theo thứ tự: bảng độc lập trước, junction sau.
# - Lookup/Rollup tạo sau khi đã có Link field.

SCHEMA = {
    # ───────────────────────────────────────
    # 1. BẢNG NHÂN SỰ (Account Manager)
    # ───────────────────────────────────────
    "Nhân sự": {
        "description": "Danh sách Account Manager phụ trách KOC",
        "fields": [
            # Primary text field MUST be first
            {"field_name": "Tên nhân viên", "type": FT.TEXT},
            {"field_name": "Email", "type": FT.EMAIL},
            {"field_name": "SĐT", "type": FT.PHONE},
            {
                "field_name": "Phòng ban",
                "type": FT.SINGLE_SELECT,
                "property": {
                    "options": [
                        {"name": "Marketing", "color": 0},
                        {"name": "Sales", "color": 1},
                        {"name": "Operations", "color": 2},
                        {"name": "Kế toán", "color": 3},
                    ]
                },
            },
            {
                "field_name": "Trạng thái",
                "type": FT.SINGLE_SELECT,
                "property": {
                    "options": [
                        {"name": "Đang làm", "color": 0},
                        {"name": "Nghỉ phép", "color": 4},
                        {"name": "Đã nghỉ", "color": 7},
                    ]
                },
            },
            {"field_name": "Ngày vào", "type": FT.DATETIME, "property": {"date_formatter": "yyyy/MM/dd"}},
        ],
    },
    # ───────────────────────────────────────
    # 2. BẢNG BRAND
    # ───────────────────────────────────────
    "Brand": {
        "description": "Khách hàng / Nhãn hàng đặt chiến dịch",
        "fields": [
            {"field_name": "Tên Brand", "type": FT.TEXT},
            {
                "field_name": "Ngành hàng",
                "type": FT.MULTI_SELECT,
                "property": {
                    "options": [
                        {"name": "Beauty", "color": 0},
                        {"name": "Fashion", "color": 1},
                        {"name": "Food & Beverage", "color": 2},
                        {"name": "Mẹ & Bé", "color": 3},
                        {"name": "Tech", "color": 4},
                        {"name": "Lifestyle", "color": 5},
                        {"name": "Khác", "color": 7},
                    ]
                },
            },
            {"field_name": "Người liên hệ", "type": FT.TEXT},
            {"field_name": "SĐT liên hệ", "type": FT.PHONE},
            {"field_name": "Email", "type": FT.EMAIL},
            {"field_name": "Website", "type": FT.URL},
            {"field_name": "Note", "type": FT.TEXT},
        ],
    },
    # ───────────────────────────────────────
    # 3. BẢNG KOC (master)
    # ───────────────────────────────────────
    "KOC": {
        "description": "Master database 20.000+ KOC TikTok",
        "fields": [
            {"field_name": "Tên KOC", "type": FT.TEXT},
            {"field_name": "Nickname TikTok", "type": FT.TEXT},
            {"field_name": "Link TikTok", "type": FT.URL},
            {"field_name": "Follower", "type": FT.NUMBER, "property": {"formatter": "0"}},
            {"field_name": "Avg Views", "type": FT.NUMBER, "property": {"formatter": "0"}},
            {
                "field_name": "Ngành hàng",
                "type": FT.MULTI_SELECT,
                "property": {
                    "options": [
                        {"name": "Beauty", "color": 0},
                        {"name": "Fashion", "color": 1},
                        {"name": "Food", "color": 2},
                        {"name": "Mẹ & Bé", "color": 3},
                        {"name": "Tech", "color": 4},
                        {"name": "Lifestyle", "color": 5},
                        {"name": "Gaming", "color": 6},
                        {"name": "Comedy", "color": 7},
                    ]
                },
            },
            {
                "field_name": "Giới tính",
                "type": FT.SINGLE_SELECT,
                "property": {
                    "options": [
                        {"name": "Nam", "color": 0},
                        {"name": "Nữ", "color": 1},
                        {"name": "Khác", "color": 7},
                    ]
                },
            },
            {
                "field_name": "Độ tuổi",
                "type": FT.SINGLE_SELECT,
                "property": {
                    "options": [
                        {"name": "<18", "color": 0},
                        {"name": "18-24", "color": 1},
                        {"name": "25-34", "color": 2},
                        {"name": "35+", "color": 3},
                    ]
                },
            },
            {
                "field_name": "Khu vực",
                "type": FT.SINGLE_SELECT,
                "property": {
                    "options": [
                        {"name": "Miền Bắc", "color": 0},
                        {"name": "Miền Trung", "color": 1},
                        {"name": "Miền Nam", "color": 2},
                    ]
                },
            },
            {"field_name": "SĐT", "type": FT.PHONE},
            {"field_name": "Email", "type": FT.EMAIL},
            {"field_name": "MCN/Agency", "type": FT.TEXT},
            {
                "field_name": "Giá tham khảo",
                "type": FT.CURRENCY,
                "property": {"formatter": "0", "currency_code": "VND"},
            },
            {
                "field_name": "Hình thức nhận",
                "type": FT.MULTI_SELECT,
                "property": {
                    "options": [
                        {"name": "Free Cast", "color": 0},
                        {"name": "PR Sample", "color": 1},
                        {"name": "Affiliate", "color": 2},
                        {"name": "Paid", "color": 3},
                    ]
                },
            },
            {
                "field_name": "Trạng thái",
                "type": FT.SINGLE_SELECT,
                "property": {
                    "options": [
                        {"name": "Active", "color": 0},
                        {"name": "Inactive", "color": 4},
                        {"name": "Blacklist", "color": 7},
                    ]
                },
            },
            {"field_name": "Rating", "type": FT.RATING, "property": {"rating": {"symbol": "star"}, "min": 0, "max": 5}},
            {"field_name": "Avatar", "type": FT.ATTACHMENT},
            {"field_name": "Note", "type": FT.TEXT},
        ],
    },
    # ───────────────────────────────────────
    # 4. BẢNG CHIẾN DỊCH
    # ───────────────────────────────────────
    "Chiến dịch": {
        "description": "Các chiến dịch marketing booking KOC",
        "fields": [
            {"field_name": "Tên chiến dịch", "type": FT.TEXT},
            # Link to Brand (sẽ resolve sau)
            {"field_name": "Brand", "_link_to": "Brand", "type": FT.LINK},
            {"field_name": "Account Manager", "_link_to": "Nhân sự", "type": FT.LINK},
            {
                "field_name": "Loại CD",
                "type": FT.SINGLE_SELECT,
                "property": {
                    "options": [
                        {"name": "Free Cast", "color": 0},
                        {"name": "Paid", "color": 1},
                        {"name": "Affiliate", "color": 2},
                        {"name": "Mix", "color": 3},
                    ]
                },
            },
            {"field_name": "Brief", "type": FT.ATTACHMENT},
            {
                "field_name": "Ngân sách",
                "type": FT.CURRENCY,
                "property": {"formatter": "0", "currency_code": "VND"},
            },
            {"field_name": "Mục tiêu số KOC", "type": FT.NUMBER, "property": {"formatter": "0"}},
            {"field_name": "KPI views", "type": FT.NUMBER, "property": {"formatter": "0"}},
            {"field_name": "Ngày bắt đầu", "type": FT.DATETIME, "property": {"date_formatter": "yyyy/MM/dd"}},
            {"field_name": "Ngày kết thúc", "type": FT.DATETIME, "property": {"date_formatter": "yyyy/MM/dd"}},
            {"field_name": "Deadline đăng", "type": FT.DATETIME, "property": {"date_formatter": "yyyy/MM/dd"}},
            {
                "field_name": "Trạng thái",
                "type": FT.SINGLE_SELECT,
                "property": {
                    "options": [
                        {"name": "Draft", "color": 7},
                        {"name": "Đang chạy", "color": 0},
                        {"name": "Tạm dừng", "color": 4},
                        {"name": "Hoàn thành", "color": 2},
                        {"name": "Huỷ", "color": 6},
                    ]
                },
            },
            {"field_name": "Hashtag bắt buộc", "type": FT.TEXT},
            {"field_name": "Yêu cầu nội dung", "type": FT.TEXT},
        ],
    },
    # ───────────────────────────────────────
    # 5. BẢNG BOOKING (junction table — trung tâm)
    # ───────────────────────────────────────
    "Booking": {
        "description": "Mỗi dòng = 1 KOC × 1 chiến dịch — bảng làm việc chính",
        "fields": [
            {"field_name": "Mã Booking", "type": FT.TEXT},  # Primary
            {"field_name": "Chiến dịch", "_link_to": "Chiến dịch", "type": FT.LINK},
            {"field_name": "KOC", "_link_to": "KOC", "type": FT.LINK},
            {"field_name": "AM phụ trách", "_link_to": "Nhân sự", "type": FT.LINK},
            {
                "field_name": "Trạng thái booking",
                "type": FT.SINGLE_SELECT,
                "property": {
                    "options": [
                        {"name": "Đang liên hệ", "color": 7},
                        {"name": "Chờ phản hồi", "color": 4},
                        {"name": "Đồng ý", "color": 0},
                        {"name": "Từ chối", "color": 6},
                        {"name": "Đã ký HĐ", "color": 1},
                        {"name": "Đã gửi sample", "color": 2},
                        {"name": "Đang sản xuất", "color": 3},
                        {"name": "Đã đăng", "color": 5},
                        {"name": "Hoàn thành", "color": 8},
                        {"name": "Huỷ", "color": 9},
                    ]
                },
            },
            {
                "field_name": "Hình thức",
                "type": FT.SINGLE_SELECT,
                "property": {
                    "options": [
                        {"name": "Free Cast", "color": 0},
                        {"name": "Paid", "color": 1},
                        {"name": "Affiliate", "color": 2},
                    ]
                },
            },
            {
                "field_name": "Giá thoả thuận",
                "type": FT.CURRENCY,
                "property": {"formatter": "0", "currency_code": "VND"},
            },
            {"field_name": "Ngày liên hệ", "type": FT.DATETIME, "property": {"date_formatter": "yyyy/MM/dd"}},
            {"field_name": "Ngày đồng ý", "type": FT.DATETIME, "property": {"date_formatter": "yyyy/MM/dd"}},
            {"field_name": "Deadline đăng", "type": FT.DATETIME, "property": {"date_formatter": "yyyy/MM/dd"}},
            {"field_name": "Ngày đăng thực", "type": FT.DATETIME, "property": {"date_formatter": "yyyy/MM/dd"}},
            {"field_name": "Link video", "type": FT.URL},
            {"field_name": "Views", "type": FT.NUMBER, "property": {"formatter": "0"}},
            {"field_name": "Likes", "type": FT.NUMBER, "property": {"formatter": "0"}},
            {"field_name": "Comments", "type": FT.NUMBER, "property": {"formatter": "0"}},
            {"field_name": "Shares", "type": FT.NUMBER, "property": {"formatter": "0"}},
            {"field_name": "GMV", "type": FT.CURRENCY, "property": {"formatter": "0", "currency_code": "VND"}},
            {"field_name": "Số đơn", "type": FT.NUMBER, "property": {"formatter": "0"}},
            {"field_name": "Rating nội dung", "type": FT.RATING, "property": {"rating": {"symbol": "star"}, "min": 0, "max": 5}},
            {"field_name": "File HĐ", "type": FT.ATTACHMENT},
            {"field_name": "Ảnh chụp màn hình", "type": FT.ATTACHMENT},
            {"field_name": "Note", "type": FT.TEXT},
        ],
    },
    # ───────────────────────────────────────
    # 6. BẢNG THANH TOÁN
    # ───────────────────────────────────────
    "Thanh toán": {
        "description": "Lịch sử thanh toán cho từng booking",
        "fields": [
            {"field_name": "Mã TT", "type": FT.TEXT},
            {"field_name": "Booking", "_link_to": "Booking", "type": FT.LINK},
            {
                "field_name": "Loại",
                "type": FT.SINGLE_SELECT,
                "property": {
                    "options": [
                        {"name": "Ứng trước", "color": 0},
                        {"name": "Tất toán", "color": 1},
                        {"name": "Bonus", "color": 2},
                        {"name": "Hoàn", "color": 6},
                    ]
                },
            },
            {
                "field_name": "Số tiền",
                "type": FT.CURRENCY,
                "property": {"formatter": "0", "currency_code": "VND"},
            },
            {
                "field_name": "Phương thức",
                "type": FT.SINGLE_SELECT,
                "property": {
                    "options": [
                        {"name": "Chuyển khoản", "color": 0},
                        {"name": "Tiền mặt", "color": 1},
                        {"name": "Ví điện tử", "color": 2},
                    ]
                },
            },
            {"field_name": "Số tài khoản", "type": FT.TEXT},
            {"field_name": "Ngân hàng", "type": FT.TEXT},
            {"field_name": "Tên TK", "type": FT.TEXT},
            {
                "field_name": "Trạng thái",
                "type": FT.SINGLE_SELECT,
                "property": {
                    "options": [
                        {"name": "Chờ duyệt", "color": 4},
                        {"name": "Đã duyệt", "color": 0},
                        {"name": "Đã chuyển", "color": 2},
                        {"name": "Lỗi", "color": 7},
                    ]
                },
            },
            {"field_name": "Ngày tạo", "type": FT.DATETIME, "property": {"date_formatter": "yyyy/MM/dd"}},
            {"field_name": "Ngày chuyển", "type": FT.DATETIME, "property": {"date_formatter": "yyyy/MM/dd"}},
            {"field_name": "Bill/Chứng từ", "type": FT.ATTACHMENT},
            {"field_name": "Note", "type": FT.TEXT},
        ],
    },
    # ───────────────────────────────────────
    # 7. BẢNG NỘI DUNG / Content draft
    # ───────────────────────────────────────
    "Nội dung": {
        "description": "Theo dõi content draft của KOC trước khi đăng",
        "fields": [
            {"field_name": "Mã Content", "type": FT.TEXT},
            {"field_name": "Booking", "_link_to": "Booking", "type": FT.LINK},
            {"field_name": "Version", "type": FT.NUMBER, "property": {"formatter": "0"}},
            {"field_name": "Link draft", "type": FT.URL},
            {
                "field_name": "Trạng thái duyệt",
                "type": FT.SINGLE_SELECT,
                "property": {
                    "options": [
                        {"name": "Chờ duyệt", "color": 4},
                        {"name": "Cần sửa", "color": 6},
                        {"name": "Đã duyệt", "color": 0},
                    ]
                },
            },
            {"field_name": "Feedback", "type": FT.TEXT},
            {"field_name": "Ngày submit", "type": FT.DATETIME, "property": {"date_formatter": "yyyy/MM/dd"}},
            {"field_name": "Ngày duyệt", "type": FT.DATETIME, "property": {"date_formatter": "yyyy/MM/dd"}},
        ],
    },
}

# Thứ tự tạo: bảng không phụ thuộc trước, junction sau
CREATE_ORDER = [
    "Nhân sự",
    "Brand",
    "KOC",
    "Chiến dịch",  # link to Brand, Nhân sự
    "Booking",  # link to Chiến dịch, KOC, Nhân sự
    "Thanh toán",  # link to Booking
    "Nội dung",  # link to Booking
]


def print_schema():
    """In schema ra terminal (dry-run)."""
    console.rule("[bold cyan]📐 SCHEMA: KOC Booking Management")
    for tname in CREATE_ORDER:
        spec = SCHEMA[tname]
        console.print(f"\n[bold cyan]📋 Bảng: {tname}[/bold cyan]")
        console.print(f"   [dim]{spec['description']}[/dim]")
        ft = RichTable(show_lines=False)
        ft.add_column("Field", style="cyan")
        ft.add_column("Type", style="yellow")
        ft.add_column("Link", style="magenta")
        for f in spec["fields"]:
            link = f.get("_link_to", "")
            ft.add_row(f["field_name"], str(f["type"]), link)
        console.print(ft)


def create_base(folder_token: str = "") -> int:
    client = LarkClient()

    # 1. Tạo Base
    console.print("[bold]Đang tạo Base...[/bold]")
    try:
        result = client.create_base(name="KOC Booking Management", folder_token=folder_token)
    except LarkError as e:
        console.print(f"[red]❌ {e}[/red]")
        return 1
    app_token = result.get("app", {}).get("app_token")
    base_url = result.get("app", {}).get("url")
    console.print(f"[green]✅ Đã tạo Base[/green]")
    console.print(f"   App Token: [cyan]{app_token}[/cyan]")
    console.print(f"   URL:       [cyan]{base_url}[/cyan]\n")

    # 2. Tạo các bảng theo thứ tự
    table_ids: dict[str, str] = {}
    pending_links: list[tuple[str, dict]] = []  # (table_name, field_spec) cần tạo sau

    for tname in CREATE_ORDER:
        spec = SCHEMA[tname]
        console.print(f"[bold]→ Tạo bảng: {tname}[/bold]")

        # Tách fields: cái không có link tạo ngay, link tạo sau
        immediate_fields = []
        deferred_fields = []
        for f in spec["fields"]:
            if "_link_to" in f:
                deferred_fields.append(f)
            else:
                immediate_fields.append({k: v for k, v in f.items() if not k.startswith("_")})

        try:
            tbl_result = client.create_table(app_token, tname, immediate_fields)
        except LarkError as e:
            console.print(f"   [red]❌ {e}[/red]")
            return 1
        table_id = tbl_result.get("table_id")
        table_ids[tname] = table_id
        console.print(f"   [green]✅ Tạo bảng OK[/green] — {table_id}")
        console.print(f"      Đã tạo {len(immediate_fields)} fields")

        # Lưu lại link fields để tạo sau
        for f in deferred_fields:
            pending_links.append((tname, f))

    # 3. Tạo các Link field (sau khi tất cả bảng đã tồn tại)
    console.print(f"\n[bold]Tạo {len(pending_links)} Link fields...[/bold]")
    for tname, field_spec in pending_links:
        link_to = field_spec["_link_to"]
        if link_to not in table_ids:
            console.print(f"   [yellow]⚠ Bỏ qua {tname}.{field_spec['field_name']} — không tìm thấy bảng đích {link_to}[/yellow]")
            continue
        field_payload = {
            "field_name": field_spec["field_name"],
            "type": FT.LINK,
            "property": {"table_id": table_ids[link_to]},
        }
        try:
            client.create_field(app_token, table_ids[tname], field_payload)
            console.print(
                f"   [green]✅[/green] {tname}.{field_spec['field_name']} → {link_to}"
            )
        except LarkError as e:
            console.print(
                f"   [red]❌[/red] {tname}.{field_spec['field_name']}: {e}"
            )

    console.rule("[bold green]🎉 TẠO BASE HOÀN TẤT")
    console.print(f"\nMở Base: [cyan]{base_url}[/cyan]\n")
    console.print("[bold]Bước tiếp:[/bold]")
    console.print(f"  • Update .env với app_token mới: LARK_BASE_APP_TOKEN={app_token}")
    console.print("  • Chạy: [cyan]python3 src/read_base.py[/cyan] để verify\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--create", action="store_true", help="Thật sự tạo Base (mặc định: dry-run)")
    parser.add_argument("--folder", default="", help="Folder token để chứa Base (mặc định: root drive)")
    args = parser.parse_args()

    if not args.create:
        print_schema()
        console.print("\n[yellow]ℹ Đây là dry-run — chưa tạo Base.[/yellow]")
        console.print("[yellow]  Chạy với cờ --create để thật sự tạo:[/yellow]")
        console.print("[yellow]  python3 src/design_base.py --create[/yellow]\n")
        return 0

    return create_base(folder_token=args.folder)


if __name__ == "__main__":
    sys.exit(main())
