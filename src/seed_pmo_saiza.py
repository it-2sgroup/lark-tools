#!/usr/bin/env python3
"""Nạp dự án THẬT "Website Saiza (saiza.vn)" vào Base PMO.

Khác với seed_pmo_demo.py (dữ liệu giả để test công thức), đây là dữ liệu
thật dựng từ khảo sát repo `saiza-website` thật: package.json, git log,
docs/lark-qa-test-plan.md — không bịa. Epic A/B/C phản ánh phần đã ổn định
(không có bằng chứng ngày hoàn thành chính xác nên để trống "Ngày xong").
Epic D lấy đúng ngày từ git log (có bằng chứng). Epic E/F/G/H là việc còn
lại, suy ra từ tài liệu QA + giới hạn đã biết.

    python seed_pmo_saiza.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from lark_client import LarkClient  # noqa: E402

STATE = Path(__file__).parent.parent / "reports" / "pmo_base_state.json"

# record_id có sẵn trong Base — đã xác nhận trước khi chạy, không tạo trùng
NS_KIM_TIEN = "recvuysAD22k4I"
PB_IT = "recvuysAreVjkt"
SPRINT_CURRENT = "recvuysAPFz1O3"  # S2026-37, 07/09 → 20/09/2026

TRONG_SO_TU_SP = {1: "1 Rất nhỏ", 2: "1 Rất nhỏ", 3: "2 Nhỏ",
                  5: "3 Vừa", 8: "4 Lớn", 13: "5 Rất lớn"}


def ms(y, m, d) -> int:
    return int(datetime(y, m, d, tzinfo=timezone.utc).timestamp() * 1000)


DEADLINE_GO_LIVE = ms(2026, 9, 14)  # suy từ "tuần sau" trong tài liệu ghi 05/09

EPICS = [
    ("A", "Nền tảng Website công khai (Public site)", "Epic", "Hoàn thành"),
    ("B", "Hệ thống quản trị nội dung (Admin CRUD)", "Epic", "Hoàn thành"),
    ("C", "Phân quyền & danh mục tuỳ biến", "Epic", "Hoàn thành"),
    ("D", "Tích hợp Lark — Drive/Chia sẻ/Đa tổ chức", "Epic", "Đang làm"),
    ("E", "Bảo mật & Hardening trước go-live", "Epic", "Chưa bắt đầu"),
    ("F", "QA thủ công trước 30 người dùng thật", "Epic", "Chưa bắt đầu"),
    ("G", "Go-live cho 30 người dùng thật", "Cột mốc", "Chưa bắt đầu"),
    ("H", "Nợ kỹ thuật / Backlog sau go-live", "Epic", "Chưa bắt đầu"),
]

# (epic, tiêu đề, trạng thái, SP, ưu tiên, ngày xong (None nếu không có bằng chứng))
TASKS = [
    # Epic A — historical, không có bằng chứng ngày chính xác (trước cửa sổ git log khảo sát)
    ("A", "Trang chủ + điều hướng + layout site", "Done", 5, "P1", None),
    ("A", "Sản phẩm: danh sách + trang chi tiết (san-pham/[slug])", "Done", 5, "P1", None),
    ("A", "Tin tức: danh sách + trang chi tiết (tin-tuc/[slug])", "Done", 5, "P1", None),
    ("A", "Tuyển dụng: danh sách + trang chi tiết (tuyen-dung/[slug])", "Done", 5, "P1", None),
    ("A", "Giới thiệu, Đối tác/Đại lý, Liên hệ (form lưu Supabase)", "Done", 5, "P1", None),
    # Epic B
    ("B", "CRUD Sản phẩm/Tin tức/Tuyển dụng trong admin", "Done", 8, "P1", None),
    ("B", "Quản lý Hình ảnh site + Nội dung text + Liên kết/cấu hình", "Done", 8, "P1", None),
    ("B", "Dashboard admin + biểu đồ thống kê (Recharts)", "Done", 5, "P2", None),
    ("B", "Quản lý Liên hệ/lead từ form site", "Done", 3, "P2", None),
    ("B", "Nhân sự + Hồ sơ cá nhân + đăng nhập/đặt mật khẩu", "Done", 5, "P1", None),
    # Epic C
    ("C", "Thay 3-role cứng bằng role tuỳ biến do admin chỉnh (roleCapabilities)", "Done", 8, "P1", ms(2026, 9, 5)),
    ("C", "Chuyển phòng ban/mã tổ chức/loại tài liệu từ hard-code sang bảng DB", "Done", 5, "P1", ms(2026, 9, 5)),
    ("C", "Tách quyền Lark thành 3 capability riêng, khoá tab thay vì ẩn", "Done", 5, "P1", ms(2026, 9, 5)),
    # Epic D — có ngày commit thật
    ("D", "Đồng bộ danh bạ nhân viên Lark + bộ chọn liên hệ kiểu Lark", "Done", 8, "P1", ms(2026, 9, 5)),
    ("D", "Thùng rác Lark 30 ngày (soft-delete/khôi phục) + vá lỗ hổng quyền đi kèm", "Done", 13, "P0", ms(2026, 9, 5)),
    ("D", "Tối ưu điều hướng Drive tức thời (cache-first + SWR + prefetch)", "Done", 5, "P2", ms(2026, 9, 5)),
    ("D", "Đổi mới toast thông báo, ẩn lỗi kỹ thuật thô khỏi người dùng", "Done", 3, "P2", ms(2026, 9, 5)),
    ("D", "Đa tổ chức Lark: gán app mặc định theo nhân viên + gom file mới về 2sgroup Pro", "Done", 8, "P1", ms(2026, 9, 8)),
    ("D", "Sửa chia sẻ file/chuyển quyền sở hữu qua tra cứu email (lỗi nghiêm trọng)", "Done", 5, "P0", ms(2026, 9, 8)),
    ("D", "Cấp quyền chỉnh sửa xuyên tổ chức theo tên (bỏ share link công khai)", "Done", 5, "P1", ms(2026, 9, 8)),
    ("D", "Sửa danh bạ hiện trùng dòng theo tổ chức + PeoplePicker cắt gợi ý", "Done", 3, "P2", ms(2026, 9, 6)),
    ("D", "Bật đặt tên tự do + mẫu đặt tên đã lưu trong popup Tạo file", "Đang làm", 5, "P2", None),
    # Epic E — chưa làm, chặn go-live
    ("E", "Áp dụng migration 0016 (security hardening round 2) lên Supabase production", "To do", 2, "P0", None),
    ("E", "Áp dụng migration 0017 (Lark trash) lên Supabase production", "To do", 2, "P0", None),
    ("E", "Xác nhận RLS chặn truy cập ẩn danh vào lark_contact_cache/lark_drive_cache/lark_folders/lark_folder_cache", "To do", 3, "P0", None),
    ("E", "Rà lại CSP nonce trên toàn bộ trang /admin/*", "To do", 2, "P1", None),
    # Epic F — 9 nhóm test case theo docs/lark-qa-test-plan.md
    ("F", "QA: Thêm nhân viên & edge case (mục 1)", "To do", 3, "P1", None),
    ("F", "QA: Đăng nhập & phân quyền hiển thị theo role (mục 2)", "To do", 3, "P1", None),
    ("F", "QA: Quy ước đặt tên & tạo file — edge case (mục 3)", "To do", 5, "P1", None),
    ("F", "QA: Danh sách/tìm kiếm/phân trang (mục 4)", "To do", 2, "P2", None),
    ("F", "QA: Chia sẻ/Di chuyển/Chuyển quyền/Xoá (mục 5)", "To do", 5, "P0", None),
    ("F", "QA: Thùng rác — tính năng mới (mục 6)", "To do", 5, "P0", None),
    ("F", "QA: Thao tác đồng thời hai người cùng lúc (mục 7)", "To do", 3, "P1", None),
    ("F", "QA: Bảo mật — xác nhận từng lỗ hổng đã vá (mục 8)", "To do", 5, "P0", None),
    ("F", "npm run build sạch + npm test pass toàn bộ + xác nhận deploy production trả 307 ở /admin/lark", "To do", 2, "P0", None),
    # Epic G — milestone go-live
    ("G", "Đào tạo/hướng dẫn sử dụng cho 30 người dùng thật", "To do", 3, "P1", None),
    ("G", "Thông báo giới hạn đã biết cho người dùng (dọn rác không đúng giờ tuyệt đối, Drive vẫn org-wide)", "To do", 1, "P2", None),
    ("G", "Giám sát tuần đầu vận hành thật + kênh báo lỗi nhanh", "To do", 3, "P1", None),
    # Epic H — backlog, KHÔNG gắn sprint hiện tại
    ("H", "Cron job thật để dọn thùng rác quá hạn (thay vì quét khi có người load trang)", "Backlog", 5, "P3", None),
    ("H", "Giới hạn hiển thị Drive theo phòng ban thay vì org-wide", "Backlog", 8, "P3", None),
]

# epic nào gắn vào sprint hiện tại (quyết định "SP Cam kết" của DAS-01)
SPRINT_EPICS = {"D", "E", "F", "G"}


def main():
    c = LarkClient()
    tok = json.loads(STATE.read_text())["app_token"]
    tb = {t["name"]: t["table_id"] for t in c.list_tables(tok)}

    da = c.create_records(tok, tb["DA-01_Dự án"], [{"fields": {
        "Mã dự án": "IT-001", "Tên dự án": "Website Saiza (saiza.vn)",
        "Mô tả": "Next.js 16 + React 19 + Supabase + Tailwind 4. Site công khai + "
                 "quản trị CRUD + tích hợp sâu Lark Drive/danh bạ/thùng rác/đa tổ chức. "
                 "Sắp đưa vào dùng thật cho 30 người dùng.",
        "Loại dự án": "IT", "Chỉ số chính": "Story Point", "Trạng thái": "Đang chạy",
        "PM phụ trách": [NS_KIM_TIEN], "Phòng ban chủ trì": [PB_IT],
        "Deadline": DEADLINE_GO_LIVE,
    }}])["records"][0]["record_id"]
    print(f"✅ DA-01: Website Saiza ({da})")

    epic_ids = {}
    for key, ten, loai, trang_thai in EPICS:
        r = c.create_records(tok, tb["EPIC-01_Hạng mục"], [{"fields": {
            "Tên hạng mục": ten, "Loại": loai, "Trạng thái": trang_thai,
            "Dự án": [da],
        }}])["records"][0]["record_id"]
        epic_ids[key] = r
        print(f"   ✅ Epic {key}: {ten}")

    das = c.create_records(tok, tb["DAS-01_Sprint-Dự án"], [{"fields": {
        "Khoá": "IT-001 · S2026-37", "Dự án": [da], "Sprint": [SPRINT_CURRENT],
        "Ghi chú sprint": "Cam kết = tổng SP của Epic D (tích hợp Lark, đang chạy) + "
                          "E (bảo mật) + F (QA) + G (go-live). Epic A/B/C là nền tảng "
                          "đã ổn định từ trước, không tính vào cam kết sprint này. "
                          "Epic H là backlog, cố ý không gắn sprint.",
    }}])["records"][0]["record_id"]

    sprint_tasks = [t for t in TASKS if t[0] in SPRINT_EPICS]
    ck_sp = sum(t[3] for t in sprint_tasks)
    ck_task = len(sprint_tasks)
    ck_ts = sum({1: 1, 2: 2, 3: 3, 5: 3, 8: 5, 13: 8}[t[3]] for t in sprint_tasks)
    ck_gio = sum(t[3] * 3 for t in sprint_tasks)  # heuristic: 3 giờ / story point
    c.update_record(tok, tb["DAS-01_Sprint-Dự án"], das, {
        "SP Cam kết": ck_sp, "Task Cam kết": ck_task,
        "Trọng số Cam kết": ck_ts, "Giờ Cam kết": ck_gio,
    })
    print(f"✅ DAS-01: cam kết sprint = {ck_sp} SP · {ck_task} task · "
          f"trọng số {ck_ts} · {ck_gio} giờ")

    rows = []
    for epic, ten, tt, sp, uu_tien, ngay_xong in TASKS:
        f = {
            "Tiêu đề": ten, "Trạng thái": tt, "Story Point": sp,
            "Trọng số": TRONG_SO_TU_SP[sp], "Giờ ước tính": sp * 3,
            "Ưu tiên": uu_tien, "Người thực hiện": [NS_KIM_TIEN],
            "Dự án": [da], "Hạng mục": [epic_ids[epic]],
        }
        if epic in SPRINT_EPICS:
            f["Sprint-Dự án"] = [das]
            f["Sprint gốc"] = "S2026-37"
        if ngay_xong:
            f["Ngày xong"] = ngay_xong
        if tt in ("To do", "Đang làm") and epic in SPRINT_EPICS:
            f["Ngày cam kết"] = DEADLINE_GO_LIVE
        rows.append({"fields": f})
    c.create_records(tok, tb["TASK-01_Công việc"], rows)
    print(f"✅ TASK-01: {len(rows)} task ({sum(1 for t in TASKS if t[2]=='Done')} Done)")

    blocks = [
        {"fields": {
            "Tiêu đề": "Chưa xác nhận migration 0016/0017 đã chạy trên Supabase production",
            "Mô tả": "docs/lark-qa-test-plan.md mục 0 đánh dấu [ ] chưa chạy. Nếu go-live "
                     "mà chưa áp dụng, RLS hardening + bảng lark_trash sẽ thiếu trên production.",
            "Mức nghiêm trọng": "Cao", "Trạng thái": "Đang mở",
            "Ngày phát sinh": ms(2026, 9, 8), "Dự án": [da],
        }},
        {"fields": {
            "Tiêu đề": "Không có cron job thật cho dọn thùng rác quá hạn",
            "Mô tả": "purgeExpiredTrash chỉ chạy khi có người load trang Lark (tối đa "
                     "1 lần/6 tiếng/app, 20 file/lượt). Không mất dữ liệu, chỉ trễ dọn. "
                     "Giới hạn đã biết, không chặn go-live nhưng cần thông báo người dùng.",
            "Mức nghiêm trọng": "Trung bình", "Trạng thái": "Đang mở",
            "Ngày phát sinh": ms(2026, 9, 8), "Dự án": [da],
        }},
    ]
    c.create_records(tok, tb["BLOCK-01_Vướng mắc"], blocks)
    print(f"✅ BLOCK-01: {len(blocks)} vướng mắc")

    print(f"\nBase: https://2sgroupvn.sg.larksuite.com/base/{tok}")


if __name__ == "__main__":
    main()
