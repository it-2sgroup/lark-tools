"""
Dashboard Chất lượng Lead — SISMO Agency.

Đọc toàn bộ bảng "DATA Khách hàng TT" -> tính các chỉ số chất lượng + phân loại
-> tạo/làm mới bảng "📊 DASHBOARD Chất lượng Lead" trong cùng Base.

Dùng:
  python3 src/lead_dashboard.py --dry-run     # chỉ in ra các dòng sẽ ghi
  python3 src/lead_dashboard.py --apply        # tạo bảng + ghi dữ liệu (xoá data cũ nếu bảng đã có)
"""
from __future__ import annotations

import argparse
import os
import re
from collections import Counter, defaultdict

from lark_client import LarkClient, FieldType, LarkError

APP_TOKEN = os.getenv("LARK_BASE_APP_TOKEN", "VGxuwmLJUiGKQAkwAHtlBAXkggd")
SRC_TABLE = "tblmhY4b0lce7fLH"  # DATA Khách hàng TT
DASH_TABLE_NAME = "📊 DASHBOARD Chất lượng Lead"

# ─────────────────────────── value helpers ───────────────────────────

def to_strs(v):
    if v is None or v == "":
        return []
    if isinstance(v, bool):
        return ["True" if v else "False"]
    if isinstance(v, (int, float)):
        return [str(v)]
    if isinstance(v, str):
        return [v]
    if isinstance(v, dict):
        for k in ("text", "name", "value"):
            if k in v and v[k]:
                return [str(v[k])]
        return [str(v)]
    if isinstance(v, list):
        out = []
        for it in v:
            out.extend(to_strs(it))
        return out
    return [str(v)]


def first(v):
    s = to_strs(v)
    return s[0].strip() if s else ""


def norm(s: str) -> str:
    """Chuẩn hoá nhẹ: trim + gộp khoảng trắng."""
    return re.sub(r"\s+", " ", (s or "").strip())


# Gộp các category Ngành Hàng bị trùng do format khác nhau
INDUSTRY_MAP = {
    "khác": "Khác",
    "khác ": "Khác",
    "thời trang - phụ kiện": "Thời trang - phụ kiện",
    "thời_trang_và_phụ_kiện": "Thời trang - phụ kiện",
    "gia dụng - tiện ích nhà cửa": "Gia dụng - tiện ích nhà cửa",
    "đồ_gia_dụng_": "Gia dụng - tiện ích nhà cửa",
    "thực phẩm - đồ uống": "Thực phẩm - đồ uống",
    "làm đẹp": "Làm đẹp",
    "làm_đẹp_(mỹ_phẩm,_chăm_sóc_da,_dụng_cụ_làm_đẹp...)": "Làm đẹp",
    "công nghệ - phụ kiện điện tử": "Công nghệ - điện tử",
    "mẹ bé": "Mẹ & Bé",
    "tpcn": "TPCN",
    "văn phòng phẩm": "Văn phòng phẩm",
    "thể thao": "Thể thao",
    "sách": "Sách",
}

BOOKING_MAP = {
    "đã từng book koc": "Đã từng Book KOC",
    "đã từng booking koc": "Đã từng Book KOC",
    "chưa từng book koc": "Chưa từng Book KOC",
    "khác": "Khác",
}

# Nhóm chất lượng lead: tốt / xấu / trung tính
GOOD_QUALITY = {"đúng tệp", "tiềm năng"}
BAD_QUALITY = {"sai tệp", "không đủ điều kiện"}


def bar(pct: float, width: int = 20) -> str:
    filled = int(round(pct / 100 * width))
    return "█" * filled + "░" * (width - filled)


# ─────────────────────────── tính toán ───────────────────────────

