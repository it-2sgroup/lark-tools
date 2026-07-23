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
from pull_official_table import txt, search, VID_RE, BASE, T_WORK, DAY
from vt_resolve import resolve_vids, flush as vt_flush, stat as vt_stat

COL = "Ngày đăng đầu tiên"
SRC = ["Link video (dán tay) 1", "Link video (dán tay) 2", "Link video (dán tay) 3",
       "Link video (dán tay) 4", "Link video (dán tay) 5",
       "Link video (API)", "List Link bài đăng", "Link bài đăng"]
DATE_FLDS = ["Thời gian bắt đầu chiến dịch", "Thời gian kết thúc"]
BUFFER = 2 * DAY                 # cho trễ 1-2 ngày sau khi chiến dịch kết thúc
VN = timezone(timedelta(hours=7))

def _date(f, k):
    v = f.get(k)
    if isinstance(v, dict): v = v.get("value")
    if isinstance(v, list) and v:
        try: return int(v[0])
        except (TypeError, ValueError): return None
    return None

def first_air_ms(f):             # ngày Air link ĐẦU TIÊN thỏa TRONG khoảng chiến dịch (+2 ngày)
    post = [(int(vid) >> 32) * 1000 for k in SRC for vid in resolve_vids(txt(f.get(k)))]
    if not post: return None
    st, en = _date(f, DATE_FLDS[0]), _date(f, DATE_FLDS[1])
    if st and en:
        cand = [m for m in post if st <= m <= en + BUFFER]
        return min(cand) if cand else min(post)  # ưu tiên link TRONG khoảng; nếu không có → lấy link sớm nhất (data đồng nhất, gồm CD đã kết thúc)
    return min(post)             # chiến dịch thiếu ngày → tạm lấy link sớm nhất

def first_air_strict(f):         # CHO ĐIỂM: video đăng TRONG khung chiến dịch [st, en] — KHÔNG đệm, KHÔNG fallback
    post = [(int(vid) >> 32) * 1000 for k in SRC for vid in resolve_vids(txt(f.get(k)))]
    if not post: return None
    st, en = _date(f, DATE_FLDS[0]), _date(f, DATE_FLDS[1])
    if not (st and en): return None            # thiếu ngày CD → không đủ căn cứ tính điểm
    cand = [m for m in post if st <= m <= en]   # đúng khung, KHÔNG cộng đệm
    return min(cand) if cand else None          # ngoài khung → không tính điểm

def count_air_strict(f):          # SỐ video hợp lệ đăng TRONG [st, en] (không đệm) — cho điểm Cấp 5
    st, en = _date(f, DATE_FLDS[0]), _date(f, DATE_FLDS[1])
    if not (st and en): return 0
    vids = set()
    for k in SRC:
        vids.update(resolve_vids(txt(f.get(k))))
    return sum(1 for v in vids if st <= (int(v) >> 32) * 1000 <= en)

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
                       json={"record_ids": ids[i:i+100], "field_names": SRC + DATE_FLDS})
        for r in d["records"]:
            ms = first_air_ms(r["fields"])
            if ms: nhave += 1
            updates.append({"record_id": r["record_id"], "fields": {COL: ms}})
    print(f"Tổng dòng: {len(updates)} · có ngày đăng đầu tiên: {nhave}")
    for u in [x for x in updates if x['fields'][COL]][:5]:
        print("  ", datetime.fromtimestamp(u['fields'][COL] / 1000, VN).strftime("%Y-%m-%d %H:%M"))
    if a.dry_run:
        print("(dry-run — không ghi)"); return
    for i in range(0, len(updates), 500):
        c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{T_WORK}/records/batch_update", json={"records": updates[i:i+500]})
    vt_flush()
    print(f"✓ Đã điền cột '{COL}' cho {nhave} dòng có link · mở short link: OK {vt_stat['short_ok']}/lỗi {vt_stat['short_fail']}")

if __name__ == "__main__":
    main()
