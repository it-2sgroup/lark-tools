"""
Bảng ĐIỂM HIỆU SUẤT BOOKING (base SISMO Booking AFF T3) — dạng ĐIỀN THEO DÒNG.
Sếp tự tạo dòng + fill 2 cột: "Nhân viên A" (người) và "Tháng" (Tháng 1..12).
Script kéo số đúng theo (người + tháng) đó, điền phễu công việc:
  Tổng MHT | Đã xong | Đang làm | Thất bại | Mã Cấp 1 | Mã Cấp 2 | TỔNG điểm | Chưa gắn cấp
- Mỗi mã gán 1 tháng: có Air hợp lệ → tháng ngày Air; chưa Air → tháng cột "Tháng".
- "Đã xong" = Air trong khoảng chiến dịch (+2 ngày) VÀ luồng "Xong". Điểm = Cấp1×1 + Cấp2×2 (đã xong).
- "Thất bại" = Kết quả hợp tác = Thất bại. "Đang làm" = Tổng - Đã xong - Thất bại.
- KHÔNG tự tạo/xóa dòng (do Sếp quản lý). Năm mặc định 2026 (data hiện tại).
Chạy:  python3 src/staff_performance.py --dry-run  |  python3 src/staff_performance.py
"""
from __future__ import annotations
import argparse, re
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from lark_client import LarkClient
from pull_official_table import txt, search, BASE, T_WORK, STAGE_FLD
from latest_post_date import first_air_ms, first_air_strict, count_air_strict, SRC as LINK_SRC, DATE_FLDS   # ms = ngày đăng (lenient, cho tháng); strict = cho ĐIỂM (đúng khung, không đệm); count = số video (Cấp 5)

T_PERF_NAME = "Điểm hiệu suất Booking"
T_PERF_ID = "tblFj87ZYBXvh6Ql"   # id cố định — đổi tên bảng (vd thêm tiền tố "3.4.") không hụt
VN = timezone(timedelta(hours=7))
YEAR = "2026"   # "Tháng" không có năm → mặc định 2026 (data hiện tại đều 2026)

def _fx(f, key):
    v = f.get(key)
    if isinstance(v, str): return v.strip()          # single-select trả chuỗi thuần (vd "Thất bại ")
    if isinstance(v, dict): v = v.get("value")
    if isinstance(v, list) and v:
        x = v[0]
        if isinstance(x, dict): return (x.get("text") or x.get("name") or "").strip()
        return str(x).strip()
    return ""

def parse_month(s):          # "Tháng 6" -> "2026-06"
    m = re.search(r"(\d{1,2})", s or "")
    return f"{YEAR}-{int(m.group(1)):02d}" if m else None

def _zero(): return {"tong": 0, "dax": 0, "c1": 0, "c2": 0, "c5": 0, "c5pts": 0, "nocap": 0, "fail": 0}

VID_KHUNG = "Số video (khung)"    # số video khớp ĐÚNG khung [st,en] (do pull tính đủ, gồm cả auto) — nguồn đếm cho điểm

def _num(f, key):                 # đọc trường số
    v = f.get(key)
    if isinstance(v, dict): v = v.get("value")
    if isinstance(v, list) and v: v = v[0]
    try: return float(v)
    except (TypeError, ValueError): return 0

def mht_points(f):                # điểm thưởng của 1 MÃ (đúng luật) — dùng chung cho tổng tháng + cột bảng làm việc
    if _fx(f, "Kết quả hợp tác") == "Thất bại": return 0        # thất bại → 0
    if _fx(f, STAGE_FLD) == "Đã kết thúc": return 0            # đã kết thúc → 0 (như pull không kéo)
    nk = int(_num(f, VID_KHUNG))                               # số video khớp TRONG khung (đủ, gồm auto)
    if nk <= 0: return 0                                        # chưa có video đúng khung → 0
    cap = _fx(f, "Cấp chiển dịch")
    if cap == "Cấp 5": return min(nk, 5)                        # Cấp 5: số video (tối đa 5), KHÔNG cần Xong
    if _fx(f, STAGE_FLD) == "Xong":                            # Cấp 1/2: cần luồng Xong
        return 1 if cap == "Cấp 1" else (2 if cap == "Cấp 2" else 0)
    return 0

POINT_COL = "Điểm thưởng (mã)"    # cột script tự ghi vào BẢNG LÀM VIỆC (mỗi mã 1 điểm thưởng)

