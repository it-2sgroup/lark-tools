"""
Bảng ĐIỂM HIỆU SUẤT BOOKING (base SISMO Booking AFF T3) — dạng ĐIỀN THEO DÒNG.
Sếp tự tạo dòng + fill 2 cột: "Nhân viên A" (người) và "Tháng" (Tháng 1..12).
Script kéo số đúng theo (người + tháng) đó, điền vào:
  Tổng MHT | Đã xong | Mã Cấp 1 | Mã Cấp 2 | TỔNG điểm | Chưa gắn cấp
- "Tổng MHT" (tháng) = mã của NV CÓ link đăng đăng trong tháng (mọi luồng).
- "Đã xong" = mã có link đăng VÀ luồng việc = "Xong", đăng trong tháng.
- Điểm = (Cấp1 đã xong)×1 + (Cấp2 đã xong)×2. Tháng = tháng video ĐĂNG THẬT.
- KHÔNG tự tạo/xóa dòng (do Sếp quản lý). Năm mặc định 2026 (data hiện tại).
Chạy:  python3 src/staff_performance.py --dry-run  |  python3 src/staff_performance.py
"""
from __future__ import annotations
import argparse, re
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from lark_client import LarkClient
from pull_official_table import txt, search, BASE, T_WORK, STAGE_FLD
from latest_post_date import first_air_ms, SRC as LINK_SRC, DATE_FLDS   # dùng chung: link đầu tiên Air trong khoảng chiến dịch

T_PERF_NAME = "Điểm hiệu suất Booking"
VN = timezone(timedelta(hours=7))
YEAR = "2026"   # "Tháng" không có năm → mặc định 2026 (data hiện tại đều 2026)

def _fx(f, key):
    v = f.get(key)
    if isinstance(v, dict): v = v.get("value")
    if isinstance(v, list) and v:
        x = v[0]; return (x.get("text") if isinstance(x, dict) else str(x)).strip()
    return ""

def parse_month(s):          # "Tháng 6" -> "2026-06"
    m = re.search(r"(\d{1,2})", s or "")
    return f"{YEAR}-{int(m.group(1)):02d}" if m else None

def build_metrics(c):        # (staff, "YYYY-MM") -> dict số liệu
    ids = [r["record_id"] for r in search(c, T_WORK, ["Mã hợp tác"])]
    FL = ["Cấp chiển dịch", STAGE_FLD, "Người thực hiện"] + LINK_SRC + DATE_FLDS
    M = defaultdict(lambda: {"tong": 0, "dax": 0, "c1": 0, "c2": 0, "nocap": 0})
    for i in range(0, len(ids), 100):
        d = c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{T_WORK}/records/batch_get",
                       json={"record_ids": ids[i:i+100], "field_names": FL})
        for r in d["records"]:
            f = r["fields"]
            u = f.get("Người thực hiện"); nm = u[0].get("name") if isinstance(u, list) and u else ""
            if not nm: continue
            ms = first_air_ms(f)                      # link đầu tiên Air TRONG khoảng chiến dịch (+2 ngày)
            if not ms: continue                       # không có link Air trong khoảng → không tính
            mon = datetime.fromtimestamp(ms / 1000, VN).strftime("%Y-%m")
            g = M[(nm, mon)]; g["tong"] += 1
            if _fx(f, STAGE_FLD) == "Xong":            # ĐÃ XONG = link + luồng Xong
                g["dax"] += 1
                cap = _fx(f, "Cấp chiển dịch")
                if cap == "Cấp 1": g["c1"] += 1
                elif cap == "Cấp 2": g["c2"] += 1
                else: g["nocap"] += 1
    return M

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--dry-run", action="store_true"); a = ap.parse_args()
    c = LarkClient()
    M = build_metrics(c)
    d = c._request("GET", f"/open-apis/bitable/v1/apps/{BASE}/tables", params={"page_size": 100})
    tid = next((t["table_id"] for t in d.get("items", []) if t["name"] == T_PERF_NAME), None)
    if not tid:
        print("Chưa có bảng 'Điểm hiệu suất Booking' — Sếp tạo bảng + cột Nhân viên A/Tháng trước."); return
    rows = search(c, tid, ["Nhân viên A", "Tháng"])
    updates, skipped = [], 0
    print(f"{'Nhân viên':<34}{'Tháng':<9}{'TổngMHT':>8}{'Xong':>6}{'C1':>4}{'C2':>4}{'Điểm':>6}")
    for r in rows:
        f = r["fields"]
        u = f.get("Nhân viên A"); nm = u[0].get("name") if isinstance(u, list) and u else ""
        mon = parse_month(txt(f.get("Tháng")))
        if not nm or not mon:
            skipped += 1; continue                    # dòng chưa fill đủ → bỏ qua
        g = M.get((nm, mon), {"tong": 0, "dax": 0, "c1": 0, "c2": 0, "nocap": 0})
        diem = g["c1"] + 2 * g["c2"]
        print(f"{nm:<34}{mon[5:]+'/'+mon[2:4]:<9}{g['tong']:>8}{g['dax']:>6}{g['c1']:>4}{g['c2']:>4}{diem:>6}")
        updates.append({"record_id": r["record_id"], "fields": {
            "Tổng MHT": g["tong"], "Đã xong": g["dax"], "Mã Cấp 1": g["c1"],
            "Mã Cấp 2": g["c2"], "TỔNG điểm": diem, "Chưa gắn cấp": g["nocap"]}})
    print(f"\n{len(updates)} dòng sẽ điền · {skipped} dòng bỏ qua (chưa fill Nhân viên A/Tháng)")
    if a.dry_run:
        print("(dry-run — không ghi)"); return
    for i in range(0, len(updates), 500):
        c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{tid}/records/batch_update", json={"records": updates[i:i+500]})
    print(f"✓ Đã điền {len(updates)} dòng")

if __name__ == "__main__":
    main()
