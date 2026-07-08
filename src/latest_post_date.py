"""
Điền cột "Ngày đăng gần nhất" vào BẢNG LÀM VIỆC (tblKYBLGaJKUw79w).
- Lấy TẤT CẢ link video từ "List Link bài đăng" (formula) + "Link video (API)".
- Bóc ngày đăng từ mã video (int(vid)>>32), lấy ngày MỚI NHẤT (max) → ghi vào cột DateTime.
- CHỈ cần có link là lấy được (không cần shop đồng bộ, không gọi API TikTok).
Chạy:  python3 src/latest_post_date.py --dry-run  |  python3 src/latest_post_date.py
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone, timedelta
from lark_client import LarkClient
from pull_official_table import txt, search, VID_RE, BASE, T_WORK, MANUAL_COLS

COL = "Ngày đăng gần nhất"
# nguồn link: List Link bài đăng + Link video (API) (Sếp chỉ định) + Link bài đăng thật + dán tay (cho phủ hết)
SRC = ["List Link bài đăng", "Link video (API)", "Link bài đăng"] + MANUAL_COLS
VN = timezone(timedelta(hours=7))

def latest_ms(f):
    ms = 0
    for k in SRC:
        for vid in VID_RE.findall(txt(f.get(k))):
            ms = max(ms, (int(vid) >> 32) * 1000)
    return ms or None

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
            ms = latest_ms(r["fields"])
            if ms: nhave += 1
            updates.append({"record_id": r["record_id"], "fields": {COL: ms}})
    print(f"Tổng dòng: {len(updates)} · có ngày đăng: {nhave}")
    # mẫu vài dòng
    for u in [x for x in updates if x['fields'][COL]][:5]:
        print("  ", datetime.fromtimestamp(u['fields'][COL] / 1000, VN).strftime("%Y-%m-%d %H:%M"))
    if a.dry_run:
        print("(dry-run — không ghi)"); return
    for i in range(0, len(updates), 500):
        c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{T_WORK}/records/batch_update", json={"records": updates[i:i+500]})
    print(f"✓ Đã điền cột '{COL}' cho {nhave} dòng có link")

if __name__ == "__main__":
    main()