def build_metrics(c):        # (staff, "YYYY-MM") -> dict số liệu (đầy đủ phễu công việc)
    ids = [r["record_id"] for r in search(c, T_WORK, ["Mã hợp tác"])]
    FL = ["Cấp chiển dịch", STAGE_FLD, "Người thực hiện", "Kết quả hợp tác", "Tháng", VID_KHUNG] + LINK_SRC + DATE_FLDS
    M = defaultdict(_zero); pts = {}                  # pts: record_id -> điểm thưởng của mã (ghi lên bảng làm việc)
    for i in range(0, len(ids), 100):
        d = c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{T_WORK}/records/batch_get",
                       json={"record_ids": ids[i:i+100], "field_names": FL})
        for r in d["records"]:
            f = r["fields"]
            pts[r["record_id"]] = mht_points(f)       # điểm/mã (kể cả mã chưa gán nhân viên)
            ms = first_air_ms(f)                      # ngày đăng (lenient) → xác định THÁNG + tong
            u = f.get("Người thực hiện"); nm = u[0].get("name") if isinstance(u, list) and u else ""
            if not nm: continue
            if ms:                                    # có ngày đăng → tháng theo ngày đăng
                mon = datetime.fromtimestamp(ms / 1000, VN).strftime("%Y-%m")
            else:                                     # chưa có → tháng theo cột "Tháng" của mã
                mon = parse_month(_fx(f, "Tháng"))
            if not mon: continue                      # không xác định được tháng → bỏ
            g = M[(nm, mon)]; g["tong"] += 1
            if _fx(f, "Kết quả hợp tác") == "Thất bại": g["fail"] += 1; continue    # thất bại → không điểm
            if _fx(f, STAGE_FLD) == "Đã kết thúc": continue                          # đã kết thúc → không điểm
            nk = int(_num(f, VID_KHUNG))              # số video khớp ĐÚNG khung (đủ, gồm auto)
            if nk <= 0: continue                      # chưa có video đúng khung → vào "đang làm"
            cap = _fx(f, "Cấp chiển dịch")
            if cap == "Cấp 5":                            # CẤP 5: số video (tối đa 5) — KHÔNG cần luồng "Xong"
                g["dax"] += 1; g["c5"] += 1; g["c5pts"] += min(nk, 5)
            elif _fx(f, STAGE_FLD) == "Xong":             # CẤP 1/2: có video đúng khung + luồng "Xong"
                g["dax"] += 1
                if cap == "Cấp 1": g["c1"] += 1
                elif cap == "Cấp 2": g["c2"] += 1
                else: g["nocap"] += 1
    return M, pts

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--dry-run", action="store_true"); a = ap.parse_args()
    c = LarkClient()
    M, pts = build_metrics(c)
    # === Ghi cột "Điểm thưởng (mã)" vào BẢNG LÀM VIỆC (script tự tính, khớp 100% bảng điểm) ===
    if not a.dry_run:
        have_w = {x["field_name"] for x in c.list_fields(BASE, T_WORK)}
        if POINT_COL not in have_w:
            c.create_field(BASE, T_WORK, {"field_name": POINT_COL, "type": 2}); print(f"  + cột {POINT_COL} (bảng làm việc)")
        valid = {r["record_id"] for r in search(c, T_WORK, ["Mã hợp tác"])}   # né record bị xóa giữa chừng
        wu = [{"record_id": rid, "fields": {POINT_COL: p}} for rid, p in pts.items() if rid in valid]
        for i in range(0, len(wu), 500):
            c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{T_WORK}/records/batch_update", json={"records": wu[i:i+500]})
        print(f"✓ Ghi '{POINT_COL}' cho {len(wu)} mã (tổng điểm thưởng = {sum(pts.values())})")
    d = c._request("GET", f"/open-apis/bitable/v1/apps/{BASE}/tables", params={"page_size": 100})
    tid = next((t["table_id"] for t in d.get("items", []) if t["table_id"] == T_PERF_ID or T_PERF_NAME in t["name"]), None)
    if not tid:
        print("Chưa có bảng 'Điểm hiệu suất Booking' — Sếp tạo bảng + cột Nhân viên A/Tháng trước."); return
    have = {x["field_name"] for x in c.list_fields(BASE, tid)}   # đảm bảo có cột mới
    for n in ["Đang làm", "Thất bại", "Mã Cấp 5"]:
        if n not in have and not a.dry_run:
            c.create_field(BASE, tid, {"field_name": n, "type": 2}); print(f"  + cột {n}")
    rows = search(c, tid, ["Nhân viên A", "Tháng"])
    updates, skipped = [], 0
    print(f"{'Nhân viên':<32}{'Tháng':<7}{'Tổng':>6}{'Xong':>6}{'Làm':>5}{'Thất bại':>9}{'Điểm':>6}")
    for r in rows:
        f = r["fields"]
        u = f.get("Nhân viên A"); nm = u[0].get("name") if isinstance(u, list) and u else ""
        mon = parse_month(txt(f.get("Tháng")))
        if not nm or not mon:
            skipped += 1; continue                    # dòng chưa fill đủ → bỏ qua
        g = M.get((nm, mon), _zero())
        diem = g["c1"] + 2 * g["c2"] + g["c5pts"]      # Cấp 5: cộng điểm theo số video (đã chặn trần 5)
        danglam = g["tong"] - g["dax"] - g["fail"]     # còn lại = đang làm (chưa xong, chưa thất bại)
        print(f"{nm:<32}{mon[5:]+'/'+mon[2:4]:<7}{g['tong']:>6}{g['dax']:>6}{danglam:>5}{g['fail']:>9}{diem:>6}")
        updates.append({"record_id": r["record_id"], "fields": {
            "Tổng MHT": g["tong"], "Đã xong": g["dax"], "Đang làm": danglam, "Thất bại": g["fail"],
            "Mã Cấp 1": g["c1"], "Mã Cấp 2": g["c2"], "Mã Cấp 5": g["c5"], "TỔNG điểm": diem, "Chưa gắn cấp": g["nocap"]}})
    print(f"\n{len(updates)} dòng sẽ điền · {skipped} dòng bỏ qua (chưa fill Nhân viên A/Tháng)")
    if a.dry_run:
        print("(dry-run — không ghi)"); return
    for i in range(0, len(updates), 500):
        c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{tid}/records/batch_update", json={"records": updates[i:i+500]})
    print(f"✓ Đã điền {len(updates)} dòng")

if __name__ == "__main__":
    main()
