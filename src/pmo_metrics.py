#!/usr/bin/env python3
"""Tính chỉ số tiến độ sprint từ dữ liệu thật trong Base PMO.

Làm đúng phần việc mà 16 cột Rollup + 13 formula của Lark sẽ làm, nhưng bằng
Python. Hai công dụng:
  1. có số để xem/dựng dashboard ngay, không phải đợi tạo rollup tay
  2. đối chiếu độc lập với số Lark tính ra sau khi tạo rollup — lệch là biết
     có cột nào chọn sai Link field

    python pmo_metrics.py            # in bảng ra terminal
    python pmo_metrics.py --json     # xuất JSON cho dashboard
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from lark_client import LarkClient  # noqa: E402

STATE = Path(__file__).parent.parent / "reports" / "pmo_base_state.json"

NGUONG_DO_NHIP = 20.0  # % sprint phải trôi qua trước khi đánh giá sức khoẻ

TRONG_SO = {"1 Rất nhỏ": 1, "2 Nhỏ": 2, "3 Vừa": 3, "4 Lớn": 5, "5 Rất lớn": 8}


def txt(v):
    if isinstance(v, list) and v and isinstance(v[0], dict):
        return v[0].get("text")
    return v


def num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def d(ms) -> date | None:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).date() if ms else None


def pct(a: float, b: float) -> float:
    """Chia an toàn, trả % làm tròn 1 số lẻ. Mẫu số 0 → 0."""
    return round(a / b * 100, 1) if b else 0.0


def collect(today: date | None = None) -> dict:
    today = today or datetime.now().date()
    c = LarkClient()
    tok = json.loads(STATE.read_text())["app_token"]
    tb = {t["name"]: t["table_id"] for t in c.list_tables(tok)}
    rows = {k: c.list_records(tok, v, limit=500) for k, v in tb.items()}

    # dự án: record_id → thông tin
    da = {}
    for r in rows["DA-01_Dự án"]:
        f = r["fields"]
        da[r["record_id"]] = {
            "ma": txt(f.get("Mã dự án")), "ten": txt(f.get("Tên dự án")),
            "loai": f.get("Loại dự án"), "chi_so": f.get("Chỉ số chính"),
            "trang_thai": f.get("Trạng thái"),
        }

    # sprint đang chạy
    spr = None
    for r in rows["SPR-01_Sprint"]:
        f = r["fields"]
        if f.get("Trạng thái") == "Đang chạy":
            bd, kt = d(f.get("Ngày bắt đầu")), d(f.get("Ngày kết thúc"))
            tong = max(1, (kt - bd).days) if bd and kt else 1
            spr = {
                "ma": txt(f.get("Mã Sprint")), "muc_tieu": txt(f.get("Mục tiêu sprint")),
                "bat_dau": str(bd), "ket_thuc": str(kt), "tong_ngay": tong,
                "con_lai": max(0, (kt - today).days) if kt else 0,
                "pct_troi": round(max(0.0, min(1.0, (today - bd).days / tong)) * 100, 1)
                if bd else 0.0,
                "rid": r["record_id"],
            }
            break
    if not spr:
        raise SystemExit("Không có sprint nào ở trạng thái 'Đang chạy'.")

    # task gom theo dòng DAS
    by_das: dict[str, list[dict]] = {}
    for r in rows["TASK-01_Công việc"]:
        f = r["fields"]
        link = f.get("Sprint-Dự án") or []
        rid = (link[0].get("record_ids") or [None])[0] if link else None
        if not rid:
            continue
        tt = f.get("Trạng thái")
        ts = TRONG_SO.get(f.get("Trọng số"), 1)
        # công một phần: Done = 100%, còn lại lấy % tự khai
        dat = ts * (1.0 if tt == "Done" else max(0.0, min(100.0, num(f.get("% Tự khai")))) / 100)
        by_das.setdefault(rid, []).append({
            "ten": txt(f.get("Tiêu đề")), "tt": tt, "sp": num(f.get("Story Point")),
            "ts": ts, "ts_dat": round(dat, 2), "gio_uoc": num(f.get("Giờ ước tính")),
            "done": tt == "Done", "huy": tt == "Huỷ",
        })

    duan = []
    for r in rows["DAS-01_Sprint-Dự án"]:
        f = r["fields"]
        sl = f.get("Sprint") or []
        if not sl or spr["rid"] not in (sl[0].get("record_ids") or []):
            continue
        dl = f.get("Dự án") or []
        drid = (dl[0].get("record_ids") or [None])[0] if dl else None
        info = da.get(drid, {})
        ts_list = by_das.get(r["record_id"], [])
        act = [t for t in ts_list if not t["huy"]]

        ck = {"sp": num(f.get("SP Cam kết")), "task": num(f.get("Task Cam kết")),
              "ts": num(f.get("Trọng số Cam kết")), "gio": num(f.get("Giờ Cam kết"))}
        ht = {"sp": sum(t["sp"] for t in act), "task": len(act),
              "ts": sum(t["ts"] for t in act), "gio": sum(t["gio_uoc"] for t in act)}
        xong = {"sp": sum(t["sp"] for t in ts_list if t["done"]),
                "task": sum(1 for t in ts_list if t["done"]),
                "ts": round(sum(t["ts_dat"] for t in ts_list), 2)}

        p = {"Story Point": pct(xong["sp"], ck["sp"]),
             "Số task": pct(xong["task"], ck["task"]),
             "Trọng số": pct(xong["ts"], ck["ts"]),
             # giờ thực tế chưa có (LOG-01 chưa bật) → để None, không bịa số 0
             "Giờ": None}
        chinh = p.get(info.get("chi_so"))
        # Nhịp chia cho % thời gian đã trôi, nên đầu sprint nó vô nghĩa: ngày 1
        # xong 0% → nhịp 0 → báo đỏ oan. Chỉ đánh giá từ khi trôi ≥ 20%.
        nhip = (round(chinh / spr["pct_troi"], 2)
                if chinh is not None and spr["pct_troi"] >= NGUONG_DO_NHIP else None)
        duan.append({
            "ma": info.get("ma"), "ten": info.get("ten"), "loai": info.get("loai"),
            "chi_so": info.get("chi_so"), "khoa": txt(f.get("Khoá")),
            "cam_ket": ck, "hien_tai": ht, "da_xong": xong,
            "pct": p, "pct_chinh": chinh, "nhip": nhip,
            "suc_khoe": ("Chưa đủ dữ liệu" if nhip is None else
                         "Đúng tiến độ" if nhip >= 0.95 else
                         "Cần chú ý" if nhip >= 0.75 else "Nguy cơ trượt"),
            "pct_scope": pct(ht["sp"] - ck["sp"], ck["sp"]) if ck["sp"] else 0.0,
            "sp_con_lai": max(0.0, ck["sp"] - xong["sp"]),
            "tasks": ts_list,
        })
    duan.sort(key=lambda x: (x["pct_chinh"] is None, -(x["pct_chinh"] or 0)))

    do_duoc = [x["pct_chinh"] for x in duan if x["pct_chinh"] is not None]
    return {
        "ngay_chay": str(today), "sprint": spr, "du_an": duan,
        "tong": {
            # bình quân đơn giản của % Chính — KHÔNG gộp SP với số task
            "pct_trung_lap": round(sum(do_duoc) / len(do_duoc), 1) if do_duoc else 0.0,
            "so_du_an": len(duan),
            "so_do": sum(1 for x in duan if x["suc_khoe"] == "Nguy cơ trượt"),
            "so_task": sum(len(x["tasks"]) for x in duan),
            "task_done": sum(x["da_xong"]["task"] for x in duan),
        },
    }


def main():
    m = collect()
    if "--json" in sys.argv:
        print(json.dumps(m, ensure_ascii=False, indent=2))
        return
    s = m["sprint"]
    print(f"\nSprint {s['ma']} · {s['bat_dau']} → {s['ket_thuc']} · "
          f"đã trôi {s['pct_troi']}% · còn {s['con_lai']} ngày")
    print(f"Mục tiêu: {s['muc_tieu']}\n")
    print(f"{'Dự án':<26}{'Chỉ số':<13}{'Cam kết':>8}{'Xong':>7}"
          f"{'% Chính':>9}{'Nhịp':>7}  Sức khoẻ")
    print("─" * 88)
    for x in m["du_an"]:
        k = {"Story Point": ("sp", "sp"), "Số task": ("task", "task"),
             "Trọng số": ("ts", "ts"), "Giờ": ("gio", None)}[x["chi_so"]]
        ck = x["cam_ket"][k[0]]
        xg = x["da_xong"].get(k[1]) if k[1] else None
        s_xg = f"{xg:g}" if xg is not None else "—"
        s_pc = f"{x['pct_chinh']}%" if x["pct_chinh"] is not None else "—"
        s_nh = x["nhip"] if x["nhip"] is not None else "—"
        print(f"{(x['ma'] or '') + ' ' + (x['ten'] or ''):<26}{x['chi_so']:<13}"
              f"{ck:>8g}{s_xg:>7}{s_pc:>9}{s_nh:>7}  {x['suc_khoe']}")
    t = m["tong"]
    print("─" * 88)
    print(f"% Sprint (trung lập, BQ của % Chính): {t['pct_trung_lap']}%  ·  "
          f"{t['task_done']}/{t['so_task']} task Done  ·  {t['so_do']} dự án nguy cơ trượt")
    scope = [x for x in m["du_an"] if abs(x["pct_scope"]) > 0]
    if scope:
        print("\nThay đổi phạm vi giữa sprint:")
        for x in scope:
            print(f"  {x['ma']}: {x['pct_scope']:+}%  "
                  f"(SP hiện tại {x['hien_tai']['sp']:g} vs cam kết {x['cam_ket']['sp']:g})")


if __name__ == "__main__":
    main()
