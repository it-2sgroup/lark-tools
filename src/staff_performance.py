"""
Bảng ĐIỂM HIỆU SUẤT BOOKING (base SISMO Booking AFF T3) — dạng MA TRẬN.
Mỗi nhân viên 1 DÒNG. Cột:
  Tổng MHT | Đã xong | Mã Cấp 1 | Mã Cấp 2 | [Điểm từng tháng] | TỔNG điểm | Chưa gắn cấp
- "ĐÃ XONG" = MHT CÓ link đăng (gộp mọi nguồn) VÀ luồng việc = "Xong".
- Điểm = (Mã Cấp1 đã xong)×1 + (Mã Cấp2 đã xong)×2. Chỉ tính trên mã ĐÃ XONG.
- Tháng = tháng video ĐĂNG THẬT (bóc từ mã video). MHT đã xong nhưng chưa gắn cấp → 0 điểm (đếm riêng).
Chạy:  python3 src/staff_performance.py --dry-run  |  python3 src/staff_performance.py
"""
from __future__ import annotations
import argparse
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from lark_client import LarkClient
from pull_official_table import txt, search, VID_RE, MANUAL_COLS, BASE, T_WORK, STAGE_FLD

T_PERF_NAME = "Điểm hiệu suất Booking"
VN = timezone(timedelta(hours=7))
NGHI_VIEC = ["Thanh Hương", "Kim Ánh", "Kim Huyền", "Anh Đài"]  # NV đã nghỉ — bỏ khỏi bảng, ngưng cập nhật

def mlabel(mon): y, m = mon.split("-"); return f"T{int(m)}/{y[2:]}"

def _fx(f, key):  # đọc formula/stage wrapped {type,value:[{text}]}
    v = f.get(key)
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
    FL = ["Cấp chiển dịch", STAGE_FLD, "Người thực hiện", "Link bài đăng", "Link video (API)"] + MANUAL_COLS
    tong = defaultdict(int)                         # staff -> tổng MHT
    dax = defaultdict(int)                           # staff -> số mã đã xong
    c1 = defaultdict(int); c2 = defaultdict(int); nocap = defaultdict(int)
    mpts = defaultdict(lambda: defaultdict(int))     # staff -> month -> điểm (đã xong)
    capchk = defaultdict(int); stgchk = defaultdict(int)
    for i in range(0, len(ids), 100):
        d = c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{T_WORK}/records/batch_get",
                       json={"record_ids": ids[i:i+100], "field_names": FL})
        for r in d["records"]:
            f = r["fields"]
            u = f.get("Người thực hiện"); nm = u[0].get("name") if isinstance(u, list) and u else ""
            if not nm or any(x in nm for x in NGHI_VIEC): continue   # bỏ NV đã nghỉ
            tong[nm] += 1
            cap = _fx(f, "Cấp chiển dịch"); stage = _fx(f, STAGE_FLD)
            capchk[cap or "(trống)"] += 1; stgchk[stage or "(trống)"] += 1
            vid = vid_of(f)
            if not (vid and stage == "Xong"):        # ĐÃ XONG = có link + luồng Xong
                continue
            dax[nm] += 1
            mon = datetime.fromtimestamp((int(vid) >> 32), VN).strftime("%Y-%m")
            if cap == "Cấp 1": c1[nm] += 1; mpts[nm][mon] += 1
            elif cap == "Cấp 2": c2[nm] += 1; mpts[nm][mon] += 2
            else: nocap[nm] += 1
    print("Kiểm chứng cấp:", dict(capchk)); print("Kiểm chứng luồng:", dict(stgchk))
    months = sorted({mo for st in mpts.values() for mo in st})
    staffs = sorted(tong, key=lambda n: -(c1[n] + 2 * c2[n]))
    rows = {}
    for nm in staffs:
        row = {"Nhân viên": nm, "Tổng MHT": tong[nm], "Đã xong": dax[nm],
               "Mã Cấp 1": c1[nm], "Mã Cấp 2": c2[nm], "Chưa gắn cấp": nocap[nm]}
        for mo in months: row[mlabel(mo)] = mpts[nm].get(mo, 0)
        row["TỔNG điểm"] = c1[nm] + 2 * c2[nm]
        rows[nm] = row
    print(f"\n{'Nhân viên':<32}{'TổngMHT':>8}{'Xong':>6}{'C1':>5}{'C2':>5}{'Điểm':>6}")
    for nm in staffs:
        print(f"{nm:<32}{tong[nm]:>8}{dax[nm]:>6}{c1[nm]:>5}{c2[nm]:>5}{c1[nm]+2*c2[nm]:>6}")
    if a.dry_run:
        print("(dry-run — không ghi)"); return

    d = c._request("GET", f"/open-apis/bitable/v1/apps/{BASE}/tables", params={"page_size": 100})
    tid = next((t["table_id"] for t in d.get("items", []) if t["name"] == T_PERF_NAME), None)
    order = ["Nhân viên", "Tổng MHT", "Đã xong", "Mã Cấp 1", "Mã Cấp 2"] + [mlabel(m) for m in months] + ["TỔNG điểm", "Chưa gắn cấp"]
    types = {"Nhân viên": 1}
    if not tid:
        flds = [{"field_name": n, "type": types.get(n, 2)} for n in order]
        tid = c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables",
                         json={"table": {"name": T_PERF_NAME, "fields": flds}})["table_id"]
        print(f"  + tạo bảng {T_PERF_NAME}")
    else:
        have = {f["field_name"] for f in c.list_fields(BASE, tid)}
        for n in order:
            if n not in have:
                c.create_field(BASE, tid, {"field_name": n, "type": types.get(n, 2)}); print(f"  + cột {n}")
    ex = {txt(r["fields"].get("Nhân viên")): r["record_id"] for r in search(c, tid, ["Nhân viên"])}
    cr, up = [], []
    for nm, fl in rows.items():
        if nm in ex: up.append({"record_id": ex[nm], "fields": fl})
        else: cr.append({"fields": fl})
    dl = [rid for nm, rid in ex.items() if nm not in rows and nm]
    for i in range(0, len(cr), 500): c.create_records(BASE, tid, cr[i:i+500])
    for i in range(0, len(up), 500): c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{tid}/records/batch_update", json={"records": up[i:i+500]})
    for i in range(0, len(dl), 500): c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{tid}/records/batch_delete", json={"records": dl[i:i+500]})
    print(f"✓ Bảng điểm: {len(rows)} nhân viên (tạo {len(cr)}/cập nhật {len(up)}/xóa {len(dl)})")

if __name__ == "__main__":
    main()
