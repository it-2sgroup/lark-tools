#!/usr/bin/env python3
"""
MCP Server cho Lark Base — để Claude đọc/ghi thẳng vào Base thay vì qua script.

Chạy bằng stdio, Claude Code tự khởi động qua .mcp.json ở gốc repo.
Credentials lấy từ lark-tools/.env (tenant token), KHÔNG nằm trong .mcp.json.

Thiết kế: tool theo công việc chứ không theo endpoint API — ít tool, mỗi tool
trả về text đã format gọn để không đốt context.
"""

from __future__ import annotations

import functools
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

# Cho phép chạy trực tiếp bằng đường dẫn tuyệt đối (Claude Code khởi động kiểu này)
sys.path.insert(0, str(Path(__file__).resolve().parent))

REPO_DIR = Path(__file__).resolve().parent.parent

# Neo .env theo đường dẫn tuyệt đối — không phụ thuộc cwd như các script cũ
_env_file = os.getenv("LARK_ENV_FILE") or str(REPO_DIR / ".env")
load_dotenv(_env_file)

try:
    # MCP SDK >= 2.0
    from mcp.server import MCPServer as _Server  # noqa: E402
except ImportError:  # pragma: no cover - SDK 1.x
    from mcp.server.fastmcp import FastMCP as _Server  # noqa: E402

import lark_fields as lf  # noqa: E402
from lark_client import LarkClient, LarkError  # noqa: E402

mcp = _Server(
    "lark-base",
    instructions=(
        "Đọc và ghi dữ liệu trên Lark Base (Bitable) của SISMO/SOVA.\n"
        "Quy trình chuẩn: lark_list_bases → lark_base_overview → lark_table_schema "
        "→ rồi mới đọc/ghi.\n"
        "Luôn xem schema trước khi ghi để lấy đúng tên cột.\n"
        "Tool xoá mặc định chỉ xem trước; chỉ đặt confirm=True sau khi người dùng "
        "đã đồng ý bằng lời."
    ),
)

BASES_FILE = REPO_DIR / "bases.json"
BACKUP_DIR = REPO_DIR / "backups"
REPORT_DIR = REPO_DIR / "reports"

MAX_CELL = 120  # cắt bớt nội dung ô để không nổ context
MAX_ROWS_DEFAULT = 20

_client: LarkClient | None = None
_registry: dict[str, Any] | None = None
_schema_cache: dict[tuple[str, str], list[dict]] = {}


# ────────────────────────────────────────────────
# Xử lý lỗi: đổi mã lỗi Lark thành câu người đọc hiểu được
# ────────────────────────────────────────────────

ERROR_HINTS: dict[int, str] = {
    1002: "Base/bảng này đã bị xoá trên Lark.",
    91402: "Không tìm thấy — kiểm tra lại app_token hoặc table_id.",
    99991400: "Bị giới hạn tần suất gọi API. Chờ chút rồi thử lại.",
    99992402: (
        "Cấu hình cột không hợp lệ. Hay gặp nhất: cột tiền tệ phải là "
        'type=2 kèm ui_type="Currency", không phải type 1101.'
    ),
    1254005: "App chưa có quyền trên Base này — vào UI Lark thêm app "
    "`KOC Booking Tools` làm Collaborator.",
    1254045: "Tên cột không tồn tại. Gọi lark_table_schema để lấy tên cột chính xác.",
    1254003: "Kiểu dữ liệu truyền vào không khớp với kiểu của cột.",
    1254043: "record_id không tồn tại. Lấy lại record_id bằng lark_query_records.",
    1254046: "Không xoá được cột chính (Primary Field) của bảng.",
}


def safe_tool(fn):
    """Đăng ký tool, bọc sẵn xử lý lỗi.

    Không có lớp này thì lỗi API sẽ văng stack trace thô sang Claude, vừa khó
    đọc vừa tốn context.
    """

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except LarkError as exc:
            hint = ERROR_HINTS.get(exc.code, "")
            msg = f"❌ Lark báo lỗi [{exc.code}]: {exc.msg}"
            return f"{msg}\n💡 {hint}" if hint else msg
        except ValueError as exc:
            return f"❌ {exc}"
        except Exception as exc:  # noqa: BLE001 - tool không được phép làm sập server
            return f"❌ Lỗi không mong đợi ({type(exc).__name__}): {exc}"

    return mcp.tool()(wrapper)