def compute(recs: list[dict]) -> list[dict]:
    total = len(recs)
    rows: list[dict] = []

    def add(section, metric, count=None, pct=None, note="", show_bar=True):
        rows.append({
            "Nhóm": section,
            "Chỉ số": metric,
            "Số lượng": count if count is not None else None,
            "Tỷ lệ %": round(pct, 1) if pct is not None else None,
            "Biểu đồ": bar(pct) if (pct is not None and show_bar) else "",
            "Ghi chú": note,
        })

    # Counters
    quality = Counter()
    status = Counter()
    industry = Counter()
    shoptype = Counter()
    waittime = Counter()
    touch = Counter()
    form = Counter()
    sales = Counter()
    month = Counter()
    booking = Counter()
    closed = 0

    # cross: quality theo form, conversion theo form/sales/month
    q_by_form = defaultdict(Counter)      # form -> quality counter
    conv_by_form = defaultdict(lambda: [0, 0])   # form -> [closed, total]
    conv_by_sales = defaultdict(lambda: [0, 0])
    conv_by_month = defaultdict(lambda: [0, 0])
    q_by_month = defaultdict(Counter)

    for r in recs:
        f = r.get("fields", {})

        q = norm(first(f.get("Phân Loại KH"))).lower()
        st = norm(first(f.get("Trạng thái LEAD")))
        ind_raw = norm(first(f.get("Ngành Hàng"))).lower()
        shop = norm(first(f.get("Phân loại Shop")))
        wt = norm(first(f.get("Thời gian chờ Lead")))
        tc = norm(first(f.get("Luồng chạm (công thức-KO XOÁ)")))
        fm = norm(first(f.get("Biểu mẫu")))
        sl = norm(first(f.get("Tài khoản Sales")))
        mo = norm(first(f.get("tháng lead được tạo")))
        bk = norm(first(f.get("Check KH có Booking không ?"))).lower()
        cl = first(f.get("Chốt hợp đồng")) in ("1", "1.0", "True", "true")

        if q:
            quality[q] += 1
        if st:
            status[st] += 1
        if ind_raw:
            industry[INDUSTRY_MAP.get(ind_raw, norm(first(f.get("Ngành Hàng"))))] += 1
        if shop:
            shoptype[shop] += 1
        if wt:
            waittime[wt] += 1
        if tc:
            touch[tc] += 1
        if fm:
            form[fm] += 1
        if sl:
            sales[sl] += 1
        if mo:
            month[mo] += 1
        if bk:
            booking[BOOKING_MAP.get(bk, norm(first(f.get("Check KH có Booking không ?"))))] += 1
        if cl:
            closed += 1

        if fm and q:
            q_by_form[fm][q] += 1
        if fm:
            conv_by_form[fm][1] += 1
            if cl:
                conv_by_form[fm][0] += 1
        if sl:
            conv_by_sales[sl][1] += 1
            if cl:
                conv_by_sales[sl][0] += 1
        if mo:
            conv_by_month[mo][1] += 1
            if cl:
                conv_by_month[mo][0] += 1
            if q:
                q_by_month[mo][q] += 1

    good = sum(quality[q] for q in quality if q in GOOD_QUALITY)
    bad = sum(quality[q] for q in quality if q in BAD_QUALITY)
    classified = sum(quality.values())

    # ───────── 1. TỔNG QUAN ─────────
    sec = "1. TỔNG QUAN"
    add(sec, "Tổng số Lead", total, 100.0, "Toàn bộ lead đổ về", show_bar=False)
    add(sec, "Lead đã phân loại chất lượng", classified, classified / total * 100,
        f"{total - classified} lead chưa gắn Phân Loại KH")
    add(sec, "Lead CHẤT LƯỢNG (Đúng tệp + Tiềm năng)", good, good / total * 100,
        f"= {good/classified*100:.0f}% trong số đã phân loại" if classified else "")
    add(sec, "Lead KÉM (Sai tệp + Không đủ ĐK)", bad, bad / total * 100,
        "Cần soi lại nguồn MKT kéo về")
    add(sec, "Lead chốt Hợp đồng", closed, closed / total * 100,
        f"Tỷ lệ chốt/tổng = {closed/total*100:.1f}%", )
    if good:
        add(sec, "Tỷ lệ chốt / Lead chất lượng", closed,
            closed / good * 100 if good else 0,
            "Chốt được bao nhiêu % trong lead tốt")

    # ───────── 2. PHÂN LOẠI KHÁCH HÀNG ─────────
    sec = "2. PHÂN LOẠI KHÁCH HÀNG"
    label_q = {
        "đúng tệp": "✅ Đúng tệp",
        "tiềm năng": "🌟 Tiềm năng",
        "không đủ điều kiện": "⚠️ Không đủ điều kiện",
        "sai tệp": "❌ Sai tệp",
        "chưa xác định": "❓ Chưa xác định",
    }
    for q, c in quality.most_common():
        add(sec, label_q.get(q, q), c, c / total * 100)

    # ───────── 3. TRẠNG THÁI LEAD ─────────
    sec = "3. TRẠNG THÁI LEAD"
    for st, c in status.most_common():
        add(sec, st, c, c / total * 100)

    # ───────── 4. CHẤT LƯỢNG XỬ LÝ (tốc độ + luồng) ─────────
    sec = "4. CHẤT LƯỢNG XỬ LÝ"
    order_wt = ["Lead <2H", "1 Ngày", "2 Ngày"]
    for wt in order_wt:
        if wt in waittime:
            c = waittime[wt]
            note = "⚡ Nhanh - tốt" if wt == "Lead <2H" else ("🐌 Chậm" if wt == "2 Ngày" else "")
            add(sec, f"Thời gian chờ: {wt}", c, c / total * 100, note)
    for tc, c in touch.most_common():
        add(sec, f"Luồng chạm: {tc}", c, c / total * 100)

    # ───────── 5. NGÀNH HÀNG ─────────
    sec = "5. NGÀNH HÀNG KHÁCH HÀNG"
    for ind, c in industry.most_common(10):
        add(sec, ind, c, c / total * 100)

    # ───────── 6. PHÂN LOẠI SHOP ─────────
    sec = "6. PHÂN LOẠI SHOP"
    for s, c in shoptype.most_common():
        add(sec, s, c, c / total * 100)
    for b, c in booking.most_common():
        add(sec, f"Booking KOC: {b}", c, c / total * 100)

    # ───────── 7. CHẤT LƯỢNG THEO NGUỒN MKT (Biểu mẫu) ─────────
    sec = "7. CHẤT LƯỢNG THEO NGUỒN MKT"
    for fm, c in form.most_common():
        qc = q_by_form[fm]
        fclass = sum(qc.values())
        fgood = sum(qc[q] for q in qc if q in GOOD_QUALITY)
        conv = conv_by_form[fm]
        good_pct = (fgood / fclass * 100) if fclass else 0
        conv_pct = (conv[0] / conv[1] * 100) if conv[1] else 0
        note = f"%tốt {good_pct:.0f}% | chốt {conv[0]}/{conv[1]} ({conv_pct:.1f}%)"
        add(sec, f"Form: {fm}", c, c / total * 100, note)

    # ───────── 8. CHẤT LƯỢNG THEO SALES ─────────
    sec = "8. THEO SALES PHỤ TRÁCH"
    for sl, c in sales.most_common():
        conv = conv_by_sales[sl]
        conv_pct = (conv[0] / conv[1] * 100) if conv[1] else 0
        add(sec, sl, c, c / total * 100, f"chốt {conv[0]} ({conv_pct:.1f}%)")

    # ───────── 9. THEO THÁNG ─────────
    sec = "9. LEAD THEO THÁNG"
    for mo in sorted(month.keys()):
        c = month[mo]
        qc = q_by_month[mo]
        mclass = sum(qc.values())
        mgood = sum(qc[q] for q in qc if q in GOOD_QUALITY)
        conv = conv_by_month[mo]
        good_pct = (mgood / mclass * 100) if mclass else 0
        conv_pct = (conv[0] / conv[1] * 100) if conv[1] else 0
        add(sec, f"Tháng {mo}", c, c / total * 100,
            f"%tốt {good_pct:.0f}% | chốt {conv[0]} ({conv_pct:.1f}%)")

    return rows


