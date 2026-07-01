"""
Sync video TikTok từ Supabase → Lark Base (bảng BK · Video).

Chạy thủ công:
    python3 src/sync_video_to_lark.py --list-shops   # xem shop_id có sẵn
    python3 src/sync_video_to_lark.py --discover      # xem tables Lark Base
    python3 src/sync_video_to_lark.py --dry-run       # preview, chưa ghi
    python3 src/sync_video_to_lark.py                 # sync thật

GitHub Actions: dùng workflow .github/workflows/sync-video.yml
Secrets cần: SUPABASE_PROJECT_REF, SUPABASE_DB_PASSWORD,
             LARK_APP_ID, LARK_APP_SECRET, SISMO_LARK_BASE_TOKEN
Tuỳ chọn:    SISMO_SHOP_ID (nếu không đặt → tự tìm shop không phải SAIZA)
"""
from __future__ import annotations

import argparse
import os
import ssl
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlparse

import pg8000.dbapi
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table as RichTable

sys.path.insert(0, str(Path(__file__).parent))
from lark_client import LarkClient, LarkError

load_dotenv()
console = Console()

# ─── Cấu hình từ env ──────────────────────────────────────────
SUPABASE_PROJECT_REF = os.getenv("SUPABASE_PROJECT_REF", "")
SUPABASE_DB_PASSWORD = os.getenv("SUPABASE_DB_PASSWORD", "")
SUPABASE_REGION      = os.getenv("SUPABASE_REGION", "ap-northeast-1")
DATABASE_URL         = os.getenv("DATABASE_URL", "")

SHOP_ID       = os.getenv("SISMO_SHOP_ID", "")
BASE_TOKEN    = os.getenv("SISMO_LARK_BASE_TOKEN", "UhsxwWoxeiRbujktKhQlAHCegIc")
VIDEO_TABLE   = os.getenv("SISMO_VIDEO_TABLE_NAME", "BK · Video")
SAIZA_SHOP_ID = "03e0aa81-3252-4d7a-b7f1-bc849516a744"   # bỏ qua khi tìm auto


# ─── DB helpers (pg8000, giống saiza-report-bot) ──────────────

def _insecure_ctx() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _connect():
    if DATABASE_URL:
        u = urlparse(DATABASE_URL)
        targets = [{"user": unquote(u.username or ""), "password": unquote(u.password or ""),
                    "host": u.hostname, "port": u.port or 5432,
                    "database": (u.path or "/postgres").lstrip("/") or "postgres"}]
    elif SUPABASE_PROJECT_REF and SUPABASE_DB_PASSWORD:
        ref, pw = SUPABASE_PROJECT_REF, SUPABASE_DB_PASSWORD
        hosts = [f"aws-{n}-{SUPABASE_REGION}.pooler.supabase.com" for n in (0, 1)]
        targets = [{"user": f"postgres.{ref}", "password": pw,
                    "host": h, "port": 5432, "database": "postgres"}
                   for h in hosts]
    else:
        raise RuntimeError(
            "Thiếu thông tin kết nối DB.\n"
            "Cần DATABASE_URL, hoặc SUPABASE_PROJECT_REF + SUPABASE_DB_PASSWORD trong .env."
        )

    last_err = None
    ssl_failed = False
    for t in targets:
        try:
            return pg8000.dbapi.connect(**t, ssl_context=ssl.create_default_context(), timeout=30)
        except ssl.SSLError as e:
            last_err, ssl_failed = e, True
        except Exception as e:
            last_err = e

    if ssl_failed:
        ctx = _insecure_ctx()
        for t in targets:
            try:
                return pg8000.dbapi.connect(**t, ssl_context=ctx, timeout=30)
            except Exception as e:
                last_err = e

    raise RuntimeError(f"Không kết nối được DB: {last_err}")