# ────────────────────────────────────────────────
# Hạ tầng: client, registry, resolver
# ────────────────────────────────────────────────


def client() -> LarkClient:
    global _client
    if _client is None:
        _client = LarkClient()
    return _client


def registry() -> dict[str, Any]:
    global _registry
    if _registry is None:
        if BASES_FILE.exists():
            _registry = json.loads(BASES_FILE.read_text(encoding="utf-8"))
        else:
            _registry = {"bases": {}}
    return _registry


def _extract_token(text: str) -> str | None:
    """Bóc app_token từ URL Base. Token nằm sau /base/ hoặc /wiki/."""
    for marker in ("/base/", "/wiki/"):
        if marker in text:
            tail = text.split(marker, 1)[1]
            return tail.split("?")[0].split("/")[0].strip()
    return None


def resolve_base(base: str | None) -> tuple[str, dict[str, Any]]:
    """Nhận key/alias/tên/URL/app_token thô → (app_token, thông tin Base).

    Không tìm thấy trong registry thì coi như token thô để vẫn dùng được với
    Base mới chưa khai báo.
    """
    reg = registry()
    bases: dict[str, Any] = reg.get("bases", {})

    if not base:
        base = reg.get("default") or ""
        if not base:
            raise ValueError(
                "Chưa chỉ định Base và bases.json không có `default`. "
                "Gọi lark_list_bases() để xem danh sách."
            )

    raw = base.strip()

    # URL đầy đủ
    token = _extract_token(raw)
    if token:
        for info in bases.values():
            if info.get("app_token") == token:
                return token, info
        return token, {"name": "(chưa khai báo trong bases.json)", "production": True}

    needle = raw.lower()

    # Khớp key
    if raw in bases:
        return bases[raw]["app_token"], bases[raw]
    for key, info in bases.items():
        if key.lower() == needle:
            return info["app_token"], info

    # Khớp alias hoặc tên
    for info in bases.values():
        aliases = [a.lower() for a in info.get("aliases", [])]
        if needle in aliases or needle == info.get("name", "").lower():
            return info["app_token"], info

    # Khớp một phần trong tên
    matches = [i for i in bases.values() if needle in i.get("name", "").lower()]
    if len(matches) == 1:
        return matches[0]["app_token"], matches[0]
    if len(matches) > 1:
        names = ", ".join(m.get("name", "?") for m in matches)
        raise ValueError(f"'{base}' khớp nhiều Base: {names}. Nói rõ hơn giúp em.")

    # Token thô
    for info in bases.values():
        if info.get("app_token") == raw:
            return raw, info
    return raw, {"name": "(chưa khai báo trong bases.json)", "production": True}


def resolve_table(app_token: str, table: str) -> tuple[str, str]:
    """Nhận table_id hoặc tên bảng → (table_id, tên bảng)."""
    tables = client().list_tables(app_token)

    if table.startswith("tbl"):
        for t in tables:
            if t.get("table_id") == table:
                return table, t.get("name", "")
        return table, ""

    needle = table.strip().lower()

    for t in tables:
        if t.get("name", "").lower() == needle:
            return t["table_id"], t["name"]

    matches = [t for t in tables if needle in t.get("name", "").lower()]
    if len(matches) == 1:
        return matches[0]["table_id"], matches[0]["name"]
    if len(matches) > 1:
        names = ", ".join(f"{t['name']}" for t in matches)
        raise ValueError(f"'{table}' khớp nhiều bảng: {names}. Nói rõ hơn giúp em.")

    available = ", ".join(t.get("name", "?") for t in tables[:30])
    raise ValueError(f"Không thấy bảng '{table}'. Các bảng có trong Base: {available}")


def get_schema(app_token: str, table_id: str, refresh: bool = False) -> list[dict]:
    key = (app_token, table_id)
    if refresh or key not in _schema_cache:
        _schema_cache[key] = client().list_fields(app_token, table_id)
    return _schema_cache[key]


