"""
Lark API Client — Lớp bọc các API chính của Lark/Feishu Open Platform.

Hỗ trợ:
- Tự động lấy & cache tenant_access_token
- Bitable: đọc Base, table, field, record
- Bitable: tạo Base, table, field, record
- IM: gửi message

Tài liệu:
- https://open.larksuite.com/document/server-docs/docs/bitable-v1/app/overview
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Iterator

import requests
from dotenv import load_dotenv

load_dotenv()


class LarkError(Exception):
    """Lỗi từ Lark API."""

    def __init__(self, code: int, msg: str, payload: dict | None = None):
        self.code = code
        self.msg = msg
        self.payload = payload
        super().__init__(f"[Lark {code}] {msg}")


def load_lark_apps() -> dict[str, dict[str, str]]:
    """Đọc registry multi-app từ biến môi trường LARK_APPS (JSON array).

    Format: [{"key": "sismo", "label": "SISMO", "appId": "cli_xxx", "appSecret": "yyy"}, ...]
    Trả về dict rỗng nếu không có/không parse được — dùng để chọn app theo `key`
    thay vì phải đổi LARK_APP_ID/LARK_APP_SECRET trong .env mỗi lần đổi tổ chức.
    """
    raw = os.getenv("LARK_APPS", "").strip()
    if not raw:
        return {}
    try:
        apps = json.loads(raw)
    except ValueError as e:
        raise ValueError(f"LARK_APPS không phải JSON hợp lệ: {e}") from e

    registry: dict[str, dict[str, str]] = {}
    for entry in apps:
        key = entry.get("key")
        if not key:
            continue
        registry[key] = entry
    return registry


class LarkClient:
    """Client gọi Lark Open API."""

    def __init__(
        self,
        app_id: str | None = None,
        app_secret: str | None = None,
        domain: str | None = None,
        app: str | None = None,
    ) -> None:
        """
        app: key trong LARK_APPS (multi-app) để chọn app_id/app_secret của tổ chức
             đó — dùng khi 1 máy cần thao tác nhiều tổ chức Lark khác nhau. Bỏ
             trống thì dùng app_id/app_secret truyền vào, hoặc LARK_APP_ID/
             LARK_APP_SECRET (hành vi cũ, không đổi).
        """
        if app:
            registry = load_lark_apps()
            entry = registry.get(app)
            if not entry:
                available = ", ".join(sorted(registry)) or "(rỗng — chưa cấu hình LARK_APPS)"
                raise ValueError(f"Không tìm thấy app '{app}' trong LARK_APPS. Có sẵn: {available}")
            app_id = app_id or entry.get("appId")
            app_secret = app_secret or entry.get("appSecret")
            domain = domain or entry.get("domain")

        self.app_id = app_id or os.getenv("LARK_APP_ID")
        self.app_secret = app_secret or os.getenv("LARK_APP_SECRET")
        self.domain = (domain or os.getenv("LARK_DOMAIN", "https://open.larksuite.com")).rstrip("/")

        if not self.app_id or not self.app_secret:
            raise ValueError(
                "Thiếu LARK_APP_ID hoặc LARK_APP_SECRET. "
                "Kiểm tra file .env, biến LARK_APPS, hoặc truyền tham số khi khởi tạo."
            )

        self._token: str | None = None
        self._token_expires_at: float = 0.0
        self._session = requests.Session()

    # ────────────────────────────────────────────────
    # Authentication
    # ────────────────────────────────────────────────

    def _get_tenant_access_token(self) -> str:
        """Lấy tenant_access_token, cache trong bộ nhớ tới khi hết hạn."""
        now = time.time()
        if self._token and now < self._token_expires_at - 60:
            return self._token

        url = f"{self.domain}/open-apis/auth/v3/tenant_access_token/internal"
        resp = self._session.post(
            url,
            json={"app_id": self.app_id, "app_secret": self.app_secret},
            timeout=30,
        )
        data = resp.json()
        if data.get("code") != 0:
            raise LarkError(data.get("code", -1), data.get("msg", "Unknown"), data)

        self._token = data["tenant_access_token"]
        self._token_expires_at = now + int(data.get("expire", 7200))
        return self._token

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._get_tenant_access_token()}",
            "Content-Type": "application/json; charset=utf-8",
        }

    # ────────────────────────────────────────────────
    # Low-level request
    # ────────────────────────────────────────────────

    def _request(
        self,
        method: str,
        path: str,
        params: dict | None = None,
        json: dict | None = None,
    ) -> dict:
        url = f"{self.domain}{path}"
        resp = self._session.request(
            method,
            url,
            headers=self._headers(),
            params=params,
            json=json,
            timeout=30,
        )
        try:
            data = resp.json()
        except ValueError:
            raise LarkError(-1, f"Response không phải JSON: {resp.text[:200]}")

        if data.get("code") != 0:
            raise LarkError(data.get("code", -1), data.get("msg", "Unknown"), data)
        return data.get("data", {})

    # ────────────────────────────────────────────────
    # Bitable: App (Base) level
    # ────────────────────────────────────────────────

    def get_base(self, app_token: str) -> dict:
        """Lấy metadata của 1 Base."""
        return self._request("GET", f"/open-apis/bitable/v1/apps/{app_token}")

    def create_base(self, name: str, folder_token: str = "") -> dict:
        """Tạo Base mới. folder_token = '' = root drive."""
        return self._request(
            "POST",
            "/open-apis/bitable/v1/apps",
            json={"name": name, "folder_token": folder_token},
        )

    # ────────────────────────────────────────────────
    # Bitable: Tables
    # ────────────────────────────────────────────────

    def list_tables(self, app_token: str) -> list[dict]:
        """List tất cả các bảng (table) trong 1 Base."""
        items: list[dict] = []
        page_token: str | None = None
        while True:
            params = {"page_size": 100}
            if page_token:
                params["page_token"] = page_token
            data = self._request(
                "GET",
                f"/open-apis/bitable/v1/apps/{app_token}/tables",
                params=params,
            )
            items.extend(data.get("items") or [])
            page_token = data.get("page_token") if data.get("has_more") else None
            if not page_token:
                break
        return items

    def create_table(self, app_token: str, name: str, fields: list[dict] | None = None) -> dict:
        """Tạo bảng mới trong Base.

        fields format:
            [{"field_name": "Tên KOC", "type": 1},
             {"field_name": "Follower", "type": 2}, ...]
        """
        body: dict[str, Any] = {"table": {"name": name}}
        if fields:
            body["table"]["default_view_name"] = "Grid"
            body["table"]["fields"] = fields
        return self._request(
            "POST",
            f"/open-apis/bitable/v1/apps/{app_token}/tables",
            json=body,
        )

    # ────────────────────────────────────────────────
    # Bitable: Fields
    # ────────────────────────────────────────────────

    def list_fields(self, app_token: str, table_id: str) -> list[dict]:
        items: list[dict] = []
        page_token: str | None = None
        while True:
            params = {"page_size": 100}
            if page_token:
                params["page_token"] = page_token
            data = self._request(
                "GET",
                f"/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/fields",
                params=params,
            )
            items.extend(data.get("items") or [])
            page_token = data.get("page_token") if data.get("has_more") else None
            if not page_token:
                break
        return items

    def create_field(self, app_token: str, table_id: str, field: dict) -> dict:
        """Tạo 1 field mới trong bảng."""
        return self._request(
            "POST",
            f"/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/fields",
            json=field,
        )

    def delete_field(self, app_token: str, table_id: str, field_id: str) -> dict:
        """XOÁ 1 field trong bảng (CẨN THẬN — không hoàn tác được).

        Lark trả về deleted_field_id nếu OK.
        """
        return self._request(
            "DELETE",
            f"/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/fields/{field_id}",
        )

    # ────────────────────────────────────────────────
    # Bitable: Records
    # ────────────────────────────────────────────────

    def iter_records(
        self,
        app_token: str,
        table_id: str,
        view_id: str | None = None,
        filter_str: str | None = None,
        page_size: int = 100,
    ) -> Iterator[dict]:
        """Iterator để duyệt tất cả record (tự động phân trang)."""
        page_token: str | None = None
        while True:
            params: dict[str, Any] = {"page_size": page_size}
            if view_id:
                params["view_id"] = view_id
            if filter_str:
                params["filter"] = filter_str
            if page_token:
                params["page_token"] = page_token

            data = self._request(
                "GET",
                f"/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/records",
                params=params,
            )
            for item in (data.get("items") or []):
                yield item
            page_token = data.get("page_token") if data.get("has_more") else None
            if not page_token:
                break

    def search_records(
        self,
        app_token: str,
        table_id: str,
        filter_cond: dict | None = None,
        field_names: list[str] | None = None,
        view_id: str | None = None,
        page_size: int = 100,
    ) -> Iterator[dict]:
        """Duyệt record qua endpoint search (lọc server-side; Formula/Lookup ra giá trị đọc được)."""
        page_token: str | None = None
        body: dict[str, Any] = {}
        if view_id:
            body["view_id"] = view_id
        if field_names:
            body["field_names"] = field_names
        if filter_cond:
            body["filter"] = filter_cond
        while True:
            params: dict[str, Any] = {"page_size": min(page_size, 500)}
            if page_token:
                params["page_token"] = page_token
            data = self._request(
                "POST",
                f"/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/records/search",
                params=params,
                json=body,
            )
            for item in (data.get("items") or []):
                yield item
            page_token = data.get("page_token") if data.get("has_more") else None
            if not page_token:
                break

    def list_records(
        self,
        app_token: str,
        table_id: str,
        limit: int = 100,
        view_id: str | None = None,
    ) -> list[dict]:
        """Đọc tối đa `limit` record từ table."""
        out: list[dict] = []
        for rec in self.iter_records(app_token, table_id, view_id=view_id):
            out.append(rec)
            if len(out) >= limit:
                break
        return out

    def create_records(self, app_token: str, table_id: str, records: list[dict]) -> dict:
        """Tạo nhiều record cùng lúc (tối đa 1000/lần).

        records = [{"fields": {"Tên KOC": "abc", "Follower": 10000}}, ...]
        """
        return self._request(
            "POST",
            f"/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/records/batch_create",
            json={"records": records},
        )

    def update_record(
        self, app_token: str, table_id: str, record_id: str, fields: dict
    ) -> dict:
        return self._request(
            "PUT",
            f"/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/records/{record_id}",
            json={"fields": fields},
        )

    def delete_records(
        self, app_token: str, table_id: str, record_ids: list[str]
    ) -> dict:
        """XOÁ nhiều record cùng lúc (tối đa 500/lần). Không hoàn tác được —
        backup trước khi gọi."""
        return self._request(
            "POST",
            f"/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/records/batch_delete",
            json={"records": record_ids},
        )

    # ────────────────────────────────────────────────
    # IM: Messaging
    # ────────────────────────────────────────────────

    # ────────────────────────────────────────────────
    # IM: nhóm chat
    # ────────────────────────────────────────────────

    def list_chats(self, page_size: int = 100) -> list[dict]:
        """Các nhóm chat mà bot của app đang là thành viên."""
        out: list[dict] = []
        page_token = None
        while True:
            params: dict[str, Any] = {"page_size": page_size}
            if page_token:
                params["page_token"] = page_token
            data = self._request("GET", "/open-apis/im/v1/chats", params=params)
            out += data.get("items") or []
            page_token = data.get("page_token") if data.get("has_more") else None
            if not page_token:
                return out

    def list_chat_members(self, chat_id: str, member_id_type: str = "open_id") -> list[dict]:
        out: list[dict] = []
        page_token = None
        while True:
            params: dict[str, Any] = {"page_size": 100, "member_id_type": member_id_type}
            if page_token:
                params["page_token"] = page_token
            data = self._request("GET", f"/open-apis/im/v1/chats/{chat_id}/members", params=params)
            out += data.get("items") or []
            page_token = data.get("page_token") if data.get("has_more") else None
            if not page_token:
                return out

    def add_chat_members(self, chat_id: str, member_ids: list[str], member_id_type: str = "open_id") -> dict:
        """Thêm người vào nhóm. Trả về invalid_id_list / not_existed_id_list / pending_approval_id_list."""
        return self._request(
            "POST",
            f"/open-apis/im/v1/chats/{chat_id}/members",
            params={"member_id_type": member_id_type, "succeed_type": 1},
            json={"id_list": member_ids},
        )


    def send_text_message(self, chat_id: str, text: str, receive_id_type: str = "chat_id") -> dict:
        """Gửi tin nhắn text vào chat/user."""
        return self._request(
            "POST",
            f"/open-apis/im/v1/messages?receive_id_type={receive_id_type}",
            json={
                "receive_id": chat_id,
                "msg_type": "text",
                "content": '{"text":"' + text.replace('"', '\\"') + '"}',
            },
        )


# ────────────────────────────────────────────────
# Constants: Lark Bitable Field Types
# Xem: https://open.larksuite.com/document/server-docs/docs/bitable-v1/app-table-field/guide
# ────────────────────────────────────────────────
class FieldType:
    TEXT = 1
    NUMBER = 2
    SINGLE_SELECT = 3
    MULTI_SELECT = 4
    DATETIME = 5
    CHECKBOX = 7
    PERSON = 11
    PHONE = 13
    URL = 15
    ATTACHMENT = 17
    LINK = 18  # link to another table
    LOOKUP = 19
    FORMULA = 20
    DUPLEX_LINK = 21  # bidirectional link
    LOCATION = 22
    GROUP_CHAT = 23
    CREATED_TIME = 1001
    MODIFIED_TIME = 1002
    CREATED_USER = 1003
    MODIFIED_USER = 1004
    AUTO_NUMBER = 1005
    BARCODE = 99
    PROGRESS = 1100
    CURRENCY = 1101
    RATING = 1102
    EMAIL = 1103
