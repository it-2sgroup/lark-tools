"""
Bảng ĐIỂM HIỆU SUẤT BOOKING (base SISMO Booking AFF T3).
Mỗi dòng = nhân viên × tháng. Điểm = MHT Cấp1 ×1 + MHT Cấp2 ×2.
- "Có link đăng" = MHT có link ở BẤT KỲ nguồn nào (Link bài đăng / Link video (API) / 3 cột dán tay).
- "Tháng" = tháng video ĐĂNG THẬT (bóc timestamp từ mã video).
- MHT có link nhưng chiến dịch CHƯA gắn Cấp → 0 điểm (đếm riêng cột "MHT chưa gắn cấp").
Chạy:  python3 src/staff_performance.py --dry-run   |   python3 src/staff_performance.py
"""
from __future__ import annotations
import argparse
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from lark_client import LarkClient
from pull_official_table import txt, search, VID_RE, MANUAL_COLS, BASE, T_WORK

T_PERF_NAME = "Điểm hiệu suất Booking"
PERF_FIELDS = [
    ("Khóa", 1), ("Nhân viên", 1), ("Tháng", 1),
    ("MHT Cấp 1", 2), ("MHT Cấp 2", 2), ("MHT chưa gắn cấp", 2), ("Điểm", 2),
]
VN = timezone(timedelta(hours=7))

def cap_of(f):
    v = f.get("Cấp chiển dịch")
    if isinstance(v, dict): v = v.get("value")
    if isinstance(v, list) and v:
        x = v[0]; return (x.get("text") if isinstance(x, dict) else str(x)).strip()
    return ""

def vid_of(f):  # bóc video_id từ nguồn link đầu tiên có
    for k in ["Link bài đăng", "Link video (API)"] + MANUAL_COLS:
        m = VID_RE.search(txt(f.get(k)))
        if m: return m.group(1)
    return None

def find_or_create_table(c, name):
    d = c._request("GET", f"/open-apis/bitable/v1/apps/{BASE}/tables", params={"page_size": 100})
    for t in d.get("items", []):
        if t["name"] == name: return t["table_id"]
    d = c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables",
                   json={"table": {"name": name, "fields": [{"field_name": n, "type": t} for n, t in PERF_FIELDS]}})
    print(f"  + tạo bảng {name}"); return d["table_id"]

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--dry-run", action="store_true"); a = ap.parse_args()
    c = LarkClient()
    ids = [r["record_id"] for r in search(c, T_WORK, ["Mã hợp tác"])]
    FL = ["Cấp chiển dịch", "Người thực hiện", "Link bài đăng", "Link video (API)"] + MANUAL_COLS
    # agg[(staff, month)] = [c1, c2, nocap]
    agg = defaultdict(lambda: [0, 0, 0])
    cap_check = defaultdict(int)
    for i in range(0, len(ids), 100):
        d = c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{T_WORK}/records/batch_get",
                       json={"record_ids": ids[i:i+100], "field_names": FL})
        for r in d["records"]:
            f = r["fields"]; cap = cap_of(f); cap_check[cap or "(trống)"] += 1
            vid = vid_of(f)
            if not vid: continue                      # chỉ tính MHT CÓ link đăng
            u = f.get("Người thực hiện")
            nm = u[0].get("name") if isinstance(u, list) and u else ""
            if not nm: continue                       # bỏ MHT không gán nhân viên
            mon = datetime.fromtimestamp((int(vid) >> 32), VN).strftime("%Y-%m")
            k = (nm, mon)
            if cap == "Cấp 1": agg[k][0] += 1
            elif cap == "Cấp 2": agg[k][1] += 1
            else: agg[k][2] += 1
    # sanity: tổng cấp phải khớp tổng MHT
    print("Kiểm chứng cấp:", dict(cap_check))
    recs = {}
    for (nm, mon), (c1, c2, nocap) in agg.items():
        key = f"{nm}|{mon}"
        recs[key] = {"Khóa": key, "Nhân viên": nm, "Tháng": mon,
                     "MHT Cấp 1": c1, "MHT Cấp 2": c2, "MHT chưa gắn cấp": nocap, "Điểm": c1 + 2 * c2}
    # tổng điểm/nhân viên để in
    tot = defaultdict(int)
    for v in recs.values(): tot[v["Nhân viên"]] += v["Điểm"]
    print(f"\n{len(recs)} dòng (nhân viên × tháng). Tổng điểm mỗi người:")
    for nm, p in sorted(tot.items(), key=lambda x: -x[1]): print(f"  {p:>6}  {nm}")
    if a.dry_run:
        print("(dry-run — không ghi)"); return

    tid = find_or_create_table(c, T_PERF_NAME)
    ex = {}
    for r in search(c, tid, ["Khóa"]):
        k = txt(r["fields"].get("Khóa"))
        if k: ex[k] = r["record_id"]
    cr, up, dl = [], [], []
    for k, fl in recs.items():
        if k in ex: up.append({"record_id": ex[k], "fields": fl})
        else: cr.append({"fields": fl})
    for k, rid in ex.items():
        if k not in recs: dl.append(rid)
    for i in range(0, len(cr), 500): c.create_records(BASE, tid, cr[i:i+500])
    for i in range(0, len(up), 500): c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{tid}/records/batch_update", json={"records": up[i:i+500]})
    for i in range(0, len(dl), 500): c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{tid}/records/batch_delete", json={"records": dl[i:i+500]})
    print(f"✓ Bảng điểm: {len(recs)} dòng (tạo {len(cr)}/cập nhật {len(up)}/xóa {len(dl)})")

if __name__ == "__main__":
    main()
