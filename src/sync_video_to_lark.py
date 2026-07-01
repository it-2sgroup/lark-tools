"""
Sync video TikTok từ Supabase → Lark Base (bảng BK · Video).

Cách dùng:
    python3 src/sync_video_to_lark.py --list-shops   # xem shop_id có sẵn trong DB
    python3 src/sync_video_to_lark.py --discover      # xem tables trong SISMO Lark Base
    python3 src/sync_video_to_lark.py --dry-run       # in preview, chưa ghi Lark
    python3 src/sync_video_to_lark.py                 # sync thật

Env vars (thêm vào .env):
    LARK_APP_ID / LARK_APP_SECRET      - Lark app credentials (đã có)
    SUPABASE_URL                        - https://<ref>.supabase.co
    SUPABASE_SERVICE_ROLE_KEY           - service_role key (bypass RLS)
    SISMO_SHOP_ID                       - UUID của shop trong bảng shops
    SISMO_LARK_BASE_TOKEN               - app_token Lark Base đích
                                          (mặc định: UhsxwWoxeiRbujktKhQlAHCegIc)
    SISMO_VIDEO_TABLE_NAME              - tên bảng Video (mặc định: BK · Video)
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table as RichTable

sys.path.insert(0, str(Path(__file__).parent))
from lark_client import LarkClient, LarkError

load_dotenv()
console = Console()

# ─── Cấu hình từ env ──────────────────────────────────────────
SUPABASE_URL  = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY  = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
SHOP_ID       = os.getenv("SISMO_SHOP_ID", "")
BASE_TOKEN    = os.getenv("SISMO_LARK_BASE_TOKEN", "UhsxwWoxeiRbujktKhQlAHCegIc")
VIDEO_TABLE   = os.getenv("SISMO_VIDEO_TABLE_NAME", "BK · Video")
BATCH_SIZE    = 500   # Lark giới hạn 500 records/lần
SUPA_PAGE     = 1000  # Supabase REST page size


# ─── Supabase REST helpers ─────────────────────────────────────

def _supa_headers() -> dict:
    return {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _supa_get(path: str, params: dict | None = None, extra_headers: dict | None = None) -> list:
    url = f"{SUPABASE_URL}/rest/v1/{path}"
    hdrs = {**_supa_headers(), **(extra_headers or {})}
    resp = requests.get(url, params=params, headers=hdrs, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    return data if isinstance(data, list) else []


def fetch_shops() -> list[dict]:
    """Liệt kê tất cả shop trong DB (dùng --list-shops)."""
    return _supa_get(
        "shops",
        params={"select": "id,display_name,platform,status"},
    )


def fetch_videos(shop_id: str) -> list[dict]:
    """Lấy tất cả video của shop từ Supabase (tự phân trang)."""
    fields = ",".join([
        "video_id", "username", "title", "posted_at",
        "views", "likes", "gmv_attributed", "sku_orders", "items_sold",
    ])
    rows: list[dict] = []
    offset = 0
    while True:
        batch = _supa_get(
            "tiktok_videos",
            params={
                "shop_id": f"eq.{shop_id}",
                "select": fields,
                "order": "posted_at.desc",
                "limit": SUPA_PAGE,
                "offset": offset,
            },
        )
        rows.extend(batch)
        if len(batch) < SUPA_PAGE:
            break
        offset += SUPA_PAGE
    return rows


# ─── Lark helpers ─────────────────────────────────────────────

def find_table_id(client: LarkClient, base_token: str, table_name: str) -> str | None:
    for t in client.list_tables(base_token):
        if t.get("name") == table_name:
            return t.get("table_id")
    return None


def read_existing_map(client: LarkClient, base_token: str, table_id: str) -> dict[str, str]:
    """Map video_id → record_id từ Lark (để upsert)."""
    mapping: dict[str, str] = {}
    for rec in client.iter_records(base_token, table_id, page_size=500):
        vid = rec.get("fields", {}).get("Mã video")
        if vid:
            mapping[str(vid)] = rec["record_id"]
    return mapping


def batch_update(client: LarkClient, base_token: str, table_id: str,
                 updates: list[tuple[str, dict]]) -> int:
    """Batch update nhiều records (tối đa BATCH_SIZE/lần)."""
    done = 0
    for i in range(0, len(updates), BATCH_SIZE):
        chunk = updates[i:i + BATCH_SIZE]
        payload = [{"record_id": rec_id, "fields": fields} for rec_id, fields in chunk]
        client._request(
            "POST",
            f"/open-apis/bitable/v1/apps/{base_token}/tables/{table_id}/records/batch_update",
            json={"records": payload},
        )
        done += len(chunk)
    return done


# ─── Chuyển đổi dữ liệu ───────────────────────────────────────

def to_ms(dt_str: str | None) -> int | None:
    """ISO timestamp → milliseconds epoch cho Lark datetime field."""
    if not dt_str:
        return None
    try:
        dt = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
        return int(dt.timestamp() * 1000)
    except Exception:
        return None


def build_fields(v: dict) -> dict:
    """Chuyển 1 row tiktok_videos → dict fields Lark Bitable."""
    username = v.get("username") or ""
    video_id = v.get("video_id") or ""

    fields: dict = {
        "Mã video": video_id,
        "Video ID": video_id,
        "Nguồn số liệu": "Tự động",
        "Cập nhật lúc": int(time.time() * 1000),
    }

    if username and video_id:
        url = f"https://www.tiktok.com/@{username}/video/{video_id}"
        fields["Link video"] = {"link": url, "text": url}

    posted_ms = to_ms(v.get("posted_at"))
    if posted_ms is not None:
        fields["Ngày đăng"] = posted_ms

    if v.get("views") is not None:
        fields["View"] = int(v["views"])

    gmv = v.get("gmv_attributed")
    if gmv is not None:
        fields["Doanh số"] = float(gmv)

    orders = v.get("sku_orders") if v.get("sku_orders") is not None else v.get("items_sold")
    if orders is not None:
        fields["Số đơn"] = int(orders)

    if v.get("likes") is not None:
        fields["Likes"] = int(v["likes"])

    return fields


# ─── Các lệnh ─────────────────────────────────────────────────

def cmd_list_shops():
    if not SUPABASE_URL or not SUPABASE_KEY:
        console.print("[red]❌ Thiếu SUPABASE_URL hoặc SUPABASE_SERVICE_ROLE_KEY[/red]")
        return 1
    shops = fetch_shops()
    if not shops:
        console.print("[yellow]Không tìm thấy shop nào trong DB.[/yellow]")
        return 0
    t = RichTable(title="Danh sách shops trong Supabase")
    t.add_column("shop_id (UUID)", style="cyan", min_width=36)
    t.add_column("display_name")
    t.add_column("platform")
    t.add_column("status")
    for s in shops:
        t.add_row(s.get("id", ""), s.get("display_name", ""),
                  s.get("platform", ""), s.get("status", ""))
    console.print(t)
    console.print("\n→ Copy UUID cần dùng vào [bold]SISMO_SHOP_ID[/bold] trong .env")
    return 0


def cmd_discover():
    client = LarkClient()
    tables = client.list_tables(BASE_TOKEN)
    if not tables:
        console.print(f"[yellow]Base [cyan]{BASE_TOKEN}[/cyan] không có bảng nào (hoặc không có quyền).[/yellow]")
        return 0
    t = RichTable(title=f"Bảng trong Base {BASE_TOKEN}")
    t.add_column("table_id", style="cyan")
    t.add_column("name")
    for tb in tables:
        name = tb.get("name", "")
        mark = " ← 🎯 sẽ dùng" if name == VIDEO_TABLE else ""
        t.add_row(tb.get("table_id", ""), name + mark)
    console.print(t)
    console.print(f"\n→ Bảng đích: [bold]{VIDEO_TABLE}[/bold]  "
                  f"(đổi qua env [bold]SISMO_VIDEO_TABLE_NAME[/bold] nếu cần)")
    return 0


def cmd_sync(dry_run: bool) -> int:
    # Kiểm tra config
    missing = []
    if not SUPABASE_URL:
        missing.append("SUPABASE_URL")
    if not SUPABASE_KEY:
        missing.append("SUPABASE_SERVICE_ROLE_KEY")
    if not SHOP_ID:
        missing.append("SISMO_SHOP_ID  (chạy --list-shops để tìm)")
    if missing:
        console.print("[red]❌ Thiếu env vars:[/red] " + ", ".join(missing))
        return 1

    console.rule("[bold cyan]SYNC VIDEO TIKTOK → LARK BASE")
    console.print(f"   Shop    : [cyan]{SHOP_ID}[/cyan]")
    console.print(f"   Base    : [cyan]{BASE_TOKEN}[/cyan]")
    console.print(f"   Bảng    : [cyan]{VIDEO_TABLE}[/cyan]")
    console.print(f"   Chế độ  : [yellow]{'DRY-RUN (chỉ xem, chưa ghi)' if dry_run else 'LIVE — ghi vào Lark'}[/yellow]\n")

    # 1. Lấy video từ Supabase
    console.print("1️⃣  Lấy dữ liệu video từ Supabase...")
    try:
        videos = fetch_videos(SHOP_ID)
    except Exception as e:
        console.print(f"[red]❌ Lỗi kết nối Supabase: {e}[/red]")
        return 1
    console.print(f"   → [green]{len(videos)} video[/green]\n")

    if not videos:
        console.print("[yellow]Không có video nào cho shop này.[/yellow]")
        console.print("   Kiểm tra lại SISMO_SHOP_ID hoặc chạy --list-shops.")
        return 0

    if dry_run:
        preview = RichTable(title=f"Preview: {min(len(videos), 20)} / {len(videos)} video")
        preview.add_column("video_id", max_width=20, style="dim")
        preview.add_column("username")
        preview.add_column("posted_at")
        preview.add_column("views", justify="right")
        preview.add_column("gmv_attributed", justify="right")
        preview.add_column("sku_orders", justify="right")
        for v in videos[:20]:
            preview.add_row(
                (v.get("video_id") or "")[:18],
                v.get("username") or "",
                (v.get("posted_at") or "")[:10],
                str(v.get("views") or ""),
                str(v.get("gmv_attributed") or ""),
                str(v.get("sku_orders") or ""),
            )
        console.print(preview)
        if len(videos) > 20:
            console.print(f"   ... và {len(videos) - 20} video khác")
        console.print("\n[yellow]DRY-RUN — chưa ghi vào Lark. Bỏ --dry-run để sync thật.[/yellow]")
        return 0

    # 2. Kết nối Lark và tìm bảng
    console.print("2️⃣  Kết nối Lark Base...")
    try:
        client = LarkClient()
        table_id = find_table_id(client, BASE_TOKEN, VIDEO_TABLE)
    except Exception as e:
        console.print(f"[red]❌ Lỗi kết nối Lark: {e}[/red]")
        return 1

    if not table_id:
        console.print(f"[red]❌ Không tìm thấy bảng '{VIDEO_TABLE}' trong Base {BASE_TOKEN}[/red]")
        console.print("   Chạy --discover để xem danh sách bảng, hoặc đặt SISMO_VIDEO_TABLE_NAME.")
        return 1
    console.print(f"   → table_id: [green]{table_id}[/green]\n")

    # 3. Đọc records hiện có
    console.print("3️⃣  Đọc records hiện có trong Lark...")
    existing = read_existing_map(client, BASE_TOKEN, table_id)
    console.print(f"   → [cyan]{len(existing)} records hiện có[/cyan]\n")

    # 4. Phân loại create / update
    to_create: list[dict] = []
    to_update: list[tuple[str, dict]] = []
    for v in videos:
        vid = v.get("video_id") or ""
        if not vid:
            continue
        fields = build_fields(v)
        if vid in existing:
            to_update.append((existing[vid], fields))
        else:
            to_create.append({"fields": fields})

    console.print(f"4️⃣  Phân loại: tạo mới [green]{len(to_create)}[/green] | "
                  f"cập nhật [yellow]{len(to_update)}[/yellow]\n")

    # 5. Batch create
    created = 0
    if to_create:
        console.print(f"5️⃣  Tạo {len(to_create)} records mới...")
        for i in range(0, len(to_create), BATCH_SIZE):
            chunk = to_create[i:i + BATCH_SIZE]
            client.create_records(BASE_TOKEN, table_id, chunk)
            created += len(chunk)
            console.print(f"   ✚ {created}/{len(to_create)}")
        console.print(f"   ✅ Tạo xong {created}\n")

    # 6. Batch update
    updated = 0
    if to_update:
        console.print(f"6️⃣  Cập nhật {len(to_update)} records...")
        try:
            updated = batch_update(client, BASE_TOKEN, table_id, to_update)
            console.print(f"   ✅ Cập nhật xong {updated}\n")
        except LarkError as e:
            console.print(f"[yellow]⚠ Batch update lỗi ({e}), thử update từng record...[/yellow]")
            for rec_id, fields in to_update:
                try:
                    client.update_record(BASE_TOKEN, table_id, rec_id, fields)
                    updated += 1
                except LarkError as ee:
                    console.print(f"   [red]✗ {rec_id}: {ee}[/red]")
            console.print(f"   ✅ Cập nhật xong {updated}\n")

    console.rule("[bold green]HOÀN TẤT")
    console.print(f"   Tạo mới : [green]{created}[/green]")
    console.print(f"   Cập nhật: [yellow]{updated}[/yellow]")
    console.print(f"   Mở Base : https://2sgroupvn.sg.larksuite.com/base/{BASE_TOKEN}")
    return 0


# ─── Entry point ──────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(
        description="Sync video TikTok từ Supabase → Lark Base (BK · Video)"
    )
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--list-shops", action="store_true",
                     help="Xem danh sách shop_id trong Supabase")
    grp.add_argument("--discover", action="store_true",
                     help="Xem danh sách bảng trong SISMO Lark Base")
    grp.add_argument("--dry-run", action="store_true",
                     help="In preview video, chưa ghi vào Lark")
    args = ap.parse_args()

    if args.list_shops:
        return cmd_list_shops()
    if args.discover:
        return cmd_discover()
    return cmd_sync(dry_run=args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
