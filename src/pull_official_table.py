"""
Puller HYBRID cho BẢNG LÀM VIỆC CHÍNH THỨC (base SISMO Booking AFF T3).
base VaVIbKHhAabKWSs6r92ltKS2g7m · working tblKYBLGaJKUw79w · campaign tblewBkjSJEIKrGB · KOC tblDDCVuikuwfSa1
detail tbl6r2jm6SiRfRW5

Khóa nối đọc gián tiếp qua record_id của DuplexLink:
  Chiến dịch thực hiện -> campaign (mã shop, ngày, Link sản phẩm gắn Video)
  Mã Tiktoker*        -> KOC "Tên kênh" (= handle)
2 nhánh (union, dedup theo video_id):
  (A) TAY : Link bài đăng -> video_id -> kho SISMO
  (B) API : shop + handle + thời gian (+ đúng sản phẩm) -> kho SISMO
Ghi: cột (API) ở working (số tổng) + bảng chi tiết (mỗi video 1 dòng).

Chạy:  python3 src/pull_official_table.py --dry-run   |   python3 src/pull_official_table.py
"""
from __future__ import annotations
import argparse, json, os, re, subprocess
from collections import defaultdict
import requests
from lark_client import LarkClient, FieldType
from vt_resolve import resolve_url, flush as vt_flush, stat as vt_stat

BASE = "VaVIbKHhAabKWSs6r92ltKS2g7m"
T_WORK = "tblKYBLGaJKUw79w"; T_CAMP = "tblewBkjSJEIKrGB"; T_KOC = "tblDDCVuikuwfSa1"; T_DETAIL = "tbl6r2jm6SiRfRW5"
DAY = 86400000
VID_RE = re.compile(r"/video/(\d{15,25})")
VT_RE = re.compile(r"https?://vt\.tiktok\.com/[A-Za-z0-9_-]+")
PROD_RE = re.compile(r"(?:/(?:view/)?product/|/pdp/)(\d{16,19})")  # /product/{id}, /view/product/{id}, shop.tiktok.com/.../pdp/{id}
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X)"
PG = {"PGHOST": "aws-1-ap-northeast-1.pooler.supabase.com", "PGUSER": "postgres.cnlsipzreupurxptvbxt",
      "PGDATABASE": "postgres", "PGPASSWORD": os.getenv("SISMO_PGPASSWORD", "")}
NEW_FIELDS = [
    ("Link video (API)", FieldType.URL), ("Link video 2", FieldType.URL), ("Link video 3", FieldType.URL),
    ("Số video", FieldType.NUMBER), ("View (API)", FieldType.NUMBER), ("GMV (API)", FieldType.NUMBER),
    ("Số bán (API)", FieldType.NUMBER), ("Ngày đăng (API)", FieldType.DATETIME), ("Nguồn khớp", FieldType.TEXT),
    ("Số video (khung)", FieldType.NUMBER),   # số video khớp ĐÚNG khung [st,en] (không đệm) — dùng tính điểm Cấp 5
]
# 3 cột nhân viên dán tay (input) — hệ thống CHỈ ĐỌC, không ghi/xóa (tránh mất link)
MANUAL_COLS = ["Link video (dán tay) 1", "Link video (dán tay) 2", "Link video (dán tay) 3",
               "Link video (dán tay) 4", "Link video (dán tay) 5"]
