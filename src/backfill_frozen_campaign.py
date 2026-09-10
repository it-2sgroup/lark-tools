"""
Backfill 1 LẦN cho các chiến dịch ĐÃ ĐÓNG BĂNG (kết thúc quá 5 ngày) nhưng vừa được
điền lại "mã shop" — pull_official_table.py bình thường sẽ bỏ qua các dòng này ngay
từ luật đóng băng (continue trước khi kịp tra cứu video), nên không bao giờ tự kéo
được lần đầu dù shop đã đúng.

Script này dùng lại (import) đúng các hàm khớp video của pull_official_table.py,
chỉ khác là KHÔNG áp dụng luật đóng băng khi quyết định có tra cứu hay không — nhưng
vẫn ghi "Trạng thái kéo" = đã chốt sau khi xong, để các lần chạy cron bình thường
tiếp theo giữ nguyên số liệu, không ghi đè lại.

Chỉ chạy 1 lần cho mỗi brand cần backfill lịch sử. Không phải cron, không tự động
lặp lại.

Dùng:  python3 src/backfill_frozen_campaign.py --brand DUOCBAOLINH [--dry-run]
"""
from __future__ import annotations
import argparse, time
from collections import defaultdict

from lark_client import LarkClient
from vt_resolve import resolve_url, flush as vt_flush, stat as vt_stat
from pull_official_table import (
    BASE, T_WORK, T_CAMP, T_KOC, NEW_FIELDS, MANUAL_COLS,
    VID_RE, DAY,
    txt, recids, asms, campaign_pid, load_kho, load_shops, fetch_missing, search,
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--brand", required=True)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    now = int(time.time() * 1000)

    by_vid, by_key = load_kho()
    c = LarkClient()

    cmap = {}
    for r in search(c, T_CAMP, ["Chiến Dịch Thực Hiện", "Thương hiệu", "mã shop",
                                 "Thời gian bắt đầu", "Thời gian kết thúc", "Link sản phẩm gắn Video"]):
        f = r["fields"]
        brand = f.get("Thương hiệu")
        if isinstance(brand, list):
            brand = ",".join(brand)
        if str(brand).upper() != a.brand.upper():
            continue
        cmap[r["record_id"]] = {
            "name": txt(f.get("Chiến Dịch Thực Hiện")).strip(),
            "shop": txt(f.get("mã shop")).strip(),
            "start": asms(f.get("Thời gian bắt đầu")),
            "end": asms(f.get("Thời gian kết thúc")),
            "splink": txt(f.get("Link sản phẩm gắn Video")).strip(),
        }
    for ci in cmap.values():
        ci["pid"] = campaign_pid(ci["splink"])

    print(f"Chiến dịch {a.brand}: {len(cmap)} cái, có product_id: {sum(1 for ci in cmap.values() if ci.get('pid'))}/{len(cmap)}")
    for ci in cmap.values():
        print(f"  {ci['name']:45s} shop={ci['shop']!r:22} pid={ci['pid']}")
    if not cmap:
        print("Không có chiến dịch nào khớp brand này — dừng."); return

    kmap = {r["record_id"]: txt(r["fields"].get("Tên kênh")).strip().lstrip("@").lower()
            for r in search(c, T_KOC, ["Tên kênh"])}

    rows = search(c, T_WORK, ["Mã hợp tác", "Chiến dịch thực hiện", "Mã Tiktoker*", "Kết quả hợp tác"] + MANUAL_COLS)
    target_rows = [r for r in rows if (recids(r["fields"].get("Chiến dịch thực hiện")) or [None])[0] in cmap]
    print(f"Số dòng thuộc {a.brand}: {len(target_rows)}")

    # Pre-fetch: link tay ngoài kho -> gọi API theo mã video -> thêm vào kho (giống pull_official_table.py)
    shops = load_shops()
    need = defaultdict(dict)
    for r in target_rows:
        f = r["fields"]
        if txt(f.get("Kết quả hợp tác")).strip() == "Thất bại":
            continue
        ci = cmap.get((recids(f.get("Chiến dịch thực hiện")) or [None])[0], {})
        sh = shops.get(ci.get("shop", ""))
        if not sh:
            continue
        for col in MANUAL_COLS:
            full = resolve_url(txt(f.get(col)))
            mm = VID_RE.search(full) if full else None
            if mm and str(mm.group(1)) not in by_vid:
                import re
                hm = re.search(r"@([\w.\-]+)/video", full)
                need[sh["id"]][str(mm.group(1))] = (hm.group(1).lower() if hm else "")
    ttof = {sh["id"]: tt for tt, sh in shops.items()}
    nameof = {sh["id"]: sh["name"] for tt, sh in shops.items()}
    fetched = 0
    for uuid, vh in need.items():
        for res in fetch_missing(uuid, list(vh.keys())):
            if res.get("ok"):
                vid = str(res["vid"])
                by_vid[vid] = {"vid": vid, "shop": ttof.get(uuid, ""), "sname": nameof.get(uuid, ""),
                               "handle": vh.get(vid, ""), "views": res.get("views", 0), "gmv": res.get("gmv", 0),
                               "units": res.get("units", 0), "post_ms": (int(vid) >> 32) * 1000,
                               "pids": set(str(x) for x in res.get("products", []))}
                fetched += 1
    if need:
        print(f"Pre-fetch link tay ngoài kho: gọi API lấy thêm {fetched} video")

    updates = []
    stat = defaultdict(int)
    for r in target_rows:
        f = r["fields"]
        mht = txt(f.get("Mã hợp tác"))
        if txt(f.get("Kết quả hợp tác")).strip() == "Thất bại":
            stat["bỏ qua (thất bại — đã có trạng thái)"] += 1
            continue
        ci = cmap.get((recids(f.get("Chiến dịch thực hiện")) or [None])[0], {})
        handle = kmap.get((recids(f.get("Mã Tiktoker*")) or [None])[0], "")
        shop, st, en, pid = ci.get("shop"), ci.get("start"), ci.get("end"), ci.get("pid")
        if not (shop and handle and st and en):
            stat["bỏ qua (vẫn thiếu shop/KOC/thời gian)"] += 1
            continue

        # --- Link tay (giống pull_official_table.py) ---
        manual, reasons = {}, []
        for i, col in enumerate(MANUAL_COLS, 1):
            s = txt(f.get(col)).strip()
            if not s:
                continue
            full = resolve_url(s)
            mm = VID_RE.search(full) if full else None
            if not mm:
                reasons.append(f"Link {i}: không phải link video"); continue
            vid = str(mm.group(1))
            if vid not in by_vid:
                reasons.append(f"Link {i}: video chưa có trong kho (shop chưa đồng bộ)"); continue
            v = by_vid[vid]
            if not pid:
                reasons.append(f"Link {i}: chiến dịch chưa có link SP để đối chiếu"); continue
            if not (v["post_ms"] and st <= v["post_ms"] <= en + 14 * DAY):
                reasons.append(f"Link {i}: NGOÀI thời gian chiến dịch"); continue
            if pid not in v["pids"]:
                reasons.append(f"Link {i}: SAI sản phẩm"); continue
            manual[vid] = v

        # --- Auto: đúng shop + KOC + SP + thời gian ---
        auto = {}
        if pid:
            for v in by_key.get((shop, handle), []):
                if v["post_ms"] and st <= v["post_ms"] <= en + 14 * DAY and pid in v["pids"]:
                    auto[str(v["vid"])] = v
        vids = {**auto, **manual}

        wrong_prod = any("SAI sản phẩm" in x for x in reasons)
        n = len(vids)
        if not pid:
            label = "🟡 Chiến dịch thiếu link SP"
        elif wrong_prod:
            label = "🔴 SAI sản phẩm — kiểm lại"
        elif n >= 1:
            label = "🟢 Có video (backfill)"
        else:
            label = "⚪ Chưa có video (backfill)"
        stat[label] += 1

        # Luôn khoá lại "Đã chốt" sau backfill để cron bình thường không ghi đè nữa
        flds = {"Trạng thái kéo": "🔒 Đã chốt (kết thúc +5 ngày)",
                "Cảnh báo link tay": (" · ".join(reasons) or None)}
        if vids:
            cand = list(vids.values())
            srt = sorted(cand, key=lambda v: v["views"], reverse=True)

            def mk(v):
                l = f"https://www.tiktok.com/@{v['handle']}/video/{v['vid']}"
                return {"link": l, "text": l}

            flds.update({
                "Link video (API)": mk(srt[0]),
                "Link video 2": mk(srt[1]) if len(srt) > 1 else None,
                "Link video 3": mk(srt[2]) if len(srt) > 2 else None,
                "Số video": len(cand), "View (API)": sum(v["views"] for v in cand),
                "GMV (API)": sum(v["gmv"] for v in cand), "Số bán (API)": sum(v["units"] for v in cand),
                "Ngày đăng (API)": max((v["post_ms"] for v in cand if v["post_ms"]), default=None),
                "Nguồn khớp": "KOC + SP + thời gian" + (" + link tay" if manual else "") + " (backfill 1 lần)",
            })
        updates.append({"record_id": r["record_id"], "fields": flds})

    print(f"\nKết quả: {dict(stat)}")
    print(f"Sẽ ghi: {len(updates)} dòng")
    if a.dry_run:
        print("(dry-run — không ghi)")
        vt_flush()
        return

    for i in range(0, len(updates), 500):
        c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{T_WORK}/records/batch_update",
                    json={"records": updates[i:i + 500]})
    print(f"✓ Ghi xong {len(updates)} dòng.")
    vt_flush()
    print(f"Mở link rút gọn vt.tiktok.com: OK {vt_stat['short_ok']} / lỗi {vt_stat['short_fail']}")


if __name__ == "__main__":
    main()
