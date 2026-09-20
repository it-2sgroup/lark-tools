#!/usr/bin/env python3
"""Nạp dữ liệu mẫu vào Base PMO để kiểm chứng công thức ra số thật.

Dùng tên nhân sự chung chung (PM A, Dev B...) — không đưa tên nhân viên thật
vào Base demo.

    python seed_pmo_demo.py
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from lark_client import LarkClient  # noqa: E402

STATE = Path(__file__).parent.parent / "reports" / "pmo_base_state.json"


def ms(y, m, d) -> int:
    return int(datetime(y, m, d, tzinfo=timezone.utc).timestamp() * 1000)


def main():
    c = LarkClient()
    tok = json.loads(STATE.read_text())["app_token"]
    tb = {t["name"]: t["table_id"] for t in c.list_tables(tok)}

    def add(table, rows) -> list[str]:
        r = c.create_records(tok, tb[table], [{"fields": f} for f in rows])
        return [x["record_id"] for x in r["records"]]

    pb = add("PB-01_Phòng ban", [
        {"Tên phòng": "Phòng IT", "Mã phòng": "IT"},
        {"Tên phòng": "Phòng Marketing", "Mã phòng": "MKT"},
    ])
    ns = add("NS-01_Nhân sự", [
        {"Họ tên": "PM A", "Mã NV": "NV001", "Vai trò": "PM",
         "Trạng thái NS": "Đang làm", "Phòng ban": [pb[0]]},
        {"Họ tên": "Dev B", "Mã NV": "NV002", "Vai trò": "Dev",
         "Trạng thái NS": "Đang làm", "Phòng ban": [pb[0]]},
        {"Họ tên": "MKT C", "Mã NV": "NV003", "Vai trò": "Marketing",
         "Trạng thái NS": "Đang làm", "Phòng ban": [pb[1]]},
    ])

    # Sprint hiện tại chứa hôm nay để "% Thời gian đã trôi" ra giá trị giữa 0-100
    spr = add("SPR-01_Sprint", [
        {"Mã Sprint": "S2026-35", "Ngày bắt đầu": ms(2026, 8, 24),
         "Ngày kết thúc": ms(2026, 9, 6), "Trạng thái": "Đã đóng",
         "Mục tiêu sprint": "Hoàn thiện luồng đăng nhập"},
        {"Mã Sprint": "S2026-37", "Ngày bắt đầu": ms(2026, 9, 7),
         "Ngày kết thúc": ms(2026, 9, 20), "Trạng thái": "Đang chạy",
         "Mục tiêu sprint": "Ra mắt trang duyệt KOC"},
    ])
    cur = spr[1]

    da = add("DA-01_Dự án", [
        {"Mã dự án": "IT-001", "Tên dự án": "Webapp duyệt KOC", "Loại dự án": "IT",
         "Chỉ số chính": "Story Point", "Trạng thái": "Đang chạy",
         "PM phụ trách": [ns[0]], "Phòng ban chủ trì": [pb[0]],
         "Ngày bắt đầu": ms(2026, 8, 24), "Deadline": ms(2026, 12, 31)},
        {"Mã dự án": "BK-001", "Tên dự án": "Mời KOC quý 4", "Loại dự án": "Booking",
         "Chỉ số chính": "Số task", "Trạng thái": "Đang chạy",
         "PM phụ trách": [ns[2]], "Phòng ban chủ trì": [pb[1]],
         "Ngày bắt đầu": ms(2026, 9, 1), "Deadline": ms(2026, 12, 31)},
        {"Mã dự án": "MKT-001", "Tên dự án": "Chiến dịch Tết 2027", "Loại dự án": "Marketing",
         "Chỉ số chính": "Trọng số", "Trạng thái": "Đang chạy",
         "PM phụ trách": [ns[2]], "Phòng ban chủ trì": [pb[1]],
         "Ngày bắt đầu": ms(2026, 9, 7), "Deadline": ms(2027, 1, 20)},
    ])

    # Cam kết = đóng băng đầu sprint. Cố tình đặt lệch so với thực tế bên dưới
    # để thấy % Thay đổi phạm vi khác 0.
    das = add("DAS-01_Sprint-Dự án", [
        {"Khoá": "IT-001 · S2026-37", "Dự án": [da[0]], "Sprint": [cur],
         "SP Cam kết": 21, "Task Cam kết": 6, "Trọng số Cam kết": 16, "Giờ Cam kết": 80},
        {"Khoá": "BK-001 · S2026-37", "Dự án": [da[1]], "Sprint": [cur],
         "SP Cam kết": 0, "Task Cam kết": 5, "Trọng số Cam kết": 8, "Giờ Cam kết": 30},
        {"Khoá": "MKT-001 · S2026-37", "Dự án": [da[2]], "Sprint": [cur],
         "SP Cam kết": 0, "Task Cam kết": 4, "Trọng số Cam kết": 14, "Giờ Cam kết": 40},
    ])

    D = "Done"
    tasks = [
        # IT — 21 SP cam kết, xong 13, thêm 3 SP giữa sprint (scope creep)
        ("Thiết kế schema duyệt KOC", D, 5, "3 Vừa", 100, 8, "P1", ns[1], das[0]),
        ("API danh sách KOC chờ duyệt", D, 8, "4 Lớn", 100, 16, "P0", ns[1], das[0]),
        ("Giao diện bảng duyệt", "Đang làm", 5, "3 Vừa", 40, 10, "P1", ns[1], das[0]),
        ("Phân quyền theo phòng ban", "To do", 3, "2 Nhỏ", 0, 6, "P2", ns[1], das[0]),
        ("Sửa lỗi lệch múi giờ (phát sinh)", "Đang làm", 3, "2 Nhỏ", 50, 4, "P0", ns[1], das[0]),
        # Booking — 5 task cam kết, xong 3
        ("Mời 20 KOC nhóm nano", D, 0, "2 Nhỏ", 100, 6, "P1", ns[2], das[1]),
        ("Gửi hàng mẫu đợt 1", D, 0, "2 Nhỏ", 100, 4, "P1", ns[2], das[1]),
        ("Thu consent PDPA", D, 0, "3 Vừa", 100, 5, "P0", ns[2], das[1]),
        ("Chốt kịch bản video", "Đang làm", 0, "3 Vừa", 60, 5, "P2", ns[2], das[1]),
        ("Đối soát hoa hồng", "To do", 0, "2 Nhỏ", 0, 3, "P2", ns[2], das[1]),
        # Marketing — trọng số, có công một phần
        ("Bộ ảnh sản phẩm Tết", D, 0, "4 Lớn", 100, 12, "P1", ns[2], das[2]),
        ("Kịch bản livestream", "Đang làm", 0, "5 Rất lớn", 30, 16, "P1", ns[2], das[2]),
        ("Landing page chiến dịch", "To do", 0, "3 Vừa", 0, 8, "P2", ns[2], das[2]),
        ("Hợp đồng KOL chính", "Huỷ", 0, "2 Nhỏ", 0, 4, "P3", ns[2], das[2]),
    ]
    add("TASK-01_Công việc", [{
        "Tiêu đề": t[0], "Trạng thái": t[1], "Story Point": t[2], "Trọng số": t[3],
        "% Tự khai": t[4], "Giờ ước tính": t[5], "Ưu tiên": t[6],
        "Người thực hiện": [t[7]], "Sprint-Dự án": [t[8]],
        "Ngày cam kết": ms(2026, 9, 20), "Sprint gốc": "S2026-37",
    } for t in tasks])

    print(f"✅ Nạp xong: {len(pb)} phòng ban · {len(ns)} nhân sự · {len(spr)} sprint · "
          f"{len(da)} dự án · {len(das)} dòng DAS · {len(tasks)} task")
    print(f"   Base: https://2sgroupvn.sg.larksuite.com/base/{tok}")


if __name__ == "__main__":
    main()