# Bảng "toàn bộ video chiến dịch (KOC)" — mỗi video 1 dòng, gom theo chiến dịch, KHÔNG lọc chặt SP
T_ALL_NAME = "Video chiến dịch (toàn bộ - KOC)"
ALL_FIELDS = [
    ("Khóa", 1), ("Mã hợp tác", 1), ("Mã video", 1), ("KOC", 1), ("Chiến dịch", 1), ("Sản phẩm (ID)", 1), ("Shop", 1),
    ("Link video", 15), ("Khớp SP", 3), ("View", 2), ("GMV", 2), ("Số bán", 2), ("Ngày đăng", 5), ("Cập nhật lúc", 5),
]
STAGE_FLD = "Luồng làm việc (công thức-KO XOÁ)"  # formula phản chiếu tên stage (đọc qua batch_get, không qua search)
def load_stages(c, ids):  # record_id -> tên stage ("Xong"/"Đã kết thúc"/...)
    out = {}
    for i in range(0, len(ids), 100):
        d = c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{T_WORK}/records/batch_get",
                       json={"record_ids": ids[i:i+100], "field_names": [STAGE_FLD]})
        for r in d["records"]:
            v = r["fields"].get(STAGE_FLD)
            if isinstance(v, dict): v = v.get("value")
            s = ""
            if isinstance(v, list) and v:
                x = v[0]; s = (x.get("text") if isinstance(x, dict) else str(x)).strip()
            out[r["record_id"]] = s
    return out
def find_or_create_table(c, name):  # trả table_id, tạo nếu chưa có
    d = c._request("GET", f"/open-apis/bitable/v1/apps/{BASE}/tables", params={"page_size": 100})
    for t in d.get("items", []):
        if t["name"] == name: return t["table_id"]
    d = c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables",
                   json={"table": {"name": name, "fields": [{"field_name": n, "type": t} for n, t in ALL_FIELDS]}})
    print(f"  + tạo bảng {name}")
    return d["table_id"]

def txt(v):
    if isinstance(v, list): return "".join((s.get("text") or s.get("link") or "") for s in v if isinstance(s, dict))
    if isinstance(v, dict): return v.get("link") or v.get("text") or ""
    return v or ""
def recids(v): return v.get("link_record_ids", []) if isinstance(v, dict) else []
def asms(v):
    if isinstance(v, list): v = v[0] if v else None
    if isinstance(v, dict): v = v.get("value") or v.get("text")
    try: return int(v)
    except: return None

_pc = {}
def campaign_pid(s):
    """Lấy product_id từ ô 'Link sản phẩm gắn Video':
    (1) link đầy đủ có /product/{id}  (2) mã sản phẩm TRẦN 16-19 số  (3) link rút gọn vt.tiktok.com (phải mở — TikTok hay chặn)."""
    s = (s or "").strip()
    m = PROD_RE.search(s)                       # link đầy đủ .../product/{id} → đọc thẳng
    if m: return m.group(1)
    if re.fullmatch(r"\d{16,19}", s):           # dán THẲNG mã sản phẩm → dùng luôn
        return s
    sl = VT_RE.search(s)                        # link rút gọn → mở redirect (best-effort)
    return resolve_pid(sl.group(0)) if sl else None

def resolve_pid(short):
    if short in _pc: return _pc[short]
    pid = None
    try:
        r = requests.get(short, allow_redirects=True, timeout=15, headers={"User-Agent": UA})
        m = PROD_RE.search(r.url) or PROD_RE.search(r.text[:5000])
        pid = m.group(1) if m else None
    except Exception:
        pass
    _pc[short] = pid
    return pid

def load_kho():
    sql = """select coalesce(json_agg(t),'[]') from (
      select v.tiktok_video_id vid, s.tiktok_shop_id shop, s.shop_name sname, lower(v.creator_name) handle,
             coalesce(v.views,0) views, coalesce(v.gmv,0)::bigint gmv, coalesce(v.units_sold,0) units,
             (extract(epoch from v.post_time)*1000)::bigint post_ms, coalesce(v.product_ids,'{}') pids
      from videos v join shops s on s.id=v.shop_id where v.tiktok_video_id is not null) t;"""
    out = subprocess.run(["psql","-h",PG["PGHOST"],"-U",PG["PGUSER"],"-d",PG["PGDATABASE"],"-t","-A","-c",sql],
                         env={**os.environ,**PG}, capture_output=True, text=True)
    if out.returncode: raise RuntimeError(out.stderr)
    by_vid, by_key = {}, defaultdict(list)
    for r in json.loads(out.stdout.strip() or "[]"):
        p = r["pids"]
        if isinstance(p, str): p = [x for x in p.strip("{}").split(",") if x]
        r["pids"] = set(str(x) for x in (p or []))
        by_vid[str(r["vid"])] = r
        by_key[(r["shop"], r["handle"])].append(r)
    return by_vid, by_key

