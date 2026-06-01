"""
Dựng KHU LÀM VIỆC BOOKING MỚI (sạch) — thêm bảng vào Base hiện có.

Base đích: QU5KblYypavEkaswAJPl0Vebg6j (chứa danh bạ KOC + Sản phẩm)
- KHÔNG đụng bảng cũ. Chỉ TẠO THÊM 4 bảng mới.
- Link thẳng vào 2 bảng có sẵn:
    Danh bạ KOC  = tbltzFfJDS32TZko  (Thông tin TIKTOKER)
    Sản phẩm     = tbl1VjzQGH031ZdB  (Danh sách Sản phẩm)

Chạy:
    python3 src/build_booking_workspace.py            # dry-run: in schema
    python3 src/build_booking_workspace.py --create   # tạo thật
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from rich.console import Console

from lark_client import FieldType as FT
from lark_client import LarkClient, LarkError

console = Console()

APP_TOKEN = "QU5KblYypavEkaswAJPl0Vebg6j"
TBL_DANHBA = "tbltzFfJDS32TZko"   # Thông tin TIKTOKER
TBL_SANPHAM = "tbl1VjzQGH031ZdB"  # Danh sách Sản phẩm

PREFIX = "BK · "  # nhãn nhận diện khu mới

VND = {"formatter": "0", "currency_code": "VND"}
DATE = {"date_formatter": "yyyy/MM/dd"}
STAR = {"rating": {"symbol": "star"}, "min": 0, "max": 5}


def sel(*names):
    return {"options": [{"name": n, "color": i % 10} for i, n in enumerate(names)]}


# ── Schema. _link_to: "EXIST:<table_id>" link bảng có sẵn; "NEW:<tên>" link bảng mới ──
SCHEMA = {
    "Chiến dịch": {
        "fields": [
            {"field_name": "Tên chiến dịch", "type": FT.TEXT},
            {"field_name": "Mã chiến dịch", "type": FT.TEXT},
            {"field_name": "Loại CD", "type": FT.SINGLE_SELECT,
             "property": sel("Free cast", "Mini cast", "Cast")},
            {"field_name": "Người QL", "type": FT.PERSON, "property": {"multiple": False}},
            {"field_name": "NV thực hiện", "type": FT.PERSON, "property": {"multiple": True}},
            {"field_name": "Thời gian bắt đầu", "type": FT.DATETIME, "property": DATE},
            {"field_name": "Thời gian kết thúc", "type": FT.DATETIME, "property": DATE},
            {"field_name": "Ngân sách", "type": FT.NUMBER, "ui_type": "Currency", "property": VND},
            {"field_name": "Mục tiêu số KOC", "type": FT.NUMBER, "property": {"formatter": "0"}},
            {"field_name": "Mục tiêu view", "type": FT.NUMBER, "property": {"formatter": "0"}},
            {"field_name": "Mục tiêu doanh số", "type": FT.NUMBER, "ui_type": "Currency", "property": VND},
            {"field_name": "Trạng thái", "type": FT.SINGLE_SELECT,
             "property": sel("Draft", "Đang chạy", "Tạm dừng", "Hoàn thành", "Huỷ")},
            {"field_name": "Sản phẩm", "type": FT.LINK, "_link_to": f"EXIST:{TBL_SANPHAM}"},
            {"field_name": "Ghi chú", "type": FT.TEXT},
        ],
    },
    "Hợp tác": {
        "fields": [
            {"field_name": "Mã hợp tác", "type": FT.TEXT},
            {"field_name": "Chiến dịch", "type": FT.LINK, "_link_to": "NEW:Chiến dịch"},
            {"field_name": "KOC", "type": FT.LINK, "_link_to": f"EXIST:{TBL_DANHBA}"},
            {"field_name": "NV booking", "type": FT.PERSON, "property": {"multiple": False}},
            {"field_name": "Trạng thái", "type": FT.SINGLE_SELECT,
             "property": sel("Đang liên hệ", "Chờ phản hồi", "Đồng ý", "Từ chối",
                             "Đã gửi mẫu", "Chờ demo", "Duyệt demo", "Đang chạy",
                             "Hoàn thành", "Huỷ")},
            {"field_name": "Lý do từ chối", "type": FT.TEXT},
            {"field_name": "Giá thoả thuận", "type": FT.NUMBER, "ui_type": "Currency", "property": VND},
            {"field_name": "Ngày KOC đồng ý", "type": FT.DATETIME, "property": DATE},
            {"field_name": "Ngày gửi mẫu", "type": FT.DATETIME, "property": DATE},
            {"field_name": "Kịch bản áp dụng", "type": FT.TEXT},
            {"field_name": "Đánh giá KOC (0-5)", "type": FT.NUMBER, "property": {"formatter": "0"}},
            {"field_name": "Trạng thái thanh toán", "type": FT.SINGLE_SELECT,
             "property": sel("Chưa", "Chờ duyệt", "Đã duyệt", "Đã chuyển")},
            {"field_name": "Ghi chú", "type": FT.TEXT},
        ],
    },
    "Video": {
        "fields": [
            {"field_name": "Mã video", "type": FT.TEXT},
            {"field_name": "Hợp tác", "type": FT.LINK, "_link_to": "NEW:Hợp tác"},
            {"field_name": "Link video", "type": FT.URL},
            {"field_name": "Video ID", "type": FT.TEXT},
            {"field_name": "Ngày đăng", "type": FT.DATETIME, "property": DATE},
            {"field_name": "View", "type": FT.NUMBER, "property": {"formatter": "0"}},
            {"field_name": "Doanh số", "type": FT.NUMBER, "ui_type": "Currency", "property": VND},
            {"field_name": "Số đơn", "type": FT.NUMBER, "property": {"formatter": "0"}},
            {"field_name": "Likes", "type": FT.NUMBER, "property": {"formatter": "0"}},
            {"field_name": "Nguồn số liệu", "type": FT.SINGLE_SELECT,
             "property": sel("Tự động", "Nhập tay")},
            {"field_name": "Cập nhật lúc", "type": FT.DATETIME,
             "property": {"date_formatter": "yyyy/MM/dd HH:mm"}},
            {"field_name": "SP gắn link", "type": FT.LINK, "_link_to": f"EXIST:{TBL_SANPHAM}"},
        ],
    },
    "Thanh toán": {
        "fields": [
            {"field_name": "Mã TT", "type": FT.TEXT},
            {"field_name": "Hợp tác", "type": FT.LINK, "_link_to": "NEW:Hợp tác"},
            {"field_name": "Loại", "type": FT.SINGLE_SELECT,
             "property": sel("Ứng trước", "Tất toán", "Bonus", "Hoàn")},
            {"field_name": "Số tiền", "type": FT.NUMBER, "ui_type": "Currency", "property": VND},
            {"field_name": "Kỳ thanh toán", "type": FT.TEXT},
            {"field_name": "Phương thức", "type": FT.SINGLE_SELECT,
             "property": sel("Chuyển khoản", "Tiền mặt", "Ví điện tử")},
            {"field_name": "Trạng thái", "type": FT.SINGLE_SELECT,
             "property": sel("Chờ duyệt", "Đã duyệt", "Đã chuyển", "Lỗi")},
            {"field_name": "Ngày chuyển", "type": FT.DATETIME, "property": DATE},
            {"field_name": "Chứng từ", "type": FT.ATTACHMENT},
            {"field_name": "Ghi chú", "type": FT.TEXT},
        ],
    },
}

CREATE_ORDER = ["Chiến dịch", "Hợp tác", "Video", "Thanh toán"]


def build():
    c = LarkClient()
    new_ids: dict[str, str] = {}
    pending: list[tuple[str, dict]] = []

    for tname in CREATE_ORDER:
        immediate, deferred = [], []
        for f in SCHEMA[tname]["fields"]:
            if "_link_to" in f:
                deferred.append(f)
            else:
                immediate.append(f)
        try:
            res = c.create_table(APP_TOKEN, PREFIX + tname, immediate)
        except LarkError as e:
            console.print(f"[red]❌ Tạo bảng {tname}: {e}[/red]")
            return 1
        tid = res.get("table_id")
        new_ids[tname] = tid
        console.print(f"[green]✅ Tạo bảng[/green] {PREFIX}{tname} — {tid} ({len(immediate)} trường)")
        for f in deferred:
            pending.append((tname, f))

    console.print(f"\n[bold]Nối {len(pending)} trường liên kết...[/bold]")
    for tname, f in pending:
        target = f["_link_to"]
        if target.startswith("EXIST:"):
            target_id = target.split(":", 1)[1]
        else:  # NEW:
            target_id = new_ids[target.split(":", 1)[1]]
        payload = {"field_name": f["field_name"], "type": FT.LINK,
                   "property": {"table_id": target_id}}
        try:
            c.create_field(APP_TOKEN, new_ids[tname], payload)
            console.print(f"   [green]✅[/green] {tname}.{f['field_name']} → {target_id}")
        except LarkError as e:
            console.print(f"   [red]❌[/red] {tname}.{f['field_name']}: {e}")

    console.rule("[bold green]HOÀN TẤT")
    console.print("Bảng mới (table_id):")
    for n, i in new_ids.items():
        console.print(f"  {PREFIX}{n}: {i}")
    console.print(f"\nMở Base: https://2sgroupvn.sg.larksuite.com/base/{APP_TOKEN}")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--create", action="store_true")
    args = ap.parse_args()
    if not args.create:
        for tname in CREATE_ORDER:
            console.print(f"\n[bold cyan]{PREFIX}{tname}[/bold cyan]")
            for f in SCHEMA[tname]["fields"]:
                link = f.get("_link_to", "")
                console.print(f"  • {f['field_name']:24} type={f['type']:5} {link}")
        console.print("\n[yellow]Dry-run. Chạy --create để tạo thật.[/yellow]")
        return 0
    return build()


if __name__ == "__main__":
    sys.exit(main())
