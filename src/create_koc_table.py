"""
Tạo BẢNG DANH BẠ KOC MỚI (sạch) — chỉ giữ các trường dùng nhiều & quan trọng.
Tạo cấu trúc TRỐNG (không migrate data).

Base đích: đặt trong biến môi trường LARK_BASE_APP_TOKEN (xem .env.example)

Chạy:
    python3 src/create_koc_table.py            # dry-run: in schema
    python3 src/create_koc_table.py --create   # tạo thật
"""
from __future__ import annotations

import argparse
import os
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from rich.console import Console

from lark_client import FieldType as FT
from lark_client import LarkClient, LarkError

console = Console()

APP_TOKEN = os.environ["LARK_BASE_APP_TOKEN"]
TABLE_NAME = "BK · Danh bạ KOC"

DATE = {"date_formatter": "yyyy/MM/dd"}
INT = {"formatter": "0"}


def sel(*names):
    return {"options": [{"name": n, "color": i % 10} for i, n in enumerate(names)]}


# ── Select options (đã clean trùng/rác từ bảng cũ) ──
NGANH_HANG = [
    "Mẹ và bé", "Gia dụng", "Chăm sóc sắc đẹp", "Đồ ăn đồ uống",
    "Điện thoại và điện tử", "Hỗn hợp", "Thời trang", "Sức khỏe",
    "Chăm sóc nhà cửa", "Đồ dùng bếp", "Phối đồ", "Phụ kiện",
    "Sửa chữa nhà cửa", "Thể thao", "Nấu ăn", "Thiết bị gia dụng",
    "Thể thao & Ngoài trời", "Đồ dùng cho thú cưng",
    "Trang phục nữ & Đồ lót", "Sách tạp chí", "Hành lý & Túi xách",
    "Trang phục nam & Đồ lót", "Đồ chơi sở thích",
]
THE_LOAI = [
    "Unbox", "Kiểm chứng", "Drama - Giải trí", "Daily - Vlog",
    "Công nghiệp", "Mix & Match (phối đồ)", "Try on (thử đồ)",
    "Test công năng", "Tips chia sẻ", "Decor nhà cửa",
    "Chăm sóc nhà cửa", "Nấu ăn", "Ăn thử ASMR",
    "Chăm sóc cá nhân", "Skincare và Make up", "Đồ dùng em bé", "Hoạt hình",
]
VUNG_MIEN = ["Miền Bắc", "Miền Trung", "Miền Nam", "Miền Tây", "Dân tộc thiểu số"]
HINH_THUC = ["Cast", "Mini cast", "Free cast", "AFF"]
CAP_KOC = ["Cấp 1", "Cấp 2"]
CACH_QUAY = ["Review", "One Shot", "POV", "Decor ASMR Vlog", "Nấu ăn", "AI"]
DANG_CONG_TAC = ["Video", "Livestream", "Cast"]
TRANG_THAI = [
    "Chưa liên lạc được", "Đã liên hệ", "Đang thương lượng",
    "Đang làm việc", "Từ chối hợp tác",
]


FIELDS = [
    # ── Định danh ──
    {"field_name": "Tên kênh", "type": FT.TEXT},  # primary
    {"field_name": "Link TikTok", "type": FT.URL},
    {"field_name": "Số điện thoại", "type": FT.PHONE},
    {"field_name": "Gmail", "type": FT.TEXT},
    {"field_name": "Địa chỉ", "type": FT.TEXT},
    # ── Phân loại ──
    {"field_name": "Ngành hàng", "type": FT.MULTI_SELECT, "property": sel(*NGANH_HANG)},
    {"field_name": "Thể loại nội dung", "type": FT.SINGLE_SELECT, "property": sel(*THE_LOAI)},
    {"field_name": "Vùng miền", "type": FT.SINGLE_SELECT, "property": sel(*VUNG_MIEN)},
    {"field_name": "Hình thức", "type": FT.SINGLE_SELECT, "property": sel(*HINH_THUC)},
    {"field_name": "Cấp KOC", "type": FT.SINGLE_SELECT, "property": sel(*CAP_KOC)},
    {"field_name": "Cách quay", "type": FT.SINGLE_SELECT, "property": sel(*CACH_QUAY)},
    {"field_name": "Dạng cộng tác", "type": FT.MULTI_SELECT, "property": sel(*DANG_CONG_TAC)},
    # ── Vận hành ──
    {"field_name": "Trạng thái làm việc", "type": FT.SINGLE_SELECT, "property": sel(*TRANG_THAI)},
    {"field_name": "Người tìm KOC", "type": FT.PERSON, "property": {"multiple": False}},
    {"field_name": "Ngày nhập", "type": FT.DATETIME, "property": DATE},
    {"field_name": "Ghi chú booking", "type": FT.TEXT},
    # ── Hiệu suất (tính từ Hợp tác/Video) ──
    {"field_name": "Tổng số hợp tác", "type": FT.NUMBER, "property": INT},
    {"field_name": "Tổng view tích luỹ", "type": FT.NUMBER, "property": INT},
    {"field_name": "Đánh giá SAO TB", "type": FT.NUMBER, "property": {"formatter": "0.0"}},
]


def resolve_dns(host="open.larksuite.com", tries=5):
    for i in range(tries):
        try:
            socket.getaddrinfo(host, 443)
            return True
        except socket.gaierror:
            if i == tries - 1:
                return False
            time.sleep(2)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--create", action="store_true")
    args = ap.parse_args()

    console.print(f"[bold]Bảng:[/bold] {TABLE_NAME}  ({len(FIELDS)} trường)")
    for f in FIELDS:
        console.print(f"  • {f['field_name']}  (type={f['type']})")

    if not args.create:
        console.print("\n[yellow]Dry-run. Thêm --create để tạo thật.[/yellow]")
        return

    if not resolve_dns():
        console.print("[red]Không resolve được DNS open.larksuite.com[/red]")
        sys.exit(1)

    c = LarkClient()
    # Field đầu tiên là primary -> tạo bảng với chính field đó để tránh cột mặc định thừa
    first = FIELDS[0]
    res = c.create_table(APP_TOKEN, TABLE_NAME, fields=[first])
    table_id = res["table_id"]
    console.print(f"[green]✓ Tạo bảng:[/green] {table_id}")

    for f in FIELDS[1:]:
        for attempt in range(4):
            try:
                c.create_field(APP_TOKEN, table_id, f)
                console.print(f"  [green]+[/green] {f['field_name']}")
                break
            except LarkError as e:
                if attempt == 3:
                    console.print(f"  [red]✗ {f['field_name']}: {e}[/red]")
                else:
                    time.sleep(2)

    console.print(f"\n[bold green]XONG.[/bold green] table_id = {table_id}")
    console.print(f"https://2sgroupvn.sg.larksuite.com/base/{APP_TOKEN}?table={table_id}")


if __name__ == "__main__":
    main()