SISMO_URL = "https://cnlsipzreupurxptvbxt.supabase.co"
def _jwt():
    j = os.getenv("SUPABASE_SERVICE_ROLE_JWT")  # CI/cron dùng env (secret)
    if j: return j.strip()
    try:  # fallback local: đọc từ .env sismo-sync
        for l in open("/Users/macbookairm2/Documents/Claude/CODE /sismo-sync/.env"):
            if l.startswith("SUPABASE_SERVICE_ROLE_JWT="): return l.split("=", 1)[1].strip()
    except FileNotFoundError:
        pass
    return ""
def load_shops():  # tiktok_shop_id -> {uuid, name}
    sql = "select coalesce(json_agg(json_build_object('tt',tiktok_shop_id,'id',id,'name',shop_name)),'[]') from shops"
    out = subprocess.run(["psql","-h",PG["PGHOST"],"-U",PG["PGUSER"],"-d",PG["PGDATABASE"],"-t","-A","-c",sql],
                         env={**os.environ,**PG}, capture_output=True, text=True)
    return {s["tt"]: s for s in json.loads(out.stdout.strip() or "[]")}
def fetch_missing(shop_uuid, vids):  # gọi API theo mã video (ngoài kho) — chia lô 20 tránh timeout 150s
    vids = list(vids); out = []
    for i in range(0, len(vids), 20):
        try:
            r = requests.post(f"{SISMO_URL}/functions/v1/fetch-video?shop_id={shop_uuid}",
                              headers={"Authorization": f"Bearer {_jwt()}"}, json={"video_ids": vids[i:i+20]}, timeout=150)
            out += r.json().get("results", [])
        except Exception as e:
            print("  fetch-video lô lỗi:", e)
    return out

