"""Đọc toàn bộ bảng DATA Khách hàng TT và in phân bố các cột phân loại/chất lượng.
Chỉ để khám phá data trước khi dựng dashboard."""
from __future__ import annotations

import os
from collections import Counter
from lark_client import LarkClient

APP_TOKEN = os.getenv("LARK_BASE_APP_TOKEN", "VGxuwmLJUiGKQAkwAHtlBAXkggd")
TABLE = "tblmhY4b0lce7fLH"  # DATA Khách hàng TT

# Cột quan tâm cho dashboard chất lượng + phân loại lead
DIM_FIELDS = [
    "Phân Loại KH",
    "Ngành Hàng",
    "Phân loại Shop",
    "Trạng thái LEAD",
    "Trạng thái gọi điện",
    "Thời gian chờ Lead",
    "Check KH có Booking không ?",
    "Chiến dịch",
    "Biểu mẫu",
    "Luồng chạm (công thức-KO XOÁ)",
    "tháng lead được tạo",
    "Chốt hợp đồng",
    "Tài khoản Sales",
    "Chọn Sales phụ trách-KO XOÁ",
    "Đã gửi thông tin Khàng hàng?",
    "Gửi video quy trình khách hàng",
]


def val_to_str(v):
    """Chuẩn hoá value field về list[str]."""
    if v is None or v == "":
        return []
    if isinstance(v, bool):
        return [str(v)]
    if isinstance(v, (int, float)):
        return [str(v)]
    if isinstance(v, str):
        return [v]
    if isinstance(v, dict):
        # person / link / formula object
        for k in ("text", "name", "value"):
            if k in v and v[k]:
                return [str(v[k])]
        return [str(v)]
    if isinstance(v, list):
        out = []
        for it in v:
            out.extend(val_to_str(it))
        return out
    return [str(v)]


def main():
    client = LarkClient()
    print("Đang đọc toàn bộ records...")
    recs = list(client.iter_records(APP_TOKEN, TABLE))
    total = len(recs)
    print(f"Tổng records: {total}\n")

    for fname in DIM_FIELDS:
        counter = Counter()
        empty = 0
        for r in recs:
            fields = r.get("fields", {})
            raw = fields.get(fname)
            vals = val_to_str(raw)
            if not vals:
                empty += 1
                continue
            for v in vals:
                counter[v] += 1
        filled = total - empty
        print(f"━━━ {fname}  (điền {filled}/{total} = {filled/total*100:.1f}%, {len(counter)} giá trị) ━━━")
        for v, c in counter.most_common(20):
            vshort = v if len(v) <= 50 else v[:50] + "…"
            print(f"   {c:>5}  ({c/total*100:>5.1f}%)  {vshort}")
        print()


if __name__ == "__main__":
    main()