# ─────────────────────────── ghi bảng ───────────────────────────

DASH_FIELDS = [
    {"field_name": "Chỉ số", "type": FieldType.TEXT},
    {"field_name": "Nhóm", "type": FieldType.TEXT},
    {"field_name": "Số lượng", "type": FieldType.NUMBER},
    {"field_name": "Tỷ lệ %", "type": FieldType.NUMBER},
    {"field_name": "Biểu đồ", "type": FieldType.TEXT},
    {"field_name": "Ghi chú", "type": FieldType.TEXT},
]


def find_table(client, name):
    for t in client.list_tables(APP_TOKEN):
        if t.get("name") == name:
            return t.get("table_id")
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if not args.apply:
        args.dry_run = True

    client = LarkClient()
    print("Đang đọc toàn bộ records nguồn...")
    recs = list(client.iter_records(APP_TOKEN, SRC_TABLE))
    print(f"  → {len(recs)} records\n")

    rows = compute(recs)

    # In preview
    cur = None
    for r in rows:
        if r["Nhóm"] != cur:
            cur = r["Nhóm"]
            print(f"\n=== {cur} ===")
        cnt = r["Số lượng"]
        pct = r["Tỷ lệ %"]
        cnt_s = f"{cnt:>6}" if cnt is not None else "      "
        pct_s = f"{pct:>5.1f}%" if pct is not None else "      "
        print(f"  {cnt_s} {pct_s}  {r['Chỉ số'][:42]:<42} {r['Ghi chú'][:40]}")

    print(f"\nTổng {len(rows)} dòng dashboard.")

    if args.dry_run:
        print("\n[DRY-RUN] Chưa ghi gì. Chạy --apply để tạo bảng.")
        return

    # Tạo / dùng lại bảng
    tid = find_table(client, DASH_TABLE_NAME)
    if tid:
        print(f"\nBảng đã tồn tại ({tid}) — xoá record cũ rồi ghi mới...")
        old = list(client.iter_records(APP_TOKEN, tid))
        # batch delete
        ids = [o["record_id"] for o in old]
        for i in range(0, len(ids), 500):
            batch = ids[i:i+500]
            client._request(
                "POST",
                f"/open-apis/bitable/v1/apps/{APP_TOKEN}/tables/{tid}/records/batch_delete",
                json={"records": batch},
            )
        print(f"  đã xoá {len(ids)} record cũ")
    else:
        print(f"\nTạo bảng mới '{DASH_TABLE_NAME}'...")
        res = client.create_table(APP_TOKEN, DASH_TABLE_NAME, DASH_FIELDS)
        tid = res.get("table_id")
        print(f"  table_id = {tid}")
        # bảng mới tạo có 1 field mặc định "Nhóm" (field đầu) + các field ta khai.
        # Lark có thể thêm field text mặc định; kiểm tra & bỏ qua.

    # build records (bỏ field None)
    payload = []
    for r in rows:
        fields = {}
        for k, v in r.items():
            if v is None or v == "":
                continue
            fields[k] = v
        payload.append({"fields": fields})

    created = 0
    for i in range(0, len(payload), 500):
        batch = payload[i:i+500]
        client.create_records(APP_TOKEN, tid, batch)
        created += len(batch)
    print(f"\n✅ Đã ghi {created} dòng vào '{DASH_TABLE_NAME}' (table_id={tid})")
    print("   Mở Base trong Lark để xem. Chạy lại --apply bất cứ lúc nào để làm mới số liệu.")


if __name__ == "__main__":
    main()