def search(c, table, fields):
    out, page = [], None
    while True:
        p = {"page_size": 500}
        if page: p["page_token"] = page
        d = c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{table}/records/search", params=p, json={"field_names": fields})
        out += d.get("items") or []
        if d.get("has_more"): page = d.get("page_token")
        else: break
    return out

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--dry-run", action="store_true"); a = ap.parse_args()
    now = int(__import__("time").time() * 1000)
    by_vid, by_key = load_kho()
    c = LarkClient()
    # campaign map
    cmap = {}
    for r in search(c, T_CAMP, ["Chiến Dịch Thực Hiện", "mã shop", "Thời gian bắt đầu", "Thời gian kết thúc", "Link sản phẩm gắn Video"]):
        f = r["fields"]
        cmap[r["record_id"]] = {"name": txt(f.get("Chiến Dịch Thực Hiện")).strip(), "shop": txt(f.get("mã shop")).strip(),
                                "start": asms(f.get("Thời gian bắt đầu")), "end": asms(f.get("Thời gian kết thúc")),
                                "splink": txt(f.get("Link sản phẩm gắn Video")).strip()}
    kmap = {r["record_id"]: txt(r["fields"].get("Tên kênh")).strip().lstrip("@").lower() for r in search(c, T_KOC, ["Tên kênh"])}
    # product_id từ ô "Link sản phẩm gắn Video": link đầy đủ /product/{id} hoặc mã trần → đọc thẳng; link rút gọn → mở (best-effort)
    for ci in cmap.values():
        ci["pid"] = campaign_pid(ci["splink"])
    print(f"Kho: {len(by_vid)} video · Campaign: {len(cmap)} · KOC: {len(kmap)} · có product_id: {sum(1 for ci in cmap.values() if ci.get('pid'))}/{len(cmap)}")

    rows = search(c, T_WORK, ["Mã hợp tác", "Chiến dịch thực hiện", "Mã Tiktoker*", "Kết quả hợp tác"] + MANUAL_COLS)
    stages = load_stages(c, [r["record_id"] for r in rows])  # cho bảng toàn bộ: chỉ KOC luồng "Xong"
    if not a.dry_run:
        have = {f["field_name"] for f in c.list_fields(BASE, T_WORK)}
        for n, t in NEW_FIELDS:
            if n not in have: c.create_field(BASE, T_WORK, {"field_name": n, "type": t}); print(f"  + cột {n}")

    # === Pre-fetch: link tay NGOÀI kho → gọi TikTok API theo mã video → thêm vào kho ===
    shops = load_shops()   # tiktok_shop_id -> {id(uuid), name}
    need = defaultdict(dict)   # uuid -> {vid: handle}
    for r in rows:
        f = r["fields"]
        if txt(f.get("Kết quả hợp tác")).strip() == "Thất bại" or stages.get(r["record_id"]) == "Đã kết thúc": continue  # thất bại / đã kết thúc → không fetch
        ci = cmap.get((recids(f.get("Chiến dịch thực hiện")) or [None])[0], {})
        sh = shops.get(ci.get("shop", ""))
        if not sh: continue
        for col in MANUAL_COLS:
            full = resolve_url(txt(f.get(col)))          # mở link rút gọn vt.tiktok.com nếu có
            mm = VID_RE.search(full) if full else None
            if mm and str(mm.group(1)) not in by_vid:
                hm = re.search(r"@([\w.\-]+)/video", full)
                need[sh["id"]][str(mm.group(1))] = (hm.group(1).lower() if hm else "")
    ttof = {sh["id"]: tt for tt, sh in shops.items()}; nameof = {sh["id"]: sh["name"] for tt, sh in shops.items()}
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
    if need: print(f"Pre-fetch link tay ngoài kho: gọi API lấy thêm {fetched} video")

    updates, allrec = [], {}
    matched = set(); frozen_mht = set(); stat = defaultdict(int)
    for r in rows:
        f = r["fields"]
        mht = txt(f.get("Mã hợp tác"))
        _kq = txt(f.get("Kết quả hợp tác")).strip(); _stg = stages.get(r["record_id"], "")
        if _kq == "Thất bại" or _stg == "Đã kết thúc":  # thất bại / đã kết thúc → bỏ qua, không kéo
            _lbl = "⚫ MHT thất bại — không kéo" if _kq == "Thất bại" else "⚫ Đã kết thúc — không kéo"
            fl = {n: None for n, _ in NEW_FIELDS}
            fl["Trạng thái kéo"] = _lbl; fl["Cảnh báo link tay"] = None
            updates.append({"record_id": r["record_id"], "fields": fl})
            matched.add(r["record_id"]); stat[_lbl] += 1
            continue
        ci = cmap.get((recids(f.get("Chiến dịch thực hiện")) or [None])[0], {})
        handle = kmap.get((recids(f.get("Mã Tiktoker*")) or [None])[0], "")
        shop, st, en = ci.get("shop"), ci.get("start"), ci.get("end")
        pid = ci.get("pid")
        # TIÊU CHÍ BẮT BUỘC: shop + KOC + thời gian chiến dịch — thiếu 1 trong 4 thì KHÔNG kéo được,
        # nhưng phải BÁO RÕ lý do (khác im lặng continue trước đây) để không lặp lại vụ Saiza/Dược Bảo Linh
        if not (shop and handle and st and en):
            missing = []
            if not shop: missing.append("mã shop")
            if not handle: missing.append("KOC")
            if not (st and en): missing.append("thời gian chiến dịch")
            lbl = "🟠 Thiếu " + "/".join(missing) + " — không kéo được"
            fl = {n: None for n, _ in NEW_FIELDS}
            fl["Trạng thái kéo"] = lbl; fl["Cảnh báo link tay"] = None
            updates.append({"record_id": r["record_id"], "fields": fl})
            matched.add(r["record_id"]); stat[lbl] += 1
            continue
        if shop not in shops:
            lbl = "🟠 Shop chưa kết nối đồng bộ video"
            fl = {n: None for n, _ in NEW_FIELDS}
            fl["Trạng thái kéo"] = lbl; fl["Cảnh báo link tay"] = None
            updates.append({"record_id": r["record_id"], "fields": fl})
            matched.add(r["record_id"]); stat[lbl] += 1
            continue
        # CHỐT: chiến dịch kết thúc QUÁ 5 NGÀY → ĐÓNG BĂNG TIỀN (GMV/View/Số bán), còn số video khung + điểm vẫn tính
        is_frozen = now > en + 5 * DAY
        if is_frozen: frozen_mht.add(mht)
        # --- Kiểm 3 cột LINK TAY, ghi lý do nếu nhân viên dán SAI ---
        manual, reasons = {}, []
        for i, col in enumerate(MANUAL_COLS, 1):
            s = txt(f.get(col)).strip()
            if not s:
                continue
            full = resolve_url(s)                        # khớp /video hoặc mở link rút gọn vt.tiktok.com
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
        # --- BẢNG TOÀN BỘ: CHỈ KOC luồng "Xong", CHỈ đúng SP; mã đã CHỐT → giữ dòng cũ (không ghi đè GMV) ---
        if stages.get(r["record_id"]) == "Xong" and not is_frozen:
            cname = ci.get("name", "")
            for v in vids.values():
                k = f"{mht}|{v['vid']}"
                l = f"https://www.tiktok.com/@{v['handle']}/video/{v['vid']}"
                allrec[k] = {"Khóa": k, "Mã hợp tác": mht, "Mã video": str(v["vid"]), "KOC": handle, "Chiến dịch": cname,
                             "Sản phẩm (ID)": pid or "", "Shop": v["sname"], "Link video": {"link": l, "text": l},
                             "Khớp SP": "✓ Đúng SP", "View": v["views"], "GMV": v["gmv"], "Số bán": v["units"],
                             "Ngày đăng": v["post_ms"], "Cập nhật lúc": now}
        # --- Trạng thái ---
        wrong_prod = any("SAI sản phẩm" in x for x in reasons)  # NV dán sai SP = lỗi thật
        n = len(vids)
        if not pid:
            status = "🟡 Chiến dịch thiếu link SP"
        elif wrong_prod:
            status = "🔴 SAI sản phẩm — kiểm lại"
        elif n >= 1:
            status = "🟢 Có video"          # 1 video là đủ (bỏ luật cần ≥3)
        else:
            status = "⚪ Chưa có video"
        stat[status] += 1
        matched.add(r["record_id"])
        flds = {"Trạng thái kéo": status, "Cảnh báo link tay": (" · ".join(reasons) or None)}
        if vids:
            cand = list(vids.values())
            srt = sorted(cand, key=lambda v: v["views"], reverse=True)
            def mk(v):
                l = f"https://www.tiktok.com/@{v['handle']}/video/{v['vid']}"; return {"link": l, "text": l}
            flds.update({
                "Link video (API)": mk(srt[0]),
                "Link video 2": mk(srt[1]) if len(srt) > 1 else None,
                "Link video 3": mk(srt[2]) if len(srt) > 2 else None,
                "Số video": len(cand),
                "Số video (khung)": sum(1 for v in cand if v["post_ms"] and st <= v["post_ms"] <= en),  # ĐÚNG khung (không đệm) — cho điểm Cấp 5
                "View (API)": sum(v["views"] for v in cand),
                "GMV (API)": sum(v["gmv"] for v in cand), "Số bán (API)": sum(v["units"] for v in cand),
                "Ngày đăng (API)": max((v["post_ms"] for v in cand if v["post_ms"]), default=None),
                "Nguồn khớp": "KOC + SP + thời gian" + (" + link tay" if manual else ""),
            })
        else:
            flds.update({n: None for n, _ in NEW_FIELDS})
            flds["Trạng thái kéo"] = status
            flds["Cảnh báo link tay"] = (" · ".join(reasons) or None)
        if is_frozen:                       # ĐÃ CHỐT: đóng băng TIỀN (giữ giá trị cũ), vẫn cập nhật số video/điểm/link/status
            stat[status] -= 1; status = "🔒 Đã chốt (kết thúc +5 ngày)"; stat[status] += 1
            flds["Trạng thái kéo"] = status
            for k in ("GMV (API)", "View (API)", "Số bán (API)"):
                flds.pop(k, None)           # không ghi tiền → giữ số đã chốt
        updates.append({"record_id": r["record_id"], "fields": flds})

    print(f"\nTổng dòng: {len(rows)} | bảng video: {len(allrec)}")
    for k, v in sorted(stat.items()): print(f"  {v:>4}  {k}")
    if a.dry_run:
        print("(dry-run — không ghi)"); return

    # clear dòng cũ hết khớp (đọc riêng View (API) sau khi cột đã tồn tại)
    cur = search(c, T_WORK, ["View (API)"])
    valid_ids = {r["record_id"] for r in cur}                # id còn tồn tại NGAY TRƯỚC khi ghi
    filled_before = {r["record_id"] for r in cur if r["fields"].get("View (API)") is not None}
    for rid in filled_before:
        if rid not in matched:
            fl = {n: None for n, _ in NEW_FIELDS}
            fl["Trạng thái kéo"] = None; fl["Cảnh báo link tay"] = None
            updates.append({"record_id": rid, "fields": fl})
    updates = [u for u in updates if u["record_id"] in valid_ids]  # né record bị xóa giữa chừng (né LarkError 1254043)
    for i in range(0, len(updates), 500):
        c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{T_WORK}/records/batch_update", json={"records": updates[i:i+500]})
    print(f"✓ Ghi working {len(updates)}")
    # GỘP VỀ 1 BẢNG: xóa bảng chi tiết cũ (chỉ khi còn tồn tại, idempotent)
    tbls = c._request("GET", f"/open-apis/bitable/v1/apps/{BASE}/tables", params={"page_size": 100}).get("items", [])
    old = next((t["table_id"] for t in tbls if t["name"] == "Video KOC chi tiết (SISMO)"), None)
    if old:
        c._request("DELETE", f"/open-apis/bitable/v1/apps/{BASE}/tables/{old}")
        print("  - đã xóa bảng 'Video KOC chi tiết (SISMO)' (gộp về 1 bảng)")

    # === Bảng TOÀN BỘ video chiến dịch (KOC) — upsert theo Khóa ===
    t_all = find_or_create_table(c, T_ALL_NAME)
    have_a = {x["field_name"] for x in c.list_fields(BASE, t_all)}   # đảm bảo cột mới ở bảng đã có
    for n, t in ALL_FIELDS:
        if n not in have_a: c.create_field(BASE, t_all, {"field_name": n, "type": t}); print(f"  + cột {n} (toàn bộ)")
    ex2 = {}
    for r in search(c, t_all, ["Khóa"]):
        k = txt(r["fields"].get("Khóa"))
        if k: ex2[k] = r["record_id"]
    ac, au, ad = [], [], []
    for k, fl in allrec.items():
        if k in ex2: au.append({"record_id": ex2[k], "fields": fl})
        else: ac.append({"fields": fl})
    for k, rid in ex2.items():
        if k not in allrec and k.split("|", 1)[0] not in frozen_mht:  # GIỮ video của chiến dịch đã chốt (không xóa)
            ad.append(rid)
    for i in range(0, len(ac), 500): c.create_records(BASE, t_all, ac[i:i+500])
    for i in range(0, len(au), 500): c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{t_all}/records/batch_update", json={"records": au[i:i+500]})
    for i in range(0, len(ad), 500): c._request("POST", f"/open-apis/bitable/v1/apps/{BASE}/tables/{t_all}/records/batch_delete", json={"records": ad[i:i+500]})
    print(f"✓ Bảng toàn bộ: {len(allrec)} video (tạo {len(ac)}/cập nhật {len(au)}/xóa {len(ad)})")
    vt_flush()
    print(f"Mở link rút gọn vt.tiktok.com: OK {vt_stat['short_ok']} / lỗi {vt_stat['short_fail']}")

if __name__ == "__main__":
    main()