def _query(conn, sql: str, params=()) -> list[dict]:
    cur = conn.cursor()
    cur.execute(sql, params)
    cols = [c[0] for c in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    cur.close()
    return rows


def fetch_shops(conn) -> list[dict]:
    return _query(conn, "SELECT id::text, display_name, platform, status FROM shops ORDER BY display_name")


def auto_find_sismo_shop(conn) -> str | None:
    """Tìm shop đang active, platform TikTok, KHÔNG phải SAIZA."""
    rows = _query(
        conn,
        "SELECT id::text, display_name FROM shops "
        "WHERE platform='tiktok' AND status='active' AND id != %s "
        "ORDER BY display_name",
        (SAIZA_SHOP_ID,),
    )
    if not rows:
        return None
    if len(rows) == 1:
        console.print(f"   → Auto-detect shop: [cyan]{rows[0]['display_name']}[/cyan] ({rows[0]['id']})")
        return rows[0]["id"]
    # Nhiều hơn 1: ưu tiên tên chứa SISMO/SU
    for r in rows:
        name_upper = (r["display_name"] or "").upper()
        if "SISMO" in name_upper or r["id"].startswith("00000000-0000-0000-0000-000000000011"):
            console.print(f"   → Auto-detect shop: [cyan]{r['display_name']}[/cyan] ({r['id']})")
            return r["id"]
    # Lấy cái đầu tiên
    console.print(f"   → Auto-detect shop: [cyan]{rows[0]['display_name']}[/cyan] ({rows[0]['id']})")
    return rows[0]["id"]


def fetch_videos(conn, shop_id: str) -> list[dict]:
    return _query(
        conn,
        """
        SELECT video_id,
               username,
               title,
               posted_at,
               views,
               likes,
               gmv_attributed,
               sku_orders,
               items_sold
        FROM tiktok_videos
        WHERE shop_id = %s
        ORDER BY posted_at DESC NULLS LAST
        """,
        (shop_id,),
    )


# ─── Lark helpers ─────────────────────────────────────────────

def find_table_id(client: LarkClient, base_token: str, table_name: str) -> str | None:
    for t in client.list_tables(base_token):
        if t.get("name") == table_name:
            return t.get("table_id")
    return None


def auto_find_video_table(client: LarkClient, base_token: str) -> tuple[str | None, str | None]:
    """Tìm bảng video: ưu tiên tên cấu hình, rồi tìm theo từ khoá 'Video'."""
    tables = client.list_tables(base_token)
    # Khớp chính xác
    for t in tables:
        if t.get("name") == VIDEO_TABLE:
            return t.get("table_id"), t.get("name")
    # Tìm kiếm mềm
    for t in tables:
        if "video" in (t.get("name") or "").lower() or "Video" in (t.get("name") or ""):
            return t.get("table_id"), t.get("name")
    return None, None


def read_existing_map(client: LarkClient, base_token: str, table_id: str) -> dict[str, str]:
    """Map video_id → record_id từ Lark (để upsert)."""
    mapping: dict[str, str] = {}
    for rec in client.iter_records(base_token, table_id, page_size=500):
        vid = rec.get("fields", {}).get("Mã video") or rec.get("fields", {}).get("Video ID")
        if vid:
            mapping[str(vid)] = rec["record_id"]
    return mapping


def batch_update(client: LarkClient, base_token: str, table_id: str,
                 updates: list[tuple[str, dict]]) -> int:
    done = 0
    for i in range(0, len(updates), 500):
        chunk = updates[i:i + 500]
        payload = [{"record_id": r, "fields": f} for r, f in chunk]
        client._request(
            "POST",
            f"/open-apis/bitable/v1/apps/{base_token}/tables/{table_id}/records/batch_update",
            json={"records": payload},
        )
        done += len(chunk)
    return done


# ─── Chuyển đổi dữ liệu ───────────────────────────────────────

def to_ms(v) -> int | None:
    """Chuyển datetime/string → milliseconds epoch cho Lark."""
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
    username = v.get("username") or ""
    video_id = str(v.get("video_id") or "")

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

def cmd_list_shops() -> int:
    try:
        conn = _connect()
    except RuntimeError as e:
        console.print(f"[red]❌ {e}[/red]")
        return 1
    shops = fetch_shops(conn)
    conn.close()
    t = RichTable(title="Danh sách shops trong Supabase")
    t.add_column("shop_id", style="cyan", min_width=36)
    t.add_column("display_name")
    t.add_column("platform")
    t.add_column("status")
    for s in shops:
        t.add_row(s["id"], s["display_name"], s["platform"], s["status"])
    console.print(t)
    console.print("\n→ Điền UUID vào [bold]SISMO_SHOP_ID[/bold] trong .env hoặc GitHub Secret")
    return 0


def cmd_discover() -> int:
    client = LarkClient()
    tables = client.list_tables(BASE_TOKEN)
    if not tables:
        console.print(f"[yellow]Base [cyan]{BASE_TOKEN}[/cyan] không có bảng nào (hoặc thiếu quyền).[/yellow]")
        return 0
    t = RichTable(title=f"Tables trong Base {BASE_TOKEN}")
    t.add_column("table_id", style="cyan")
    t.add_column("name")
    for tb in tables:
        name = tb.get("name", "")
        mark = " ← 🎯 video" if ("video" in name.lower() or name == VIDEO_TABLE) else ""
        t.add_row(tb.get("table_id", ""), name + mark)
    console.print(t)
    console.print(f"\n→ Set [bold]SISMO_VIDEO_TABLE_NAME[/bold] nếu tên bảng khác '{VIDEO_TABLE}'")
    return 0


def cmd_sync(dry_run: bool) -> int:
    # 1. Kết nối DB
    console.rule("[bold cyan]SYNC VIDEO TIKTOK → LARK BASE SISMO")
    console.print("1️⃣  Kết nối Supabase...")
    try:
        conn = _connect()
    except RuntimeError as e:
        console.print(f"[red]❌ {e}[/red]")
        return 1

    # 2. Tìm / xác nhận shop_id
    shop_id = SHOP_ID
    if not shop_id:
        console.print("   SISMO_SHOP_ID không đặt → tự tìm...")
        shop_id = auto_find_sismo_shop(conn)
        if not shop_id:
            console.print("[red]❌ Không tìm thấy shop phù hợp. Đặt SISMO_SHOP_ID rõ ràng.[/red]")
            conn.close()
            return 1
    else:
        console.print(f"   Shop ID: [cyan]{shop_id}[/cyan]")

    console.print(f"   Base   : [cyan]{BASE_TOKEN}[/cyan]")
    console.print(f"   Chế độ : [yellow]{'DRY-RUN' if dry_run else 'LIVE'}[/yellow]\n")

    # 3. Lấy video
    console.print("2️⃣  Lấy video từ Supabase...")
    videos = fetch_videos(conn, shop_id)
    conn.close()
    console.print(f"   → [green]{len(videos)} video[/green]\n")

    if not videos:
        console.print("[yellow]Không có video nào. Kiểm tra lại shop_id.[/yellow]")
        return 0

    if dry_run:
        tbl = RichTable(title=f"Preview {min(len(videos), 20)}/{len(videos)} video")
        tbl.add_column("video_id", max_width=20, style="dim")
        tbl.add_column("username")
        tbl.add_column("posted_at")
        tbl.add_column("views", justify="right")
        tbl.add_column("gmv", justify="right")
        tbl.add_column("sku_orders", justify="right")
        for v in videos[:20]:
            pa = v.get("posted_at")
            pa_s = pa.strftime("%Y-%m-%d") if isinstance(pa, datetime) else str(pa or "")[:10]
            tbl.add_row(
                str(v.get("video_id") or "")[:18],
                v.get("username") or "",
                pa_s,
                str(v.get("views") or ""),
                str(v.get("gmv_attributed") or ""),
                str(v.get("sku_orders") or ""),
            )
        console.print(tbl)
        if len(videos) > 20:
            console.print(f"   ... và {len(videos) - 20} video khác")
        console.print("\n[yellow]DRY-RUN — chưa ghi Lark. Bỏ --dry-run để sync thật.[/yellow]")
        return 0

    # 4. Kết nối Lark, tìm bảng
    console.print("3️⃣  Kết nối Lark Base...")
    try:
        client = LarkClient()
        table_id, found_name = auto_find_video_table(client, BASE_TOKEN)
    except Exception as e:
        console.print(f"[red]❌ Lỗi Lark: {e}[/red]")
        return 1

    if not table_id:
        console.print(f"[red]❌ Không tìm thấy bảng video trong Base {BASE_TOKEN}[/red]")
        console.print("   Chạy --discover để xem tên bảng, đặt SISMO_VIDEO_TABLE_NAME.")
        return 1
    console.print(f"   → Bảng : [green]{found_name}[/green] ({table_id})\n")

    # 5. Đọc records hiện có
    console.print("4️⃣  Đọc records hiện có trong Lark...")
    existing = read_existing_map(client, BASE_TOKEN, table_id)
    console.print(f"   → [cyan]{len(existing)} records đang có[/cyan]\n")

    # 6. Phân loại create / update
    to_create: list[dict] = []
    to_update: list[tuple[str, dict]] = []
    for v in videos:
        vid = str(v.get("video_id") or "")
        if not vid:
            continue
        fields = build_fields(v)
        if vid in existing:
            to_update.append((existing[vid], fields))
        else:
            to_create.append({"fields": fields})

    console.print(f"5️⃣  Sẽ tạo [green]{len(to_create)}[/green] mới | "
                  f"cập nhật [yellow]{len(to_update)}[/yellow] có sẵn\n")

    # 7. Batch create
    created = 0
    if to_create:
        console.print(f"6️⃣  Tạo {len(to_create)} records...")
        for i in range(0, len(to_create), 500):
            chunk = to_create[i:i + 500]
            client.create_records(BASE_TOKEN, table_id, chunk)
            created += len(chunk)
            console.print(f"   ✚ {created}/{len(to_create)}")
        console.print(f"   ✅ Tạo xong {created}\n")

    # 8. Batch update
    updated = 0
    if to_update:
        console.print(f"7️⃣  Cập nhật {len(to_update)} records...")
        try:
            updated = batch_update(client, BASE_TOKEN, table_id, to_update)
        except LarkError as e:
            console.print(f"[yellow]⚠ batch_update lỗi ({e}), fallback từng record...[/yellow]")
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
    ap = argparse.ArgumentParser(description="Sync video TikTok → Lark Base SISMO")
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--list-shops", action="store_true", help="Xem shop_id trong Supabase")
    grp.add_argument("--discover", action="store_true", help="Xem tables trong SISMO Lark Base")
    grp.add_argument("--dry-run", action="store_true", help="Preview, chưa ghi Lark")
    args = ap.parse_args()

    if args.list_shops:
        return cmd_list_shops()
    if args.discover:
        return cmd_discover()
    return cmd_sync(dry_run=args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
