"""
Bảng ĐIỂM HIỆU SUẤT BOOKING (base SISMO Booking AFF T3) — dạng MA TRẬN dễ đọc.
Mỗi nhân viên 1 DÒNG · mỗi tháng 1 CỘT điểm · cột TỔNG · cột "Chưa gắn cấp (chờ)".
Điểm = MHT Cấp1 ×1 + MHT Cấp2 ×2. Chỉ tính MHT CÓ link đăng (gộp mọi nguồn).
Tháng = tháng video ĐĂNG THẬT (bóc timestamp từ mã video). MHT chưa gắn cấp → 0 điểm.
Chạy:  python3 src/staff_performance.py --dry-run   |   python3 src/staff_performance.py
"""
from __future__ import annotations
import argparse
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from lark_client import LarkClient
from pull_official_table import txt, search, VID_RE, MANUAL_COLS, BASE, T_WORK

T_PERF_NAME = "Điểm hiệu suất Booking"
VN = timezone(timedelta(hours=7))

def mlabel(mon):  # "2026-04" -> "T4/26"
    y, m = mon.split("-"); return f"T{int(m)}/{y[2:]}"

def cap_of(f):
    v = f.get("Cấp chiển dịch")
    if isinstance(v, dict): v = v.get("value")
    if isinstance(v, list) and v:
        x = v[0]; return (x.get("text") if isinstance(x, dict) else str(x)).strip()
    return ""

def vid_of(f):
    for k in ["Link bài đăng", "Link video (API)"] + MANUAL_COLS:
        m = VID_RE.search(txt(f.get(k)))
        if m: return m.group(1)
    return None

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--dry-run", action="store_true"); a = ap.parse_args()
    c = LarkClient()
    ids = [r["record_id"] for r in search(c, T_WORK, ["Mã hợp tác"])]
    FL = ["Cấp chiển dịch", "Người thực hiện", "Link bài đăng", "Link video (API)"] + MANUAL_COLS
    agg = defaultdict(lambda: [0, 0, 0])   # (staff, month) -> [c1, c2, nocap]
    capchk = defaultdict(int)
    for i in range(0, len(ids), 100):
        d = c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{T_WORK}/records/batch_get",
                       json={"record_ids": ids[i:i+100], "field_names": FL})
        for r in d["records"]:
            f = r["fields"]; cap = cap_of(f); capchk[cap or "(trống)"] += 1
            vid = vid_of(f)
            if not vid: continue
            u = f.get("Người thực hiện"); nm = u[0].get("name") if isinstance(u, list) and u else ""
            if not nm: continue
            mon = datetime.fromtimestamp((int(vid) >> 32), VN).strftime("%Y-%m")
            k = (nm, mon)
            if cap == "Cấp 1": agg[k][0] += 1
            elif cap == "Cấp 2": agg[k][1] += 1
            else: agg[k][2] += 1
    print("Kiểm chứng cấp:", dict(capchk))
    months = sorted({mo for (_, mo) in agg})
    staffs = sorted({nm for (nm, _) in agg})
    # gom theo nhân viên -> hàng ma trận
    rows = {}
    for nm in staffs:
        row = {"Nhân viên": nm}
        tot = nocap = 0
        for mo in months:
            c1, c2, nc = agg.get((nm, mo), [0, 0, 0])
            row[mlabel(mo)] = c1 + 2 * c2; tot += c1 + 2 * c2; nocap += nc
        row["TỔNG"] = tot; row["Chưa gắn cấp (chờ)"] = nocap
        rows[nm] = row
    print(f"\n{'Nhân viên':<34}" + "".join(f"{mlabel(m):>8}" for m in months) + f"{'TỔNG':>8}")
    for nm in sorted(rows, key=lambda n: -rows[n]["TỔNG"]):
        print(f"{nm:<34}" + "".join(f"{rows[nm][mlabel(m)]:>8}" for m in months) + f"{rows[nm]['TỔNG']:>8}")
    if a.dry_run:
        print("(dry-run — không ghi)"); return

    # tạo bảng (nếu chưa có) với cột theo thứ tự đẹp: Nhân viên | các tháng | TỔNG | Chưa gắn cấp
    d = c._request("GET", f"/open-apis/bitable/v1/apps/{BASE}/tables", params={"page_size": 100})
    tid = next((t["table_id"] for t in d.get("items", []) if t["name"] == T_PERF_NAME), None)
    if not tid:
        flds = [{"field_name": "Nhân viên", "type": 1}] + [{"field_name": mlabel(m), "type": 2} for m in months] \
               + [{"field_name": "TỔNG", "type": 2}, {"field_name": "Chưa gắn cấp (chờ)", "type": 2}]
        tid = c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables",
                         json={"table": {"name": T_PERF_NAME, "fields": flds}})["table_id"]
        print(f"  + tạo bảng {T_PERF_NAME}")
    else:  # đảm bảo cột tháng mới tồn tại
        have = {f["field_name"] for f in c.list_fields(BASE, tid)}
        for m in months:
            if mlabel(m) not in have:
                c.create_field(BASE, tid, {"field_name": mlabel(m), "type": 2}); print(f"  + cột {mlabel(m)}")
    # upsert theo Nhân viên
    ex = {txt(r["fields"].get("Nhân viên")): r["record_id"] for r in search(c, tid, ["Nhân viên"])}
    cr, up = [], []
    for nm, fl in rows.items():
        if nm in ex: up.append({"record_id": ex[nm], "fields": fl})
        else: cr.append({"fields": fl})
    dl = [rid for nm, rid in ex.items() if nm not in rows and nm]
    for i in range(0, len(cr), 500): c.create_records(BASE, tid, cr[i:i+500])
    for i in range(0, len(up), 500): c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{tid}/records/batch_update", json={"records": up[i:i+500]})
    for i in range(0, len(dl), 500): c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{tid}/records/batch_delete", json={"records": dl[i:i+500]})
    print(f"✓ Bảng điểm (ma trận): {len(rows)} nhân viên (tạo {len(cr)}/cập nhật {len(up)}/xóa {len(dl)})")

if __name__ == "__main__":
    main()
