"""
Điền cột "Ngày đăng đầu tiên" vào BẢNG LÀM VIỆC (tblKYBLGaJKUw79w).
- Lấy video ĐẦU TIÊN (ngày SỚM NHẤT) của KOC trong chiến dịch.
- Nguồn link: "Link video (dán tay) 1" + "Link video (API)" + "List Link bài đăng" (+ "Link bài đăng" cho phủ,
  vì List là formula đọc chập chờn — cùng nội dung với Link bài đăng).
- Bóc ngày từ mã video (int(vid)>>32), lấy MIN → ghi cột DateTime. CHỈ cần link, không cần shop đồng bộ.
- first_ms() được staff_performance.py tái dùng để tính điểm theo ĐÚNG thời gian này.
Chạy:  python3 src/latest_post_date.py --dry-run  |  python3 src/latest_post_date.py
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone, timedelta
from lark_client import LarkClient
from pull_official_table import txt, search, VID_RE, BASE, T_WORK

COL = "Ngày đăng đầu tiên"
SRC = ["Link video (dán tay) 1", "Link video (API)", "List Link bài đăng", "Link bài đăng"]
VN = timezone(timedelta(hours=7))

def first_ms(f):                 # ngày đăng video ĐẦU TIÊN (min) từ các nguồn link
    best = None
    for k in SRC:
        for vid in VID_RE.findall(txt(f.get(k))):
            ms = (int(vid) >> 32) * 1000
            if best is None or ms < best: best = ms
    return best

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--dry-run", action="store_true"); a = ap.parse_args()
    c = LarkClient()
    ids = [r["record_id"] for r in search(c, T_WORK, ["Mã hợp tác"])]
    if not a.dry_run:
        have = {x["field_name"] for x in c.list_fields(BASE, T_WORK)}
        if COL not in have:
            c.create_field(BASE, T_WORK, {"field_name": COL, "type": 5}); print(f"  + cột {COL}")
    updates = []; nhave = 0
    for i in range(0, len(ids), 100):
        d = c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{T_WORK}/records/batch_get",
                       json={"record_ids": ids[i:i+100], "field_names": SRC})
        for r in d["records"]:
            ms = first_ms(r["fields"])
            if ms: nhave += 1
            updates.append({"record_id": r["record_id"], "fields": {COL: ms}})
    print(f"Tổng dòng: {len(updates)} · có ngày đăng đầu tiên: {nhave}")
    for u in [x for x in updates if x['fields'][COL]][:5]:
        print("  ", datetime.fromtimestamp(u['fields'][COL] / 1000, VN).strftime("%Y-%m-%d %H:%M"))
    if a.dry_run:
        print("(dry-run — không ghi)"); return
    for i in range(0, len(updates), 500):
        c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{T_WORK}/records/batch_update", json={"records": updates[i:i+500]})
    print(f"✓ Đã điền cột '{COL}' cho {nhave} dòng có link")

if __name__ == "__main__":
    main()
