"""
Sync video TikTok từ Supabase → Lark Base (bảng BK · Video).

Chạy:
    python src/sync_video_to_lark.py --list-shops   # xem shop_id
    python src/sync_video_to_lark.py --discover      # xem tables Lark Base
    python src/sync_video_to_lark.py --dry-run       # preview, chưa ghi
    python src/sync_video_to_lark.py                 # sync thật

Env vars (thêm vào .env):
    LARK_APP_ID / LARK_APP_SECRET       (đã có trong .env)
    SUPABASE_URL                         https://<ref>.supabase.co
    SUPABASE_SERVICE_ROLE_KEY            service_role key (bypass RLS)
    SISMO_LARK_BASE_TOKEN                app_token Lark Base (mặc định: UhsxwWoxeiRbujktKhQlAHCegIc)
    SISMO_SHOP_ID                        UUID shop (bỏ trống → tự tìm)
    SISMO_VIDEO_TABLE_NAME               tên bảng (mặc định: BK · Video)
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import requests
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table as RichTable

sys.path.insert(0, str(Path(__file__).parent))
from lark_client import LarkClient, LarkError

load_dotenv()
console = Console()

# ─── Cấu hình ─────────────────────────────────────────────────
SUPABASE_URL  = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY  = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
SHOP_ID       = os.getenv("SISMO_SHOP_ID", "")
BASE_TOKEN    = os.getenv("SISMO_LARK_BASE_TOKEN", "UhsxwWoxeiRbujktKhQlAHCegIc")
VIDEO_TABLE   = os.getenv("SISMO_VIDEO_TABLE_NAME", "BK · Video")
SAIZA_SHOP_ID = "03e0aa81-3252-4d7a-b7f1-bc849516a744"
SUPA_PAGE     = 1000


# ─── Supabase REST API helpers ─────────────────────────────────

def _h() -> dict:
    return {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Accept": "application/json",
    }


def _get(table: str, params: dict) -> list[dict]:
    url = f"{SUPABASE_URL}/rest/v1/{table}"
    rows: list[dict] = []
    offset = 0
    while True:
        p = {**params, "limit": SUPA_PAGE, "offset": offset}
        r = requests.get(url, params=p, headers=_h(), timeout=30)
        r.raise_for_status()
        batch = r.json()
        if not isinstance(batch, list) or not batch:
            break
        rows.extend(batch)
        if len(batch) < SUPA_PAGE:
            break
        offset += SUPA_PAGE
    return rows


def fetch_shops() -> list[dict]:
    return _get("shops", {"select": "id,display_name,platform,status", "order": "display_name"})


def fetch_videos(shop_id: str) -> list[dict]:
    return _get("tiktok_videos", {
        "select": "video_id,username,title,posted_at,views,likes,gmv_attributed",
        "shop_id": f"eq.{shop_id}",
        "order": "posted_at.desc.nullslast",
    })


def auto_find_shop(shops: list[dict]) -> str | None:
    """Tìm shop TikTok active không phải SAIZA."""
    cands = [s for s in shops
             if s.get("platform") == "tiktok"
             and s.get("status") == "active"
             and s.get("id") != SAIZA_SHOP_ID]
    if not cands:
        return None
    # Ưu tiên tên chứa "SISMO" hoặc "SU"
    for s in cands:
        if any(k in (s.get("display_name") or "").upper() for k in ("SISMO", "SOVA", "SU")):
            return s["id"]
    return cands[0]["id"]


# ─── Lark helpers ─────────────────────────────────────────────

def find_video_table(client: LarkClient) -> tuple[str | None, str | None]:
    for t in client.list_tables(BASE_TOKEN):
        if t.get("name") == VIDEO_TABLE:
            return t.get("table_id"), t.get("name")
    for t in client.list_tables(BASE_TOKEN):
        n = t.get("name") or ""
        if "video" in n.lower() or "Video" in n:
            return t.get("table_id"), n
    return None, None


def read_existing(client: LarkClient, table_id: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for rec in client.iter_records(BASE_TOKEN, table_id, page_size=500):
        vid = rec.get("fields", {}).get("Video ID")
        if vid:
            # Video ID có thể là list[dict] (text field) hoặc string
            if isinstance(vid, list):
                vid = "".join(x.get("text", "") for x in vid if isinstance(x, dict))
            out[str(vid).strip()] = rec["record_id"]
    return out


def batch_update(client: LarkClient, table_id: str, updates: list[tuple[str, dict]]) -> int:
    done = 0
    for i in range(0, len(updates), 500):
        chunk = updates[i:i + 500]
        client._request(
            "POST",
            f"/open-apis/bitable/v1/apps/{BASE_TOKEN}/tables/{table_id}/records/batch_update",
            json={"records": [{"record_id": r, "fields": f} for r, f in chunk]},
        )
        done += len(chunk)
    return done


# ─── Chuyển đổi dữ liệu ───────────────────────────────────────

def to_ms(v) -> int | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return int(v.timestamp() * 1000)
    if isinstance(v, str):
        try:
            dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
            return int(dt.timestamp() * 1000)
        except Exception:
            return None
    return None


def build_fields(v: dict) -> dict:
    # Field names theo bảng "Video KOC SISMO" thực tế
    username = v.get("username") or ""
    video_id = str(v.get("video_id") or "")
    f: dict = {
        "Video ID": video_id,
        "KOC (handle)": username,
        "Ngày kéo": int(time.time() * 1000),
    }
    title = v.get("title")
    if title:
        f["Caption"] = str(title)
    if username and video_id:
        url = f"https://www.tiktok.com/@{username}/video/{video_id}"
        f["Link video"] = {"link": url, "text": url}
    pm = to_ms(v.get("posted_at"))
    if pm is not None:
        f["Ngày đăng"] = pm
    if v.get("views") is not None:
        f["View"] = int(v["views"])
    gmv = v.get("gmv_attributed")
    if gmv is not None:
        f["GMV"] = float(gmv)
    return f


# ─── Commands ─────────────────────────────────────────────────

def _check_supa() -> bool:
    if not SUPABASE_URL or not SUPABASE_KEY:
        console.print("[red]❌ Thiếu SUPABASE_URL hoặc SUPABASE_SERVICE_ROLE_KEY trong .env[/red]")
        return False
    return True


def cmd_list_shops() -> int:
    if not _check_supa():
        return 1
    shops = fetch_shops()
    t = RichTable(title="Shops trong Supabase")
    t.add_column("shop_id", style="cyan", min_width=36)
    t.add_column("display_name")
    t.add_column("platform")
    t.add_column("status")
    for s in shops:
        t.add_row(s["id"], s["display_name"], s["platform"], s["status"])
    console.print(t)
    auto = auto_find_shop(shops)
    if auto:
        console.print(f"\n→ Auto-detect sẽ dùng: [bold cyan]{auto}[/bold cyan]")
    return 0


def cmd_discover() -> int:
    client = LarkClient()
    tables = client.list_tables(BASE_TOKEN)
    if not tables:
        console.print("[yellow]Không tìm thấy bảng nào (hoặc thiếu quyền).[/yellow]")
        return 0
    t = RichTable(title=f"Tables trong Base {BASE_TOKEN}")
    t.add_column("table_id", style="cyan")
    t.add_column("name")
    for tb in tables:
        n = tb.get("name", "")
        mark = " ← 🎯" if ("video" in n.lower() or n == VIDEO_TABLE) else ""
        t.add_row(tb.get("table_id", ""), n + mark)
    console.print(t)
    return 0


def cmd_sync(dry_run: bool) -> int:
    console.rule("[bold cyan]SYNC VIDEO TIKTOK → LARK BASE SISMO")

    # 1. Tìm shop_id
    if not _check_supa():
        return 1
    shop_id = SHOP_ID
    if not shop_id:
        console.print("1️⃣  Tìm shop SISMO trong Supabase...")
        shops = fetch_shops()
        shop_id = auto_find_shop(shops)
        if not shop_id:
            console.print("[red]❌ Không tìm được shop. Đặt SISMO_SHOP_ID=[/red]")
            return 1
        found = next((s for s in shops if s["id"] == shop_id), {})
        console.print(f"   → [green]{found.get('display_name')}[/green] ({shop_id})\n")
    else:
        console.print(f"1️⃣  Shop: [cyan]{shop_id}[/cyan]")

    console.print(f"   Base  : [cyan]{BASE_TOKEN}[/cyan]")
    console.print(f"   Chế độ: [yellow]{'DRY-RUN' if dry_run else 'LIVE — ghi vào Lark'}[/yellow]\n")

    # 2. Lấy videos
    console.print("2️⃣  Lấy video từ Supabase...")
    try:
        videos = fetch_videos(shop_id)
    except Exception as e:
        console.print(f"[red]❌ Lỗi Supabase: {e}[/red]")
        return 1
    console.print(f"   → [green]{len(videos)} video[/green]\n")

    if not videos:
        console.print("[yellow]Không có video. Kiểm tra shop_id.[/yellow]")
        return 0

    if dry_run:
        t = RichTable(title=f"Preview {min(len(videos),20)}/{len(videos)} video")
        t.add_column("video_id", max_width=20, style="dim")
        t.add_column("username")
        t.add_column("posted_at")
        t.add_column("views", justify="right")
        t.add_column("gmv", justify="right")
        for v in videos[:20]:
            t.add_row(
                str(v.get("video_id") or "")[:18],
                v.get("username") or "",
                str(v.get("posted_at") or "")[:10],
                str(v.get("views") or ""),
                str(v.get("gmv_attributed") or ""),
            )
        console.print(t)
        if len(videos) > 20:
            console.print(f"... và {len(videos)-20} video khác")
        console.print("\n[yellow]DRY-RUN — Bỏ --dry-run để sync thật.[/yellow]")
        return 0

    # 3. Kết nối Lark
    console.print("3️⃣  Kết nối Lark Base...")
    try:
        client = LarkClient()
        table_id, found_name = find_video_table(client)
    except Exception as e:
        console.print(f"[red]❌ Lỗi Lark: {e}[/red]")
        return 1

    if not table_id:
        console.print(f"[red]❌ Không tìm thấy bảng video. Chạy --discover.[/red]")
        return 1
    console.print(f"   → Bảng: [green]{found_name}[/green] ({table_id})\n")

    # 4. Đọc records hiện có
    console.print("4️⃣  Đọc records hiện có trong Lark...")
    existing = read_existing(client, table_id)
    console.print(f"   → [cyan]{len(existing)} records đang có[/cyan]\n")

    # 5. Phân loại
    to_create, to_update = [], []
    for v in videos:
        vid = str(v.get("video_id") or "").strip()
        if not vid or vid == "0":
            continue
        fld = build_fields(v)
        if vid in existing:
            to_update.append((existing[vid], fld))
        else:
            to_create.append({"fields": fld})

    console.print(f"5️⃣  Tạo mới [green]{len(to_create)}[/green] | Cập nhật [yellow]{len(to_update)}[/yellow]\n")

    # 6. Batch create
    created = 0
    if to_create:
        console.print(f"6️⃣  Tạo {len(to_create)} records...")
        for i in range(0, len(to_create), 500):
            chunk = to_create[i:i+500]
            client.create_records(BASE_TOKEN, table_id, chunk)
            created += len(chunk)
            console.print(f"   ✚ {created}/{len(to_create)}")
        console.print(f"   ✅ Xong {created}\n")

    # 7. Batch update
    updated = 0
    if to_update:
        console.print(f"7️⃣  Cập nhật {len(to_update)} records...")
        try:
            updated = batch_update(client, table_id, to_update)
        except LarkError as e:
            console.print(f"[yellow]⚠ batch_update lỗi ({e}), fallback từng cái...[/yellow]")
            for rec_id, fld in to_update:
                try:
                    client.update_record(BASE_TOKEN, table_id, rec_id, fld)
                    updated += 1
                except LarkError:
                    pass
        console.print(f"   ✅ Xong {updated}\n")

    console.rule("[bold green]HOÀN TẤT")
    console.print(f"   Tạo mới : [green]{created}[/green]  |  Cập nhật: [yellow]{updated}[/yellow]")
    console.print(f"   Mở Base : https://2sgroupvn.sg.larksuite.com/base/{BASE_TOKEN}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--list-shops", action="store_true")
    g.add_argument("--discover", action="store_true")
    g.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if args.list_shops:
        return cmd_list_shops()
    if args.discover:
        return cmd_discover()
    return cmd_sync(args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
