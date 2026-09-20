"""
Helper dùng chung để đọc/ghi giá trị field của Lark Bitable.

Trước đây logic này bị copy ~15 chỗ trong các script (format_cell, flatten_value,
extract_text, to_strs...). Module này là nguồn chuẩn duy nhất.

Giá trị field từ Lark API có nhiều dạng:
- Text/Number/Checkbox  → scalar
- Rich text, Person, Link, Attachment → list[dict] với key `text`/`name`/`link`
- Date/DateTime → int (epoch milliseconds)
- Formula/Lookup → lồng nhiều tầng
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

# Múi giờ VN — Lark trả timestamp UTC
TZ_VN = timezone(timedelta(hours=7))

# Map field type code → tên đọc được
TYPE_NAMES: dict[int, str] = {
    1: "Text",
    2: "Number",
    3: "Single-select",
    4: "Multi-select",
    5: "Date",
    7: "Checkbox",
    11: "Person",
    13: "Phone",
    15: "URL",
    17: "Attachment",
    18: "Link",
    19: "Lookup",
    20: "Formula",
    21: "Duplex-link",
    22: "Location",
    23: "Group-chat",
    99: "Barcode",
    1001: "CreatedTime",
    1002: "ModifiedTime",
    1003: "CreatedUser",
    1004: "ModifiedUser",
    1005: "AutoNumber",
    1100: "Progress",
    1101: "Currency",
    1102: "Rating",
    1103: "Email",
}

# Field type chỉ đọc — không ghi được qua API
READONLY_TYPES = {19, 20, 1001, 1002, 1003, 1004, 1005}

# Thứ tự ưu tiên khi bóc text ra khỏi dict của Lark
_TEXT_KEYS = ("text", "name", "en_name", "value", "link", "file_token")


def type_name(code: int | None) -> str:
    """Tên đọc được của field type. Trả `Type-<code>` nếu chưa biết."""
    if code is None:
        return "Unknown"
    return TYPE_NAMES.get(code, f"Type-{code}")


def to_text(value: Any, max_len: int | None = None, sep: str = " | ") -> str:
    """Chuyển giá trị field bất kỳ thành text đọc được.

    Đệ quy qua list/dict lồng nhau. Trả chuỗi rỗng nếu value là None.
    """
    out = _to_text(value, sep)
    if max_len and len(out) > max_len:
        return out[: max_len - 1] + "…"
    return out


def _to_text(value: Any, sep: str) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "✓" if value else ""
    if isinstance(value, (int, float, str)):
        return str(value)
    if isinstance(value, list):
        parts = [_to_text(v, sep) for v in value]
        return sep.join(p for p in parts if p)
    if isinstance(value, dict):
        for key in _TEXT_KEYS:
            if key in value and value[key] not in (None, ""):
                return _to_text(value[key], sep)
        # Formula/Lookup bọc giá trị thật trong `value`
        return _to_text(list(value.values()), sep)
    return str(value)


def to_date(value: Any) -> datetime | None:
    """Epoch milliseconds của Lark → datetime theo giờ VN. None nếu không parse được."""
    if value is None or value == "":
        return None
    if isinstance(value, list) and value:
        value = value[0]
    if isinstance(value, dict):
        value = value.get("value") or value.get("text")
    try:
        ms = int(value)
    except (TypeError, ValueError):
        return None
    if ms <= 0:
        return None
    return datetime.fromtimestamp(ms / 1000, tz=TZ_VN)


def to_date_str(value: Any, fmt: str = "%Y-%m-%d") -> str:
    """Date field → chuỗi ngày. Rỗng nếu không có giá trị."""
    dt = to_date(value)
    return dt.strftime(fmt) if dt else ""


def person_names(value: Any) -> list[str]:
    """Person / CreatedUser / ModifiedUser → danh sách tên.

    Lưu ý: Person field do user tự điền thường TRỐNG trên các Base bên mình —
    dùng ModifiedUser để biết ai đụng vào record.
    """
    if not value:
        return []
    items = value if isinstance(value, list) else [value]
    names: list[str] = []
    for item in items:
        if isinstance(item, dict):
            name = item.get("name") or item.get("en_name") or item.get("email") or ""
        else:
            name = str(item)
        if name:
            names.append(name)
    return names


def link_record_ids(value: Any) -> list[str]:
    """Link / Duplex-link field → danh sách record_id được liên kết."""
    if not value:
        return []
    if isinstance(value, dict):
        ids = value.get("link_record_ids") or value.get("record_ids") or []
        return [str(i) for i in ids]
    if isinstance(value, list):
        out: list[str] = []
        for item in value:
            if isinstance(item, dict):
                rid = item.get("record_id") or item.get("id")
                if rid:
                    out.append(str(rid))
            elif isinstance(item, str):
                out.append(item)
        return out
    return []


def is_empty(value: Any) -> bool:
    """Field có được coi là rỗng không (list rỗng, chuỗi trắng, None đều tính là rỗng)."""
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def fmt_num(n: float | int | None, decimals: int = 0) -> str:
    """Format số kiểu VN: dấu chấm ngăn nghìn (1.234.567)."""
    if n is None:
        return ""
    formatted = f"{n:,.{decimals}f}"
    # Đổi , ↔ . theo quy ước VN
    return formatted.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


# Field type chứa thời gian — cần format thay vì in số epoch
DATE_TYPES = {5, 1001, 1002}


def format_value(value: Any, field_type: int | None = None, max_len: int | None = 120) -> str:
    """Giá trị field → text, có xét kiểu cột để hiển thị cho người đọc.

    Quan trọng với cột Date: API trả epoch milliseconds, in thô ra là vô nghĩa.
    """
    if field_type in DATE_TYPES:
        dt = to_date(value)
        if dt is None:
            return ""
        # Bỏ phần giờ nếu đúng nửa đêm — phần lớn cột Date chỉ có ngày
        if (dt.hour, dt.minute) == (0, 0):
            return dt.strftime("%Y-%m-%d")
        return dt.strftime("%Y-%m-%d %H:%M")
    return to_text(value, max_len=max_len)


def record_to_row(
    record: dict,
    field_names: list[str] | None = None,
    max_len: int | None = 120,
    types: dict[str, int] | None = None,
) -> dict[str, str]:
    """Record thô từ API → dict phẳng {tên cột: text}, kèm `record_id`.

    field_names = None nghĩa là lấy hết cột có trong record.
    types = map {tên cột: field type code} để format đúng cột Date.
    """
    fields = record.get("fields") or {}
    keys = field_names if field_names is not None else list(fields.keys())
    types = types or {}
    row: dict[str, str] = {"record_id": record.get("record_id", "")}
    for key in keys:
        row[key] = format_value(fields.get(key), types.get(key), max_len=max_len)
    return row
