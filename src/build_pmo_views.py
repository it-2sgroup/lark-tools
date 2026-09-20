#!/usr/bin/env python3
"""Tạo bộ view cho Base PMO.

    python build_pmo_views.py          # tạo view
    python build_pmo_views.py clean    # xoá view tên bắt đầu bằng _zz

Năng lực API đã kiểm chứng 08/09/2026 (đừng thử lại):
  - tạo view (grid/kanban): ĐƯỢC
  - property.hidden_fields: ĐƯỢC, nhưng chỉ view type grid
  - property.filter_info: ĐƯỢC. value phải là chuỗi JSON `json.dumps([...])`;
    với single-select phải truyền **option id** (opt...), truyền tên → 1254001
  - isEmpty/isNotEmpty: phải BỎ HẲN key "value" (truyền [] hay "" → 1254001)
  - cột Formula (type 20): KHÔNG filter được qua API (1254012 UnsupportedFieldType)
    → filter theo cột công thức phải đặt tay trên UI
  - property.group_info / sort_info: API nhận 200 nhưng trả property=null,
    tức BỊ BỎ QUA ÂM THẦM → nhóm/sắp xếp phải làm tay trên UI
  - dashboard: KHÔNG có endpoint tạo (POST /dashboards → 404), chỉ list/copy
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from lark_client import LarkClient, LarkError  # noqa: E402

FORMULA = 20

STATE = Path(__file__).parent.parent / "reports" / "pmo_base_state.json"


def eq(field, *names):
    """điều kiện: field là một trong các option"""
    return ("is", field, list(names))


def ne(field, *names):
    return ("isNot", field, list(names))


def gt(field, val):
    return ("isGreater", field, [str(val)])


def empty(field):
    return ("isEmpty", field, [])


def notempty(field):
    return ("isNotEmpty", field, [])


# (bảng, tên view, loại, [điều kiện], [cột ẩn], ghi chú cần làm tay)
VIEWS = [
    ("TASK-01_Công việc", "Kanban sprint hiện tại", "kanban", [], [],
     "Nhóm theo cột 'Trạng thái' (API không đặt được group)"),
    ("TASK-01_Công việc", "Đang làm", "grid",
     [eq("Trạng thái", "Đang làm", "Chờ review")], ["Mô tả", "Sprint gốc"], ""),
    ("TASK-01_Công việc", "Backlog chưa xếp sprint", "grid",
     [empty("Sprint-Dự án")], ["Mô tả", "Ngày xong"], ""),
    ("TASK-01_Công việc", "Quá hạn", "grid",
     [gt("Số ngày trễ", 0)], ["Mô tả"],
     "Sắp xếp giảm dần theo 'Số ngày trễ' (API không đặt được sort)"),  # filter: xem cảnh báo
    ("TASK-01_Công việc", "Việc của tôi", "grid",
     [ne("Trạng thái", "Done", "Huỷ")], ["Mô tả", "Sprint gốc"],
     "Thêm điều kiện 'Người thực hiện = người dùng hiện tại' — API không có giá trị này"),

    ("DAS-01_Sprint-Dự án", "Tiến độ sprint hiện tại", "grid", [], [],
     "Thêm filter 'Trạng thái sprint = Đang chạy' (cột rollup 16, tạo xong mới lọc được)"),
    ("DAS-01_Sprint-Dự án", "Lịch sử theo dự án", "grid", [], ["Ghi chú sprint"],
     "Nhóm theo cột 'Dự án' để xem velocity qua các sprint"),

    ("DA-01_Dự án", "Dự án đang chạy", "grid",
     [eq("Trạng thái", "Đang chạy")], ["Mô tả"], ""),

    ("SPR-01_Sprint", "Sprint đang chạy", "grid",
     [eq("Trạng thái", "Đang chạy")], [], ""),

    ("BLOCK-01_Vướng mắc", "Vướng mắc đang mở", "grid",
     [eq("Trạng thái", "Đang mở")], [], ""),
]


class ViewBuilder:
    def __init__(self):
        self.c = LarkClient()
        self.tok = json.loads(STATE.read_text())["app_token"]
        self.tables = {t["name"]: t["table_id"] for t in self.c.list_tables(self.tok)}
        self._f: dict[str, dict] = {}

    def flds(self, table):
        if table not in self._f:
            self._f[table] = {f["field_name"]: f
                              for f in self.c.list_fields(self.tok, self.tables[table])}
        return self._f[table]

    def views(self, table):
        r = self.c._request(
            "GET", f"/open-apis/bitable/v1/apps/{self.tok}/tables/{self.tables[table]}/views")
        return {v["view_name"]: v["view_id"] for v in r.get("items", [])}

    def cond(self, table, c):
        """Đổi (op, tên cột, [giá trị]) → điều kiện API.

        Single-select phải dùng option id; truyền tên sẽ bị từ chối 1254001.
        Cột Formula (20) API không filter được → trả None để bỏ qua.
        """
        op, name, vals = c
        f = self.flds(table)[name]
        if f["type"] == FORMULA:
            return None
        # isEmpty/isNotEmpty phải KHÔNG có key "value"
        if op in ("isEmpty", "isNotEmpty"):
            return {"field_id": f["field_id"], "operator": op}
        out = vals
        if f["type"] in (3, 4) and vals:
            opts = {o["name"]: o["id"] for o in f["property"]["options"]}
            missing = [v for v in vals if v not in opts]
            if missing:
                raise KeyError(f"[{table}·{name}] không có option {missing}")
            out = [opts[v] for v in vals]
        return {"field_id": f["field_id"], "operator": op, "value": json.dumps(out)}

    def build(self):
        todo = []
        for table, vname, vtype, conds, hide, note in VIEWS:
            existing = self.views(table)
            if vname in existing:
                vid = existing[vname]
                print(f"⏭  {table} · {vname} (đã có)")
            else:
                r = self.c._request(
                    "POST",
                    f"/open-apis/bitable/v1/apps/{self.tok}/tables/{self.tables[table]}/views",
                    json={"view_name": vname, "view_type": vtype})
                vid = r["view"]["view_id"]
                print(f"✅ {table} · {vname} ({vtype})")

            prop = {}
            if conds:
                built = [self.cond(table, c) for c in conds]
                dropped = [c[1] for c, b in zip(conds, built) if b is None]
                if dropped:
                    todo.append(f"{table} · {vname}: đặt tay filter theo cột công thức "
                                f"{', '.join(dropped)} (API không filter được type Formula)")
                built = [b for b in built if b]
                if built:
                    prop["filter_info"] = {"conjunction": "and", "conditions": built}
            # hidden_fields chỉ hợp lệ với grid
            if hide and vtype == "grid":
                f = self.flds(table)
                prop["hidden_fields"] = [f[h]["field_id"] for h in hide if h in f]
            if prop:
                try:
                    self.c._request(
                        "PATCH",
                        f"/open-apis/bitable/v1/apps/{self.tok}/tables/"
                        f"{self.tables[table]}/views/{vid}",
                        json={"property": prop})
                    print(f"   ⚙  filter/ẩn cột: {', '.join(prop)}")
                except LarkError as e:
                    print(f"   ❌ property: [{e.code}] {e.msg}")
            if note:
                todo.append(f"{table} · {vname}: {note}")

        if todo:
            print("\n" + "=" * 62)
            print("CÒN PHẢI CHỈNH TAY TRÊN UI (API không đặt được)")
            print("=" * 62)
            for t in todo:
                print(f"  [ ] {t}")
        print(f"\nBase: https://2sgroupvn.sg.larksuite.com/base/{self.tok}")

    def clean(self):
        for table in self.tables:
            for name, vid in self.views(table).items():
                if name.startswith("_zz"):
                    self.c._request(
                        "DELETE",
                        f"/open-apis/bitable/v1/apps/{self.tok}/tables/"
                        f"{self.tables[table]}/views/{vid}")
                    print(f"🗑  {table} · {name}")


if __name__ == "__main__":
    b = ViewBuilder()
    (b.clean if len(sys.argv) > 1 and sys.argv[1] == "clean" else b.build)()
