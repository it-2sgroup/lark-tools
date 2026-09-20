#!/usr/bin/env python3
"""Dựng Base PMO_Hệ thống_Quản lý Dự án Agile trên Lark.

Chạy 2 pha vì Lark API KHÔNG tạo được field Rollup/Lookup (type 19 từ chối
mọi shape property — đã kiểm chứng). Rollup phải tạo tay trên UI.

    pha A:  python build_pmo_base.py a            # tạo Base + bảng + field + link + formula cùng bảng
            python build_pmo_base.py a --into TOKEN   # dựng vào Base có sẵn
    pha C:  python build_pmo_base.py c            # tạo formula % (sau khi đã có rollup)
    kiểm:   python build_pmo_base.py check        # đọc lại giá trị tính ra

Quirk đã trả giá để biết (đừng sửa lại):
  - formula_expression phải tham chiếu cột bằng dạng ĐẦY ĐỦ
    `bitable::$table[tblX].$field[fldY]`. Hai dạng kia đều SAI mà KHÔNG báo lỗi:
    `{Tên cột}` và `fldY` trần đều được API nhận, lưu nguyên văn, rồi mọi ô
    trả null im lặng. Chỉ tên cột trần cũng được (Lark tự chuẩn hoá) nhưng vỡ
    ngay khi tên cột có dấu cách/đổi tên → không dùng.
  - link phải là type 21 (hai chiều). type 18 không tạo field ngược ở bảng
    cha nên không rollup được.
  - formula không cộng được qua link (SUM(link) → null). Bắt buộc dùng Rollup.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from lark_client import LarkClient, LarkError  # noqa: E402

STATE = Path(__file__).parent.parent / "reports" / "pmo_base_state.json"

BASE_NAME = "PMO_Hệ thống_Quản lý Dự án Agile"

# ── mã kiểu field ──
TEXT, NUM, SEL, MSEL, DATE, CHECK, PERSON = 1, 2, 3, 4, 5, 7, 11
URL, LINK2, FORMULA, AUTONUM, EMAIL = 15, 21, 20, 1005, 1103


def sel(*names):
    return {"options": [{"name": n} for n in names]}


def num(fmt="0"):
    return {"formatter": fmt}


def date():
    return {"date_formatter": "yyyy/MM/dd"}


# ════════════════════════════════════════════════════════════
# PHA A — bảng, field thường, link hai chiều, formula cùng bảng
# ════════════════════════════════════════════════════════════

# Thứ tự tạo bảng quan trọng: bảng được trỏ tới phải có trước.
TABLES: list[tuple[str, list[dict]]] = [
    ("PB-01_Phòng ban", [
        {"field_name": "Tên phòng", "type": TEXT},
        {"field_name": "Mã phòng", "type": TEXT},
        {"field_name": "Trưởng phòng", "type": PERSON, "property": {"multiple": False}},
    ]),
    ("NS-01_Nhân sự", [
        {"field_name": "Họ tên", "type": TEXT},
        {"field_name": "Mã NV", "type": TEXT},
        {"field_name": "Email", "type": EMAIL},
        {"field_name": "Vai trò", "type": SEL,
         "property": sel("PM", "Dev", "QA", "Marketing", "R&D", "Booking", "Khác")},
        {"field_name": "Trạng thái NS", "type": SEL, "property": sel("Đang làm", "Đã nghỉ")},
    ]),
    ("SPR-01_Sprint", [
        {"field_name": "Mã Sprint", "type": TEXT},
        {"field_name": "Ngày bắt đầu", "type": DATE, "property": date()},
        {"field_name": "Ngày kết thúc", "type": DATE, "property": date()},
        {"field_name": "Trạng thái", "type": SEL,
         "property": sel("Chưa mở", "Đang chạy", "Đã đóng")},
        {"field_name": "Mục tiêu sprint", "type": TEXT},
    ]),
    ("DA-01_Dự án", [
        {"field_name": "Mã dự án", "type": TEXT},
        {"field_name": "Tên dự án", "type": TEXT},
        {"field_name": "Mô tả", "type": TEXT},
        {"field_name": "Loại dự án", "type": SEL,
         "property": sel("IT", "Marketing", "R&D", "Booking", "Khác")},
        # ← quyết định công thức nào thành "% Chính"
        {"field_name": "Chỉ số chính", "type": SEL,
         "property": sel("Story Point", "Số task", "Trọng số", "Giờ")},
        {"field_name": "Trạng thái", "type": SEL,
         "property": sel("Khởi tạo", "Đang chạy", "Tạm dừng", "Hoàn thành", "Huỷ")},
        {"field_name": "Ngày bắt đầu", "type": DATE, "property": date()},
        {"field_name": "Deadline", "type": DATE, "property": date()},
        {"field_name": "Link OKR", "type": URL},
    ]),
    ("DAS-01_Sprint-Dự án", [
        {"field_name": "Khoá", "type": TEXT},
        # 4 trường ĐÓNG BĂNG đầu sprint — nhập tay/automation, KHÔNG phải rollup.
        # Đây là mẫu số của mọi công thức %; để nó live thì % luôn ~100%.
        {"field_name": "SP Cam kết", "type": NUM, "property": num("0")},
        {"field_name": "Task Cam kết", "type": NUM, "property": num("0")},
        {"field_name": "Trọng số Cam kết", "type": NUM, "property": num("0")},
        {"field_name": "Giờ Cam kết", "type": NUM, "property": num("0.0")},
        {"field_name": "Ghi chú sprint", "type": TEXT},
    ]),
    ("EPIC-01_Hạng mục", [
        {"field_name": "Tên hạng mục", "type": TEXT},
        {"field_name": "Loại", "type": SEL, "property": sel("Epic", "Cột mốc", "Chiến dịch")},
        {"field_name": "Mô tả", "type": TEXT},
        {"field_name": "Trạng thái", "type": SEL,
         "property": sel("Chưa bắt đầu", "Đang làm", "Hoàn thành", "Huỷ")},
    ]),
    ("TASK-01_Công việc", [
        {"field_name": "Tiêu đề", "type": TEXT},
        {"field_name": "Mã task", "type": AUTONUM},
        {"field_name": "Mô tả", "type": TEXT},
        {"field_name": "Trạng thái", "type": SEL,
         "property": sel("Backlog", "To do", "Đang làm", "Chờ review", "Done", "Huỷ")},
        {"field_name": "Story Point", "type": NUM, "property": num("0")},
        {"field_name": "Trọng số", "type": SEL,
         "property": sel("1 Rất nhỏ", "2 Nhỏ", "3 Vừa", "4 Lớn", "5 Rất lớn")},
        # Number thường, KHÔNG dùng ui_type Percent (Percent hiểu 1 = 100%,
        # rất dễ lệch 100 lần mà không báo lỗi).
        {"field_name": "% Tự khai", "type": NUM, "property": num("0")},
        {"field_name": "Giờ ước tính", "type": NUM, "property": num("0.0")},
        {"field_name": "Ưu tiên", "type": SEL, "property": sel("P0", "P1", "P2", "P3")},
        {"field_name": "Ngày cam kết", "type": DATE, "property": date()},
        {"field_name": "Ngày xong", "type": DATE, "property": date()},
        {"field_name": "Sprint gốc", "type": TEXT},
    ]),
    ("LOG-01_Nhật ký giờ", [
        {"field_name": "Mã log", "type": TEXT},
        {"field_name": "Ngày", "type": DATE, "property": date()},
        {"field_name": "Số giờ", "type": NUM, "property": num("0.0")},
        {"field_name": "Ghi chú", "type": TEXT},
    ]),
    ("SNAP-01_Snapshot tiến độ", [
        {"field_name": "Khoá snapshot", "type": TEXT},
        {"field_name": "Ngày", "type": DATE, "property": date()},
        {"field_name": "SP còn lại", "type": NUM, "property": num("0")},
        {"field_name": "% Chính", "type": NUM, "property": num("0.0")},
        {"field_name": "Task Done", "type": NUM, "property": num("0")},
    ]),
    ("BLOCK-01_Vướng mắc", [
        {"field_name": "Tiêu đề", "type": TEXT},
        {"field_name": "Mô tả", "type": TEXT},
        {"field_name": "Mức nghiêm trọng", "type": SEL,
         "property": sel("Thấp", "Trung bình", "Cao", "Nghiêm trọng")},
        {"field_name": "Trạng thái", "type": SEL, "property": sel("Đang mở", "Đã xử lý")},
        {"field_name": "Ngày phát sinh", "type": DATE, "property": date()},
        {"field_name": "Ngày xử lý", "type": DATE, "property": date()},
    ]),
]

# (bảng nguồn, tên field, bảng đích) — luôn type 21 để có field ngược
LINKS: list[tuple[str, str, str]] = [
    ("NS-01_Nhân sự", "Phòng ban", "PB-01_Phòng ban"),
    ("DA-01_Dự án", "PM phụ trách", "NS-01_Nhân sự"),
    ("DA-01_Dự án", "Phòng ban chủ trì", "PB-01_Phòng ban"),
    ("DAS-01_Sprint-Dự án", "Dự án", "DA-01_Dự án"),
    ("DAS-01_Sprint-Dự án", "Sprint", "SPR-01_Sprint"),
    ("EPIC-01_Hạng mục", "Dự án", "DA-01_Dự án"),
    ("TASK-01_Công việc", "Dự án", "DA-01_Dự án"),
    ("TASK-01_Công việc", "Sprint-Dự án", "DAS-01_Sprint-Dự án"),
    ("TASK-01_Công việc", "Hạng mục", "EPIC-01_Hạng mục"),
    ("TASK-01_Công việc", "Người thực hiện", "NS-01_Nhân sự"),
    ("LOG-01_Nhật ký giờ", "Task", "TASK-01_Công việc"),
    ("LOG-01_Nhật ký giờ", "Người", "NS-01_Nhân sự"),
    ("SNAP-01_Snapshot tiến độ", "Sprint-Dự án", "DAS-01_Sprint-Dự án"),
    ("BLOCK-01_Vướng mắc", "Task", "TASK-01_Công việc"),
    ("BLOCK-01_Vướng mắc", "Dự án", "DA-01_Dự án"),
    ("BLOCK-01_Vướng mắc", "Người chịu trách nhiệm", "NS-01_Nhân sự"),
]

# Formula cùng bảng. #[x] = field_id của cột x trong CHÍNH bảng đó.
# Các cột phụ "... Đã xong" tồn tại chỉ để Rollup SUM được — Rollup của Lark
# không cộng có điều kiện, nên phải ép điều kiện xuống từng dòng trước.
FORMULAS_A: list[tuple[str, str, str, str]] = [
    ("SPR-01_Sprint", "Số ngày sprint",
     'MAX(1,DATEDIF(#[Ngày bắt đầu],#[Ngày kết thúc],"D"))', "0"),
    ("SPR-01_Sprint", "% Thời gian đã trôi",
     'ROUND(MAX(0,MIN(1,DATEDIF(#[Ngày bắt đầu],TODAY(),"D")'
     '/MAX(1,DATEDIF(#[Ngày bắt đầu],#[Ngày kết thúc],"D"))))*100,1)', "0.0"),

    ("TASK-01_Công việc", "Trọng số số",
     'SWITCH(#[Trọng số],"1 Rất nhỏ",1,"2 Nhỏ",2,"3 Vừa",3,"4 Lớn",5,"5 Rất lớn",8,1)', "0"),
    ("TASK-01_Công việc", "SP Đã xong",
     'IF(#[Trạng thái]="Done",#[Story Point],0)', "0"),
    ("TASK-01_Công việc", "Task Đã xong",
     'IF(#[Trạng thái]="Done",1,0)', "0"),
    ("TASK-01_Công việc", "Là task hoạt động",
     'IF(#[Trạng thái]="Huỷ",0,1)', "0"),
    # cho phép công một phần — bắt buộc với R&D, việc chạy nhiều sprint mới xong
    ("TASK-01_Công việc", "Trọng số Đạt",
     'ROUND(#[Trọng số số]*IF(#[Trạng thái]="Done",1,'
     'MAX(0,MIN(100,#[% Tự khai]))/100),2)', "0.00"),
    ("TASK-01_Công việc", "Số ngày trễ",
     'IFERROR(IF(#[Trạng thái]="Done",0,'
     'MAX(0,DATEDIF(#[Ngày cam kết],TODAY(),"D"))),0)', "0"),
]

# ════════════════════════════════════════════════════════════
# PHA C — formula % (chỉ chạy được sau khi rollup đã tồn tại)
# ════════════════════════════════════════════════════════════
FORMULAS_C: list[tuple[str, str, str, str]] = [
    ("DAS-01_Sprint-Dự án", "% theo SP",
     'IF(#[SP Cam kết]=0,0,ROUND(#[SP Đã xong]/#[SP Cam kết]*100,1))', "0.0"),
    ("DAS-01_Sprint-Dự án", "% theo task",
     'IF(#[Task Cam kết]=0,0,ROUND(#[Task Đã xong]/#[Task Cam kết]*100,1))', "0.0"),
    ("DAS-01_Sprint-Dự án", "% theo trọng số",
     'IF(#[Trọng số Cam kết]=0,0,ROUND(#[Trọng số Đạt]/#[Trọng số Cam kết]*100,1))', "0.0"),
    ("DAS-01_Sprint-Dự án", "% giờ tiêu hao",
     'IF(#[Giờ Cam kết]=0,0,ROUND(#[Giờ Thực tế]/#[Giờ Cam kết]*100,1))', "0.0"),
    # một con số duy nhất để báo cáo, chọn theo loại dự án
    ("DAS-01_Sprint-Dự án", "% Chính",
     'SWITCH(#[Chỉ số chính],"Story Point",#[% theo SP],"Số task",#[% theo task],'
     '"Trọng số",#[% theo trọng số],"Giờ",#[% giờ tiêu hao],#[% theo task])', "0.0"),
    ("DAS-01_Sprint-Dự án", "Hiệu suất",
     'IF(#[% giờ tiêu hao]=0,0,ROUND(#[% Chính]/#[% giờ tiêu hao],2))', "0.00"),
    ("DAS-01_Sprint-Dự án", "Nhịp tiêu hao",
     'IF(#[% Thời gian đã trôi]=0,1,ROUND(#[% Chính]/#[% Thời gian đã trôi],2))', "0.00"),
    # chặn ngưỡng 20%: đầu sprint nhịp chia cho số rất nhỏ nên vô nghĩa —
    # ngày 1 xong 0% sẽ ra nhịp 0 và báo đỏ oan cho cả 3 dự án
    ("DAS-01_Sprint-Dự án", "Sức khoẻ",
     'IF(#[% Thời gian đã trôi]<20,"⚪ Chưa đủ dữ liệu",'
     'IF(#[Nhịp tiêu hao]>=0.95,"🟢 Đúng tiến độ",'
     'IF(#[Nhịp tiêu hao]>=0.75,"🟡 Cần chú ý","🔴 Nguy cơ trượt")))', ""),
    # chỉ tính được nhờ có cam kết đóng băng; >20% là sprint bị nhồi việc giữa kỳ
    ("DAS-01_Sprint-Dự án", "% Thay đổi phạm vi",
     'IF(#[SP Cam kết]=0,0,ROUND((#[SP Hiện tại]-#[SP Cam kết])/#[SP Cam kết]*100,1))', "0.0"),
    ("DAS-01_Sprint-Dự án", "SP Còn lại",
     'MAX(0,#[SP Cam kết]-#[SP Đã xong])', "0"),

    ("DA-01_Dự án", "% Tiến độ tổng",
     'IF(#[SP toàn dự án]=0,0,ROUND(#[SP xong toàn dự án]/#[SP toàn dự án]*100,1))', "0.0"),

    ("SPR-01_Sprint", "% Sprint theo SP",
     'IF(#[SP Cam kết toàn CT]=0,0,'
     'ROUND(#[SP Đã xong toàn CT]/#[SP Cam kết toàn CT]*100,1))', "0.0"),
    # KHÔNG gộp story point của IT với số task của Booking thành 1 con số:
    # bình quân đơn giản của % Chính là chỉ số trung lập duy nhất hợp lệ.
    ("SPR-01_Sprint", "% Sprint (trung lập)",
     'ROUND(#[BQ % Chính],1)', "0.0"),
]

# Rollup/Lookup phải tạo tay: (bảng, tên field, nguồn, cột nguồn, hàm)
ROLLUPS: list[tuple[str, str, str, str, str]] = [
    ("DAS-01_Sprint-Dự án", "SP Hiện tại", "TASK-01_Công việc", "Story Point", "Sum"),
    ("DAS-01_Sprint-Dự án", "SP Đã xong", "TASK-01_Công việc", "SP Đã xong", "Sum"),
    ("DAS-01_Sprint-Dự án", "Task Hiện tại", "TASK-01_Công việc", "Là task hoạt động", "Sum"),
    ("DAS-01_Sprint-Dự án", "Task Đã xong", "TASK-01_Công việc", "Task Đã xong", "Sum"),
    ("DAS-01_Sprint-Dự án", "Trọng số Hiện tại", "TASK-01_Công việc", "Trọng số số", "Sum"),
    ("DAS-01_Sprint-Dự án", "Trọng số Đạt", "TASK-01_Công việc", "Trọng số Đạt", "Sum"),
    ("DAS-01_Sprint-Dự án", "Giờ Thực tế", "TASK-01_Công việc", "Giờ Thực tế", "Sum"),
    ("DAS-01_Sprint-Dự án", "% Thời gian đã trôi", "SPR-01_Sprint", "% Thời gian đã trôi", "Lookup"),
    ("DAS-01_Sprint-Dự án", "Chỉ số chính", "DA-01_Dự án", "Chỉ số chính", "Lookup"),
    # để view chính lọc "Trạng thái sprint = Đang chạy" thay vì lọc cứng mã
    # sprint — không có cột này thì mỗi 2 tuần phải sửa filter tay
    ("DAS-01_Sprint-Dự án", "Trạng thái sprint", "SPR-01_Sprint", "Trạng thái", "Lookup"),
    ("TASK-01_Công việc", "Giờ Thực tế", "LOG-01_Nhật ký giờ", "Số giờ", "Sum"),
    ("DA-01_Dự án", "SP toàn dự án", "TASK-01_Công việc", "Story Point", "Sum"),
    ("DA-01_Dự án", "SP xong toàn dự án", "TASK-01_Công việc", "SP Đã xong", "Sum"),
    ("SPR-01_Sprint", "SP Cam kết toàn CT", "DAS-01_Sprint-Dự án", "SP Cam kết", "Sum"),
    ("SPR-01_Sprint", "SP Đã xong toàn CT", "DAS-01_Sprint-Dự án", "SP Đã xong", "Sum"),
    ("SPR-01_Sprint", "BQ % Chính", "DAS-01_Sprint-Dự án", "% Chính", "Average"),
]


# ════════════════════════════════════════════════════════════


class Builder:
    def __init__(self, client: LarkClient, token: str):
        self.c = client
        self.tok = token
        self.tables: dict[str, str] = {}

    def load_tables(self):
        self.tables = {t["name"]: t["table_id"] for t in self.c.list_tables(self.tok)}

    def fields(self, table: str) -> dict[str, str]:
        tid = self.tables[table]
        return {f["field_name"]: f["field_id"] for f in self.c.list_fields(self.tok, tid)}

    def resolve(self, table: str, expr: str) -> str:
        """Đổi #[Tên cột] → field_id trần. Tên cột phải tồn tại sẵn.

        Marker là #[...] chứ không phải F(...): "F(" khớp luôn vào chữ F cuối
        của DATEDIF( / IF( và cắt sai tên cột.
        """
        ids = self.fields(table)

        tid = self.tables[table]

        def sub(m):
            name = m.group(1)
            if name not in ids:
                raise KeyError(f"[{table}] chưa có cột '{name}' — cần tạo trước")
            return f"bitable::$table[{tid}].$field[{ids[name]}]"

        return re.sub(r"#\[([^\[\]]+)\]", sub, expr)

    def add_formula(self, table: str, name: str, expr: str, fmt: str) -> str:
        ids = self.fields(table)
        if name in ids:
            return f"⏭  {table} · {name} (đã có)"
        prop = {"formula_expression": self.resolve(table, expr)}
        if fmt:
            prop["formatter"] = fmt
        self.c.create_field(self.tok, self.tables[table],
                            {"field_name": name, "type": FORMULA, "property": prop})
        return f"✅ {table} · {name}"


def get_client_token(argv) -> tuple[LarkClient, str]:
    c = LarkClient()
    if "--into" in argv:
        return c, argv[argv.index("--into") + 1]
    if STATE.exists():
        return c, json.loads(STATE.read_text())["app_token"]
    raise SystemExit("Chưa có Base. Chạy pha A trước, hoặc truyền --into TOKEN.")


def phase_a(argv):
    c = LarkClient()
    if "--into" in argv:
        tok = argv[argv.index("--into") + 1]
        print(f"→ Dựng vào Base có sẵn: {tok}")
    else:
        tok = c.create_base(BASE_NAME)["app"]["app_token"]
        print(f"→ Đã tạo Base mới: {BASE_NAME}\n  app_token = {tok}")
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({"app_token": tok, "name": BASE_NAME},
                                ensure_ascii=False, indent=2))

    b = Builder(c, tok)
    b.load_tables()

    print("\n── Bảng ──")
    # Tạo bảng chỉ với cột chính rồi thêm từng cột: nếu một cột bị API từ chối
    # thì chỉ mất cột đó, không vỡ cả bảng, và log chỉ đúng cột lỗi.
    for name, flds in TABLES:
        if name not in b.tables:
            r = c.create_table(tok, name, [flds[0]])
            b.tables[name] = r["table_id"]
            print(f"✅ {name}")
        have = b.fields(name)
        for f in flds[1:]:
            if f["field_name"] in have:
                continue
            try:
                c.create_field(tok, b.tables[name], f)
                print(f"   ✅ {f['field_name']}")
            except LarkError as e:
                print(f"   ❌ {f['field_name']} (type={f['type']}): [{e.code}] {e.msg}")

    print("\n── Link hai chiều ──")
    for src, fname, dst in LINKS:
        if fname in b.fields(src):
            print(f"⏭  {src} · {fname}")
            continue
        try:
            c.create_field(tok, b.tables[src], {
                "field_name": fname, "type": LINK2,
                "property": {"table_id": b.tables[dst]}})
            print(f"✅ {src} · {fname} → {dst}")
        except LarkError as e:
            print(f"❌ {src} · {fname}: [{e.code}] {e.msg}")

    print("\n── Formula cùng bảng ──")
    for table, name, expr, fmt in FORMULAS_A:
        try:
            print(b.add_formula(table, name, expr, fmt))
        except (LarkError, KeyError) as e:
            print(f"❌ {table} · {name}: {e}")

    print_rollup_checklist(tok)


def phase_c(argv):
    c, tok = get_client_token(argv)
    b = Builder(c, tok)
    b.load_tables()
    print("── Formula % (pha C) ──")
    missing = []
    for table, name, expr, fmt in FORMULAS_C:
        try:
            print(b.add_formula(table, name, expr, fmt))
        except KeyError as e:
            missing.append(str(e))
            print(f"⏸  {table} · {name}: {e}")
        except LarkError as e:
            print(f"❌ {table} · {name}: [{e.code}] {e.msg}")
    if missing:
        print(f"\n⚠️  {len(missing)} formula chưa tạo được vì thiếu Rollup. "
              "Tạo rollup theo checklist rồi chạy lại `phase c`.")


def print_rollup_checklist(tok: str):
    print("\n" + "=" * 62)
    print("PHẢI LÀM TAY TRÊN UI — Lark API không tạo được Rollup/Lookup")
    print("=" * 62)
    cur = None
    for table, name, src, col, fn in ROLLUPS:
        if table != cur:
            print(f"\n▸ Bảng {table}")
            cur = table
        print(f"   [ ] {name:<22} = {fn:<8} của {src} · {col}")
    print(f"\nBase: https://2sgroupvn.sg.larksuite.com/base/{tok}")
    print("Xong rồi chạy:  python src/build_pmo_base.py c")


def check(argv):
    c, tok = get_client_token(argv)
    b = Builder(c, tok)
    b.load_tables()
    for t in ["SPR-01_Sprint", "DAS-01_Sprint-Dự án", "TASK-01_Công việc"]:
        if t not in b.tables:
            continue
        print(f"\n── {t} ──")
        recs = c.list_records(tok, b.tables[t], limit=10)
        for r in recs:
            f = r["fields"]
            print("  " + json.dumps(
                {k: v for k, v in f.items()
                 if k.startswith(("%", "SP", "Task", "Trọng", "Sức", "Nhịp", "Hiệu", "Số ngày"))},
                ensure_ascii=False))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "a"
    {"a": phase_a, "c": phase_c, "check": check}[cmd](sys.argv)