def type_map(app_token: str, table_id: str) -> dict[str, int]:
    """{tên cột: mã kiểu} — để format đúng cột Date khi hiển thị."""
    return {
        f.get("field_name", ""): f.get("type")
        for f in get_schema(app_token, table_id)
        if f.get("field_name")
    }


def md_table(rows: list[dict[str, str]], headers: list[str]) -> str:
    """Render list dict thành bảng markdown."""
    if not rows:
        return "_(không có dữ liệu)_"
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        cells = [str(row.get(h, "")).replace("\n", " ").replace("|", "\\|") for h in headers]
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def backup_table_files(app_token: str, table_id: str, table_name: str) -> tuple[Path, int]:
    """Backup toàn bộ bảng ra JSON (+ Excel nếu có pandas). Trả (đường dẫn json, số record)."""
    BACKUP_DIR.mkdir(exist_ok=True)
    fields = get_schema(app_token, table_id, refresh=True)
    # search thay vì iter_records: Formula/Lookup ra text đọc được, backup mới có giá trị
    records = list(client().search_records(app_token, table_id, page_size=500))

    slug = "".join(c if c.isalnum() or c in "-_" else "-" for c in table_name)[:60]
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    json_path = BACKUP_DIR / f"{app_token[:8]}--{slug}--{stamp}.json"

    json_path.write_text(
        json.dumps(
            {
                "app_token": app_token,
                "table_id": table_id,
                "table_name": table_name,
                "backed_up_at": stamp,
                "fields": fields,
                "records": records,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    try:
        import pandas as pd

        names = [f.get("field_name", "") for f in fields]
        types = {f.get("field_name", ""): f.get("type") for f in fields}
        rows = [lf.record_to_row(r, names, max_len=None, types=types) for r in records]
        pd.DataFrame(rows).to_excel(json_path.with_suffix(".xlsx"), index=False)
    except Exception:
        pass  # Excel là bonus, JSON mới là bản backup thật

    return json_path, len(records)


def guard(info: dict[str, Any], action: str) -> str:
    """Cảnh báo khi thao tác ghi/xoá trên Base production."""
    if info.get("production"):
        return f"\n\n⚠️ **{info.get('name')}** là Base PRODUCTION — {action} sẽ ảnh hưởng dữ liệu thật."
    return ""


# ────────────────────────────────────────────────
# Tool: đọc
# ────────────────────────────────────────────────


@safe_tool
def lark_list_bases() -> str:
    """Liệt kê các Lark Base đã khai báo và truy cập được.

    Luôn gọi tool này trước khi làm việc nếu chưa biết Base nào có sẵn.
    Tham số `base` của các tool khác nhận: key, alias, tên, URL Base, hoặc app_token.
    """
    reg = registry()
    bases: dict[str, Any] = reg.get("bases", {})
    if not bases:
        return "Chưa khai báo Base nào trong bases.json."

    lines = [f"**{len(bases)} Base** (mặc định: `{reg.get('default', '—')}`)\n"]
    rows = []
    for key, info in bases.items():
        rows.append(
            {
                "key": key,
                "Tên": info.get("name", ""),
                "Loại": "PRODUCTION" if info.get("production") else "nháp",
                "Mô tả": info.get("description", "")[:100],
            }
        )
    lines.append(md_table(rows, ["key", "Tên", "Loại", "Mô tả"]))
    lines.append(
        "\n_Base mới chưa có ở đây: đưa em URL Base, nhưng app `KOC Booking Tools` "
        "phải được thêm làm Collaborator trong UI Lark thì mới đọc được._"
    )
    return "\n".join(lines)


@safe_tool
def lark_base_overview(base: str = "", count_records: bool = True) -> str:
    """Xem toàn cảnh 1 Base: danh sách bảng, số cột, số record của từng bảng.

    Dùng tool này đầu tiên khi bắt đầu làm việc với một Base để biết có gì trong đó.

    Args:
        base: key/alias/tên/URL/app_token của Base. Bỏ trống = Base mặc định.
        count_records: False thì bỏ qua việc đếm record (nhanh hơn nhiều với Base lớn).
    """
    app_token, info = resolve_base(base)
    tables = client().list_tables(app_token)

    rows = []
    for t in tables:
        tid, tname = t["table_id"], t.get("name", "")
        fields = get_schema(app_token, tid)
        n_rec = ""
        if count_records:
            n_rec = str(sum(1 for _ in client().iter_records(app_token, tid, page_size=500)))
        rows.append(
            {"Bảng": tname, "table_id": tid, "Số cột": str(len(fields)), "Số record": n_rec}
        )

    headers = ["Bảng", "table_id", "Số cột"] + (["Số record"] if count_records else [])
    return (
        f"# {info.get('name')}\n"
        f"`app_token={app_token}` · {len(tables)} bảng\n\n"
        + md_table(rows, headers)
    )


@safe_tool
def lark_table_schema(table: str, base: str = "") -> str:
    """Xem cấu trúc 1 bảng: tên cột, kiểu dữ liệu, cột nào chỉ đọc.

    Gọi tool này trước khi ghi dữ liệu để biết tên cột chính xác và kiểu của nó.

    Args:
        table: tên bảng hoặc table_id.
        base: key/alias/tên/URL/app_token của Base. Bỏ trống = Base mặc định.
    """
    app_token, info = resolve_base(base)
    table_id, table_name = resolve_table(app_token, table)
    fields = get_schema(app_token, table_id, refresh=True)

    rows = []
    for f in fields:
        ftype = f.get("type")
        note = []
        if ftype in lf.READONLY_TYPES:
            note.append("chỉ đọc")
        if f.get("is_primary"):
            note.append("cột chính")
        prop = f.get("property") or {}
        if prop.get("options"):
            opts = [o.get("name", "") for o in prop["options"][:8]]
            note.append("chọn: " + ", ".join(opts))
        if prop.get("currency_code"):
            note.append(f"tiền tệ {prop['currency_code']}")

        # ui_type phân biệt Number thường với Currency/Percent/Rating
        ui = f.get("ui_type")
        kind = lf.type_name(ftype)
        if ui and ui != kind:
            kind = f"{kind} ({ui})"

        rows.append(
            {
                "Cột": f.get("field_name", ""),
                "Kiểu": kind,
                "field_id": f.get("field_id", ""),
                "Ghi chú": "; ".join(note),
            }
        )

    return (
        f"# {table_name}\n"
        f"Base: {info.get('name')} · `table_id={table_id}` · {len(fields)} cột\n\n"
        + md_table(rows, ["Cột", "Kiểu", "field_id", "Ghi chú"])
    )


@safe_tool
def lark_query_records(
    table: str,
    base: str = "",
    limit: int = MAX_ROWS_DEFAULT,
    fields: str = "",
    filter_json: str = "",
    view: str = "",
) -> str:
    """Đọc record từ một bảng, có thể lọc phía server.

    Args:
        table: tên bảng hoặc table_id.
        base: key/alias/tên/URL/app_token của Base. Bỏ trống = Base mặc định.
        limit: số record tối đa trả về (mặc định 20). Cần nhiều hơn 200 thì
            nên dùng lark_backup_table để xuất file thay vì đọc vào hội thoại.
        fields: danh sách cột cần lấy, cách nhau bởi dấu phẩy. Bỏ trống = tất cả.
            Nên chỉ định để kết quả gọn.
        filter_json: điều kiện lọc dạng JSON, ví dụ:
            {"conjunction":"and","conditions":[
              {"field_name":"Trạng thái","operator":"is","value":["Đã thanh toán"]}]}
            operator: is, isNot, contains, doesNotContain, isEmpty, isNotEmpty,
            isGreater, isLess. Giá trị luôn bọc trong list.
        view: tên/id view nếu muốn theo thứ tự và bộ lọc của view đó.
    """
    app_token, info = resolve_base(base)
    table_id, table_name = resolve_table(app_token, table)

    field_list = [f.strip() for f in fields.split(",") if f.strip()] or None

    cond = None
    if filter_json.strip():
        try:
            cond = json.loads(filter_json)
        except json.JSONDecodeError as exc:
            return f"❌ filter_json không phải JSON hợp lệ: {exc}"

    # Luôn dùng endpoint search: nó trả giá trị Formula/Lookup dạng text đọc được,
    # còn endpoint records thường chỉ trả về id nội bộ (opt...).
    records: list[dict] = []
    iterator = client().search_records(
        app_token,
        table_id,
        filter_cond=cond,
        field_names=field_list,
        view_id=view or None,
    )

    for rec in iterator:
        records.append(rec)
        if len(records) >= limit:
            break

    if not records:
        return f"Bảng **{table_name}** không có record nào khớp điều kiện."

    if field_list:
        headers = field_list
    else:
        headers = [f.get("field_name", "") for f in get_schema(app_token, table_id)]
        headers = [h for h in headers if h][:12]  # tránh bảng quá rộng

    types = type_map(app_token, table_id)
    rows = [lf.record_to_row(r, headers, max_len=MAX_CELL, types=types) for r in records]

    note = ""
    if len(records) >= limit:
        note = f"\n\n_Đã dừng ở {limit} record (giới hạn `limit`). Có thể còn nữa._"
    if not field_list:
        note += "\n\n_Đang hiện tối đa 12 cột đầu — dùng `fields` để chọn cột cụ thể._"

    return (
        f"# {table_name} — {len(records)} record\n"
        f"Base: {info.get('name')}\n\n"
        + md_table(rows, ["record_id"] + headers)
        + note
    )


# ────────────────────────────────────────────────
# Tool: ghi
# ────────────────────────────────────────────────


@safe_tool
def lark_create_records(table: str, records_json: str, base: str = "") -> str:
    """Thêm record mới vào bảng (nhiều record 1 lần, tối đa 1000).

    Gọi lark_table_schema trước để biết tên cột chính xác. Không ghi được vào
    cột chỉ đọc (Formula, Lookup, CreatedTime, ModifiedUser...).

    Args:
        table: tên bảng hoặc table_id.
        records_json: JSON list các bộ giá trị, ví dụ:
            [{"Tên KOC":"An","Follower":10000},{"Tên KOC":"Bình","Follower":25000}]
            Date truyền epoch milliseconds. Multi-select truyền list.
        base: key/alias/tên/URL/app_token của Base. Bỏ trống = Base mặc định.
    """
    app_token, info = resolve_base(base)
    table_id, table_name = resolve_table(app_token, table)

    try:
        items = json.loads(records_json)
    except json.JSONDecodeError as exc:
        return f"❌ records_json không phải JSON hợp lệ: {exc}"
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list) or not items:
        return "❌ records_json phải là list các dict giá trị cột."

    payload = [{"fields": it.get("fields", it)} for it in items]
    result = client().create_records(app_token, table_id, payload)
    created = result.get("records") or []

    return (
        f"✅ Đã thêm **{len(created)}** record vào **{table_name}**.\n"
        f"record_id: {', '.join(r.get('record_id', '') for r in created[:10])}"
        + ("..." if len(created) > 10 else "")
        + guard(info, "thêm record")
    )


@safe_tool
def lark_update_records(table: str, updates_json: str, base: str = "") -> str:
    """Sửa giá trị của các record đã có (nhiều record 1 lần, tối đa 1000).

    Args:
        table: tên bảng hoặc table_id.
        updates_json: JSON list, mỗi phần tử có record_id và các cột cần sửa:
            [{"record_id":"recXXX","fields":{"Trạng thái":"Đã thanh toán"}}]
            Lấy record_id từ lark_query_records.
        base: key/alias/tên/URL/app_token của Base. Bỏ trống = Base mặc định.
    """
    app_token, info = resolve_base(base)
    table_id, table_name = resolve_table(app_token, table)

    try:
        items = json.loads(updates_json)
    except json.JSONDecodeError as exc:
        return f"❌ updates_json không phải JSON hợp lệ: {exc}"
    if isinstance(items, dict):
        items = [items]

    bad = [i for i in items if not i.get("record_id")]
    if bad:
        return f"❌ {len(bad)} phần tử thiếu `record_id`."

    result = client().batch_update_records(app_token, table_id, items)
    updated = result.get("records") or []
    return (
        f"✅ Đã sửa **{len(updated)}** record trong **{table_name}**."
        + guard(info, "sửa record")
    )


@safe_tool
def lark_create_field(
    table: str,
    field_name: str,
    field_type: int,
    property_json: str = "",
    ui_type: str = "",
    base: str = "",
) -> str:
    """Tạo cột mới trong bảng.

    Mã kiểu hay dùng: 1=Text, 2=Number, 3=Single-select, 4=Multi-select,
    5=Date, 7=Checkbox, 11=Person, 13=Phone, 15=URL, 17=Attachment,
    18=Link, 1103=Email.

    Tiền tệ / phần trăm / rating KHÔNG có mã kiểu riêng — chúng là Number (2)
    kèm ui_type tương ứng. Ví dụ cột tiền VND:
        field_type=2, ui_type="Currency", property_json={"currency_code":"VND","formatter":"0"}

    Args:
        table: tên bảng hoặc table_id.
        field_name: tên cột mới.
        field_type: mã kiểu (xem trên).
        property_json: cấu hình thêm dạng JSON:
            - Single/Multi-select: {"options":[{"name":"A"},{"name":"B"}]}
            - Number: {"formatter":"0"} (0 = số nguyên, "0.00" = 2 số lẻ)
            - Currency: {"currency_code":"VND","formatter":"0"}
            - Link (18): {"table_id":"tblXXX"}
        ui_type: kiểu hiển thị, chỉ dùng với Number: "Currency", "Percent",
            "Progress", "Rating". Bỏ trống = số thường.
        base: key/alias/tên/URL/app_token của Base. Bỏ trống = Base mặc định.
    """
    app_token, info = resolve_base(base)
    table_id, table_name = resolve_table(app_token, table)

    field: dict[str, Any] = {"field_name": field_name, "type": field_type}
    if property_json.strip():
        try:
            field["property"] = json.loads(property_json)
        except json.JSONDecodeError as exc:
            return f"❌ property_json không phải JSON hợp lệ: {exc}"
    if ui_type.strip():
        field["ui_type"] = ui_type.strip()

    prop = field.get("property") or {}
    if prop.get("currency_code") and field["type"] != 2:
        return (
            "❌ Cột tiền tệ phải là field_type=2 kèm ui_type=\"Currency\". "
            "Lark không có mã kiểu 1101 khi tạo cột."
        )
    if ui_type.strip() == "Currency" and not prop.get("currency_code"):
        return (
            '❌ ui_type="Currency" bắt buộc có property '
            '{"currency_code":"VND","formatter":"0"}.'
        )

    result = client().create_field(app_token, table_id, field)
    _schema_cache.pop((app_token, table_id), None)
    created = result.get("field") or {}
    shown = created.get("ui_type") or lf.type_name(field_type)
    return (
        f"✅ Đã tạo cột **{field_name}** ({shown}) trong **{table_name}**. "
        f"field_id=`{created.get('field_id', '')}`"
        + guard(info, "tạo cột")
    )


@safe_tool
def lark_create_table(name: str, base: str = "", fields_json: str = "") -> str:
    """Tạo bảng mới trong Base.

    Args:
        name: tên bảng mới.
        base: key/alias/tên/URL/app_token của Base. Bỏ trống = Base mặc định.
        fields_json: JSON list cột khởi tạo, ví dụ:
            [{"field_name":"Tên KOC","type":1},{"field_name":"Follower","type":2}]
    """
    app_token, info = resolve_base(base)

    fields = None
    if fields_json.strip():
        try:
            fields = json.loads(fields_json)
        except json.JSONDecodeError as exc:
            return f"❌ fields_json không phải JSON hợp lệ: {exc}"

    result = client().create_table(app_token, name, fields)
    return (
        f"✅ Đã tạo bảng **{name}** trong {info.get('name')}. "
        f"table_id=`{result.get('table_id', '')}`"
        + guard(info, "tạo bảng")
    )


# ────────────────────────────────────────────────
# Tool: xoá (có chốt chặn)
# ────────────────────────────────────────────────


@safe_tool
def lark_delete_records(
    table: str, record_ids: str, base: str = "", confirm: bool = False
) -> str:
    """XOÁ record khỏi bảng. KHÔNG hoàn tác được.

    Gọi lần đầu với confirm=False (mặc định) để xem trước chính xác những gì
    sắp mất. Chỉ đặt confirm=True sau khi người dùng đã đọc bản xem trước và
    đồng ý bằng lời. Khi xoá thật, bảng sẽ được backup tự động trước.

    Args:
        table: tên bảng hoặc table_id.
        record_ids: các record_id cách nhau bởi dấu phẩy.
        base: key/alias/tên/URL/app_token của Base. Bỏ trống = Base mặc định.
        confirm: True mới xoá thật.
    """
    app_token, info = resolve_base(base)
    table_id, table_name = resolve_table(app_token, table)

    ids = [r.strip() for r in record_ids.split(",") if r.strip()]
    if not ids:
        return "❌ Chưa có record_id nào."

    existing = {
        r["record_id"]: r for r in client().search_records(app_token, table_id, page_size=500)
    }
    found = [i for i in ids if i in existing]
    missing = [i for i in ids if i not in existing]

    if not confirm:
        headers = [f.get("field_name", "") for f in get_schema(app_token, table_id)][:5]
        types = type_map(app_token, table_id)
        rows = [
            lf.record_to_row(existing[i], headers, max_len=60, types=types) for i in found[:20]
        ]
        out = [
            f"## 🔍 XEM TRƯỚC — chưa xoá gì cả\n",
            f"Bảng **{table_name}** ({info.get('name')})",
            f"- Sẽ xoá: **{len(found)}** record",
            f"- Không tìm thấy: {len(missing)} ({', '.join(missing[:5])})" if missing else "",
            "",
            md_table(rows, ["record_id"] + headers),
            f"\n_(hiện {min(len(found), 20)}/{len(found)} record)_" if len(found) > 20 else "",
            "\n**Xoá thật thì gọi lại tool này với `confirm=True`.**",
            guard(info, "xoá record"),
        ]
        return "\n".join(x for x in out if x)

    if not found:
        return "Không có record nào tồn tại để xoá."

    backup_path, n = backup_table_files(app_token, table_id, table_name)

    deleted = 0
    for i in range(0, len(found), 500):
        chunk = found[i : i + 500]
        result = client().delete_records(app_token, table_id, chunk)
        deleted += sum(1 for r in (result.get("records") or []) if r.get("deleted"))

    REPORT_DIR.mkdir(exist_ok=True)
    log = REPORT_DIR / f"delete-records-{datetime.now():%Y%m%d-%H%M%S}.json"
    log.write_text(
        json.dumps(
            {
                "app_token": app_token,
                "table_id": table_id,
                "table_name": table_name,
                "deleted_ids": found,
                "backup": str(backup_path),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    return (
        f"🗑️ Đã xoá **{deleted}/{len(found)}** record khỏi **{table_name}**.\n"
        f"- Backup {n} record trước khi xoá: `{backup_path}`\n"
        f"- Log: `{log}`"
    )


@safe_tool
def lark_delete_fields(
    table: str, field_names: str, base: str = "", confirm: bool = False
) -> str:
    """XOÁ cột khỏi bảng, kèm toàn bộ dữ liệu trong cột đó. KHÔNG hoàn tác được.

    Gọi lần đầu với confirm=False (mặc định) để xem trước. Chỉ đặt confirm=True
    sau khi người dùng đã đồng ý bằng lời. Khi xoá thật sẽ backup bảng trước.

    Args:
        table: tên bảng hoặc table_id.
        field_names: tên các cột cách nhau bởi dấu phẩy.
        base: key/alias/tên/URL/app_token của Base. Bỏ trống = Base mặc định.
        confirm: True mới xoá thật.
    """
    app_token, info = resolve_base(base)
    table_id, table_name = resolve_table(app_token, table)

    wanted = [f.strip() for f in field_names.split(",") if f.strip()]
    schema = get_schema(app_token, table_id, refresh=True)
    by_name = {f.get("field_name", ""): f for f in schema}

    found = [(n, by_name[n]) for n in wanted if n in by_name]
    missing = [n for n in wanted if n not in by_name]

    if not confirm:
        rows = [
            {
                "Cột": n,
                "Kiểu": lf.type_name(f.get("type")),
                "field_id": f.get("field_id", ""),
                "Trạng thái": "cột chính — KHÔNG xoá được" if f.get("is_primary") else "sẽ xoá",
            }
            for n, f in found
        ]
        out = [
            "## 🔍 XEM TRƯỚC — chưa xoá gì cả\n",
            f"Bảng **{table_name}** ({info.get('name')})",
            f"- Sẽ xoá **{len(found)}** cột (mất toàn bộ dữ liệu trong các cột này)",
            f"- Không tìm thấy: {', '.join(missing)}" if missing else "",
            "",
            md_table(rows, ["Cột", "Kiểu", "field_id", "Trạng thái"]),
            "\n**Xoá thật thì gọi lại tool này với `confirm=True`.**",
            guard(info, "xoá cột"),
        ]
        return "\n".join(x for x in out if x)

    if not found:
        return f"Không thấy cột nào trong số: {', '.join(wanted)}"

    backup_path, n = backup_table_files(app_token, table_id, table_name)

    results, errors = [], []
    for name, f in found:
        try:
            client().delete_field(app_token, table_id, f["field_id"])
            results.append(name)
        except LarkError as exc:
            errors.append(f"{name}: {exc}")

    _schema_cache.pop((app_token, table_id), None)
    REPORT_DIR.mkdir(exist_ok=True)
    log = REPORT_DIR / f"delete-fields-{datetime.now():%Y%m%d-%H%M%S}.json"
    log.write_text(
        json.dumps(
            {"table_name": table_name, "deleted": results, "errors": errors,
             "backup": str(backup_path)},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    msg = (
        f"🗑️ Đã xoá **{len(results)}** cột khỏi **{table_name}**: {', '.join(results)}\n"
        f"- Backup {n} record trước khi xoá: `{backup_path}`\n"
        f"- Log: `{log}`"
    )
    if errors:
        msg += "\n\n❌ Lỗi:\n" + "\n".join(f"- {e}" for e in errors)
    return msg


# ────────────────────────────────────────────────
# Tool: tiện ích
# ────────────────────────────────────────────────


@safe_tool
def lark_backup_table(table: str, base: str = "") -> str:
    """Xuất toàn bộ 1 bảng ra file JSON + Excel trong thư mục backups/.

    Dùng khi cần dữ liệu lớn (hàng nghìn record) thay vì đọc vào hội thoại,
    hoặc để giữ bản sao an toàn trước khi sửa/xoá.

    Args:
        table: tên bảng hoặc table_id.
        base: key/alias/tên/URL/app_token của Base. Bỏ trống = Base mặc định.
    """
    app_token, _ = resolve_base(base)
    table_id, table_name = resolve_table(app_token, table)
    path, n = backup_table_files(app_token, table_id, table_name)
    xlsx = path.with_suffix(".xlsx")
    return (
        f"💾 Đã backup **{table_name}** — {n} record.\n"
        f"- JSON: `{path}`\n"
        + (f"- Excel: `{xlsx}`" if xlsx.exists() else "- Excel: (bỏ qua, thiếu pandas)")
    )


@safe_tool
def lark_send_message(text: str, chat_id: str = "") -> str:
    """Gửi tin nhắn text vào chat Lark (để gửi báo cáo).

    Args:
        text: nội dung tin nhắn.
        chat_id: id chat đích. Bỏ trống = dùng LARK_REPORT_CHAT_ID trong .env.
    """
    target = chat_id or os.getenv("LARK_REPORT_CHAT_ID", "")
    if not target:
        return (
            "❌ Chưa có chat_id. Truyền trực tiếp, hoặc điền LARK_REPORT_CHAT_ID "
            "vào lark-tools/.env (hiện đang để trống)."
        )
    result = client().send_text_message(target, text)
    return f"✅ Đã gửi tin nhắn. message_id=`{result.get('message_id', '')}`"


if __name__ == "__main__":
    mcp.run()
