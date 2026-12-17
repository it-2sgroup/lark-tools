#!/usr/bin/env python3
"""
Tạo file trên Lark Drive và chia sẻ quyền cho một người cụ thể.

Dùng được 2 cách:
- Thư viện: MCP server (`mcp_server.py`) gọi các hàm `create_file`, `share_file`,
  `find_people`, `set_link_share`, `list_members`.
- CLI (khi phiên Claude không có MCP `lark-base`):
    python src/lark_drive.py find "kim tien sismo"
    python src/lark_drive.py create "Tên file" --type bitable --share "kim tien sismo"
    python src/lark_drive.py share <URL file> "email@x.com" --perm edit
    python src/lark_drive.py members <URL file>
    python src/lark_drive.py link <URL file> tenant_readable
    python src/lark_drive.py transfer <URL file> "email@x.com" [--yes]

Cơ chế chia sẻ (giống web saiza, đã kiểm chứng với Lark thật):
1. File được tạo bằng "app lưu file" (mặc định `2sgroup`, xem `default_file_app`),
   nên người sở hữu là app bot.
2. Người nhận được tìm theo tên hoặc email trong danh bạ của **mọi** app khai báo
   trong `LARK_APPS` (2SGROUP, SISMO, SAIZA...), không chỉ tổ chức của app lưu file.
3. Lấy được `open_id` thì gọi `POST /drive/v1/permissions/{token}/members` với
   `member_type=openid`. Lark chấp nhận cả open_id lấy từ tổ chức khác
   (External Collaboration), nên người SISMO vẫn được cấp quyền đích danh trên file
   của 2SGROUP. `member_type=email` thì Lark hay trả lỗi 1063001, nên chỉ dùng làm
   phương án cuối khi không tìm thấy email trong danh bạ nào.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent))

REPO_DIR = Path(__file__).resolve().parent.parent
load_dotenv(os.getenv("LARK_ENV_FILE") or str(REPO_DIR / ".env"))

from lark_client import LarkClient, LarkError, load_lark_apps  # noqa: E402

# Loại file tạo được → nhãn tiếng Việt
CREATABLE_TYPES = {
    "bitable": "Base",
    "docx": "Tài liệu (Docx)",
    "sheet": "Bảng tính (Sheet)",
    "folder": "Thư mục",
}

# Phần đường dẫn trong URL → `type` mà API permissions cần
URL_TYPE_MARKERS = [
    ("/base/", "bitable"),
    ("/docx/", "docx"),
    ("/docs/", "doc"),
    ("/sheets/", "sheet"),
    ("/drive/folder/", "folder"),
    ("/wiki/", "wiki"),
    ("/file/", "file"),
    ("/mindnotes/", "mindnote"),
    ("/slides/", "slides"),
]

PERMS = {"view": "Xem", "edit": "Sửa", "full_access": "Toàn quyền"}

LINK_SHARE_MODES = {
    "closed": "Tắt chia sẻ bằng link",
    "tenant_readable": "Ai trong tổ chức có link đều xem được",
    "tenant_editable": "Ai trong tổ chức có link đều sửa được",
    "anyone_readable": "Ai có link đều xem được (kể cả ngoài tổ chức)",
    "anyone_editable": "Ai có link đều sửa được (kể cả ngoài tổ chức)",
}

CONTACTS_TTL = 600  # giây; danh bạ đổi chậm, quét lại mỗi 10 phút là đủ

_clients: dict[str, LarkClient] = {}
_contacts_cache: dict[str, tuple[float, list[dict]]] = {}


class AmbiguousPerson(ValueError):
    """Tên tìm được nhiều người khác nhau: phải hỏi lại, không được đoán."""


# ────────────────────────────────────────────────
# App
# ────────────────────────────────────────────────


def app_keys() -> list[str]:
    """Các app khai báo trong LARK_APPS. Rỗng thì chỉ có app mặc định (key "")."""
    return list(load_lark_apps()) or [""]


def default_file_app() -> str:
    """App dùng để tạo/sở hữu file mới.

    Thứ tự: biến LARK_FILE_APP → `2sgroup` nếu có trong LARK_APPS (tổ chức trả
    phí, đủ dung lượng) → app mặc định LARK_APP_ID (trả về "").
    """
    explicit = os.getenv("LARK_FILE_APP", "").strip()
    if explicit:
        return explicit
    return "2sgroup" if "2sgroup" in load_lark_apps() else ""


def get_client(app: str = "") -> LarkClient:
    key = app or ""
    if key not in _clients:
        _clients[key] = LarkClient(app=key or None)
    return _clients[key]


def app_label(app: str) -> str:
    if not app:
        return "app mặc định"
    return load_lark_apps().get(app, {}).get("label", app)


# ────────────────────────────────────────────────
# File: tạo, nhận diện token
# ────────────────────────────────────────────────


def parse_file_ref(ref: str, file_type: str = "") -> tuple[str, str]:
    """URL hoặc token → (token, type). URL tự suy ra type; token trần thì phải có file_type."""
    ref = ref.strip()
    for marker, ftype in URL_TYPE_MARKERS:
        if marker in ref:
            token = ref.split(marker, 1)[1].split("?")[0].split("#")[0].split("/")[0].strip()
            return token, file_type or ftype
    if not file_type:
        raise ValueError(
            "Không đoán được loại file từ token trần. Truyền URL đầy đủ, hoặc thêm "
            "file_type (bitable, docx, sheet, folder, doc, wiki, file...)."
        )
    return ref, file_type


def _root_folder_token(c: LarkClient) -> str:
    return c._request("GET", "/open-apis/drive/explorer/v2/root_folder/meta")["token"]


def _file_url(c: LarkClient, token: str, file_type: str) -> str:
    """Lấy URL thật của file từ Lark (đúng tên miền của tổ chức)."""
    try:
        data = c._request(
            "POST",
            "/open-apis/drive/v1/metas/batch_query",
            json={"request_docs": [{"doc_token": token, "doc_type": file_type}], "with_url": True},
        )
        metas = data.get("metas") or []
        return metas[0].get("url", "") if metas else ""
    except LarkError:
        return ""


def create_file(title: str, file_type: str = "bitable", folder: str = "", app: str = "") -> dict:
    """Tạo file mới. folder = URL/token thư mục, bỏ trống = thư mục gốc của app.

    Trả về {"token", "type", "url", "title", "app"}.
    """
    title = title.strip()
    if not title:
        raise ValueError("Thiếu tên file.")
    if file_type not in CREATABLE_TYPES:
        raise ValueError(f"Loại file '{file_type}' không hỗ trợ. Chọn: {', '.join(CREATABLE_TYPES)}.")

    app = app or default_file_app()
    c = get_client(app)
    folder_token = parse_file_ref(folder, "folder")[0] if folder.strip() else ""

    if file_type == "bitable":
        data = c._request("POST", "/open-apis/bitable/v1/apps", json={"name": title, "folder_token": folder_token})
        token, url = data["app"]["app_token"], data["app"].get("url", "")
    elif file_type == "docx":
        body = {"title": title, **({"folder_token": folder_token} if folder_token else {})}
        data = c._request("POST", "/open-apis/docx/v1/documents", json=body)
        token, url = data["document"]["document_id"], ""
    elif file_type == "sheet":
        body = {"title": title, **({"folder_token": folder_token} if folder_token else {})}
        data = c._request("POST", "/open-apis/sheets/v3/spreadsheets", json=body)
        token, url = data["spreadsheet"]["spreadsheet_token"], data["spreadsheet"].get("url", "")
    else:  # folder
        data = c._request(
            "POST",
            "/open-apis/drive/v1/files/create_folder",
            json={"name": title, "folder_token": folder_token or _root_folder_token(c)},
        )
        token, url = data["token"], data.get("url", "")

    return {
        "token": token,
        "type": file_type,
        "url": url or _file_url(c, token, file_type),
        "title": title,
        "app": app,
    }


# ────────────────────────────────────────────────
# Danh bạ: tìm người trên mọi app
# ────────────────────────────────────────────────


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "").lower().replace("đ", "d")
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


def _paged(c: LarkClient, path: str, params: dict, list_key: str) -> list:
    out: list = []
    page_token = None
    while True:
        p = {**params, **({"page_token": page_token} if page_token else {})}
        data = c._request("GET", path, params=p)
        out += data.get(list_key) or []
        if not data.get("has_more"):
            return out
        page_token = data.get("page_token")


def list_contacts(app: str = "", refresh: bool = False) -> list[dict]:
    """Toàn bộ người trong phạm vi danh bạ mà app được cấp (Contacts Range).

    Gồm cả người được cấp trực tiếp lẫn người trong phòng ban (và phòng ban con)
    được cấp. Mỗi người: {name, email, enterprise_email, job_title, open_id, app}.
    """
    cached = _contacts_cache.get(app)
    if cached and not refresh and time.time() - cached[0] < CONTACTS_TTL:
        return cached[1]

    c = get_client(app)
    user_ids: list[str] = []
    dept_ids: list[str] = []
    page_token = None
    while True:
        params = {"user_id_type": "open_id", "department_id_type": "open_department_id", "page_size": 100}
        if page_token:
            params["page_token"] = page_token
        data = c._request("GET", "/open-apis/contact/v3/scopes", params=params)
        user_ids += data.get("user_ids") or []
        dept_ids += data.get("department_ids") or []
        if not data.get("has_more"):
            break
        page_token = data.get("page_token")

    # Phòng ban được cấp → thêm mọi phòng ban con, rồi lấy thành viên trực tiếp từng phòng
    all_depts = list(dept_ids)
    for dept in dept_ids:
        try:
            children = _paged(
                c,
                f"/open-apis/contact/v3/departments/{dept}/children",
                {"department_id_type": "open_department_id", "fetch_child": "true", "page_size": 50},
                "items",
            )
            all_depts += [d["open_department_id"] for d in children if d.get("open_department_id")]
        except LarkError:
            pass  # thiếu quyền đọc phòng ban con: vẫn dùng được phần đã có

    users: dict[str, dict] = {}
    for dept in dict.fromkeys(all_depts):
        try:
            items = _paged(
                c,
                "/open-apis/contact/v3/users/find_by_department",
                {"department_id": dept, "department_id_type": "open_department_id", "user_id_type": "open_id", "page_size": 50},
                "items",
            )
        except LarkError:
            continue
        for u in items:
            users[u["open_id"]] = u

    missing = [uid for uid in dict.fromkeys(user_ids) if uid not in users]
    for i in range(0, len(missing), 50):
        query = "&".join(f"user_ids={uid}" for uid in missing[i : i + 50])
        data = c._request("GET", f"/open-apis/contact/v3/users/batch?{query}&user_id_type=open_id")
        for u in data.get("items") or []:
            users[u["open_id"]] = u

    contacts = [
        {
            "name": u.get("name", ""),
            "email": u.get("email") or "",
            "enterprise_email": u.get("enterprise_email") or "",
            "job_title": u.get("job_title") or "",
            "open_id": u["open_id"],
            "app": app,
        }
        for u in users.values()
    ]
    _contacts_cache[app] = (time.time(), contacts)
    return contacts


def find_people(query: str, apps: list[str] | None = None) -> list[dict]:
    """Tìm người theo email (khớp chính xác) hoặc theo tên (không dấu, đủ mọi từ).

    Quét danh bạ của mọi app (app lưu file trước). Cùng một người có mặt ở nhiều
    tổ chức thì gộp làm một, giữ bản tìm thấy đầu tiên.
    """
    query = query.strip()
    if not query:
        raise ValueError("Thiếu tên hoặc email người cần tìm.")

    order = apps or app_keys()
    file_app = default_file_app()
    if file_app in order:
        order = [file_app] + [a for a in order if a != file_app]

    is_email = "@" in query
    words = _norm(query).split()
    found: list[dict] = []
    seen_emails: set[str] = set()
    errors: list[str] = []

    # Quét song song: mỗi tổ chức một luồng (mỗi app có client/session riêng)
    with ThreadPoolExecutor(max_workers=max(1, len(order))) as pool:
        futures = {app: pool.submit(list_contacts, app) for app in order}

    for app in order:
        try:
            contacts = futures[app].result()
        except LarkError as exc:
            errors.append(f"{app_label(app)}: [{exc.code}] {exc.msg}")
            continue
        for p in contacts:
            emails = {p["email"].lower(), p["enterprise_email"].lower()} - {""}
            if is_email:
                hit = query.lower() in emails
            else:
                blob = _norm(" ".join([p["name"], p["email"], p["enterprise_email"], p["job_title"]]))
                hit = all(w in blob for w in words)
            if not hit:
                continue
            # Cùng 1 người có tài khoản ở nhiều tổ chức (trùng bất kỳ email nào):
            # giữ tài khoản tìm thấy trước (ưu tiên tổ chức của app lưu file)
            if emails & seen_emails:
                continue
            seen_emails |= emails
            found.append(p)

    if not found and errors and len(errors) == len(order):
        raise ValueError("Không đọc được danh bạ của app nào: " + "; ".join(errors))
    return found


def resolve_person(query: str, apps: list[str] | None = None) -> dict:
    """Đúng 1 người cho `query`. Không thấy hoặc thấy nhiều người thì báo lỗi rõ.

    apps: chỉ tìm trong danh bạ các app này (mặc định: mọi app).
    """
    people = find_people(query, apps)
    if len(people) == 1:
        return people[0]
    if not people:
        raise ValueError(
            f"Không tìm thấy '{query}' trong danh bạ của app nào ({', '.join(app_label(a) for a in (apps or app_keys()))}). "
            "Kiểm tra lại tên/email, hoặc phạm vi danh bạ (Contacts Range) của app chưa bao gồm người này."
        )
    listing = "\n".join(f"- {describe_person(p)}" for p in people[:10])
    raise AmbiguousPerson(f"'{query}' khớp {len(people)} người, cần nói rõ hơn (dùng email):\n{listing}")


def describe_person(p: dict) -> str:
    email = p.get("email") or p.get("enterprise_email") or "không có email"
    return f"{p['name']} ({email}) — danh bạ {app_label(p['app'])}"


# ────────────────────────────────────────────────
# Chia sẻ
# ────────────────────────────────────────────────


def _add_member(c: LarkClient, token: str, file_type: str, member_type: str, member_id: str, perm: str, notify: bool) -> dict:
    return c._request(
        "POST",
        f"/open-apis/drive/v1/permissions/{token}/members",
        params={"type": file_type, "need_notification": "true" if notify else "false"},
        json={"member_type": member_type, "member_id": member_id, "perm": perm},
    )


def share_file(file: str, person: str, perm: str = "full_access", file_type: str = "", app: str = "", notify: bool = True) -> dict:
    """Cấp quyền `perm` trên file cho 1 người (tên hoặc email).

    app = app có quyền quản lý file (mặc định: app lưu file). Trả về
    {"person", "perm", "token", "type", "via"}.
    """
    if perm not in PERMS:
        raise ValueError(f"Quyền '{perm}' không hợp lệ. Chọn: {', '.join(PERMS)}.")
    token, ftype = parse_file_ref(file, file_type)
    c = get_client(app or default_file_app())

    try:
        p = resolve_person(person)
    except AmbiguousPerson:
        raise
    except ValueError:
        if "@" not in person:
            raise
        # Email không có trong danh bạ nào: thử chia sẻ thẳng bằng email (Lark có thể từ chối)
        _add_member(c, token, ftype, "email", person.strip(), perm, notify)
        return {"person": {"name": person.strip(), "email": person.strip(), "app": None}, "perm": perm, "token": token, "type": ftype, "via": "email"}

    _add_member(c, token, ftype, "openid", p["open_id"], perm, notify)
    return {"person": p, "perm": perm, "token": token, "type": ftype, "via": "openid"}


def transfer_owner(
    file: str,
    person: str,
    file_type: str = "",
    app: str = "",
    keep_app_access: bool = True,
    stay_put: bool = True,
    notify: bool = True,
    dry_run: bool = False,
) -> dict:
    """Chuyển quyền sở hữu file cho 1 người TRONG tổ chức của app đang sở hữu file.

    Chỉ tìm người trong danh bạ của chính app đó: chuyển sở hữu sang tổ chức khác
    sẽ dời file ra khỏi tổ chức (và Lark thường từ chối), nên chặn từ đầu.

    keep_app_access: app giữ lại quyền toàn quyền sau khi chuyển (remove_old_owner=false).
    stay_put: giữ file ở thư mục hiện tại thay vì dời sang Drive cá nhân của chủ mới.
    dry_run: chỉ tìm người và trả về, không chuyển (để hỏi xác nhận trước).
    Trả về {"person", "token", "type", "app", "done"}.
    """
    token, ftype = parse_file_ref(file, file_type)
    owner_app = app or default_file_app()

    try:
        p = resolve_person(person, [owner_app])
    except AmbiguousPerson:
        raise
    except ValueError:
        elsewhere = [x for x in find_people(person) if x["app"] != owner_app]
        if elsewhere:
            listing = "\n".join(f"- {describe_person(x)}" for x in elsewhere[:5])
            raise ValueError(
                f"'{person}' không thuộc tổ chức {app_label(owner_app)} (tổ chức đang sở hữu file), chỉ thấy ở:\n"
                f"{listing}\nKhông chuyển sở hữu sang tổ chức khác được; dùng chia sẻ toàn quyền (share) thay thế."
            ) from None
        raise

    result = {"person": p, "token": token, "type": ftype, "app": owner_app, "done": False}
    if dry_run:
        return result

    get_client(owner_app)._request(
        "POST",
        f"/open-apis/drive/v1/permissions/{token}/members/transfer_owner",
        params={
            "type": ftype,
            "need_notification": "true" if notify else "false",
            "remove_old_owner": "false" if keep_app_access else "true",
            "stay_put": "true" if stay_put else "false",
            **({"old_owner_perm": "full_access"} if keep_app_access else {}),
        },
        json={"member_type": "openid", "member_id": p["open_id"]},
    )
    result["done"] = True
    return result


def set_link_share(file: str, mode: str, file_type: str = "", app: str = "") -> dict:
    """Bật/tắt chia sẻ bằng link. mode: xem LINK_SHARE_MODES."""
    if mode not in LINK_SHARE_MODES:
        raise ValueError(f"Chế độ '{mode}' không hợp lệ. Chọn: {', '.join(LINK_SHARE_MODES)}.")
    token, ftype = parse_file_ref(file, file_type)
    c = get_client(app or default_file_app())
    body: dict = {"link_share_entity": mode}
    if mode.startswith("anyone_"):
        body["external_access"] = True
    c._request("PATCH", f"/open-apis/drive/v1/permissions/{token}/public", params={"type": ftype}, json=body)
    return {"token": token, "type": ftype, "mode": mode}


def list_members(file: str, file_type: str = "", app: str = "") -> list[dict]:
    """Danh sách người/app đang có quyền trên file."""
    token, ftype = parse_file_ref(file, file_type)
    c = get_client(app or default_file_app())
    data = c._request(
        "GET",
        f"/open-apis/drive/v1/permissions/{token}/members",
        params={"type": ftype, "fields": "name,type"},
    )
    return data.get("items") or []


# ────────────────────────────────────────────────
# CLI
# ────────────────────────────────────────────────


def _cli() -> None:
    ap = argparse.ArgumentParser(description="Tạo file Lark và chia sẻ quyền.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("find", help="Tìm người theo tên/email trên mọi app")
    f.add_argument("query")

    cr = sub.add_parser("create", help="Tạo file mới (và chia sẻ luôn nếu có --share)")
    cr.add_argument("title")
    cr.add_argument("--type", default="bitable", choices=list(CREATABLE_TYPES))
    cr.add_argument("--folder", default="")
    cr.add_argument("--app", default="")
    cr.add_argument("--share", action="append", default=[], help="Tên/email người nhận, lặp lại được")
    cr.add_argument("--perm", default="full_access", choices=list(PERMS))

    sh = sub.add_parser("share", help="Chia sẻ file có sẵn")
    sh.add_argument("file")
    sh.add_argument("people", nargs="+")
    sh.add_argument("--perm", default="full_access", choices=list(PERMS))
    sh.add_argument("--type", default="")
    sh.add_argument("--app", default="")
    sh.add_argument("--no-notify", action="store_true")

    mb = sub.add_parser("members", help="Xem ai đang có quyền trên file")
    mb.add_argument("file")
    mb.add_argument("--type", default="")
    mb.add_argument("--app", default="")

    to = sub.add_parser("transfer", help="Chuyển quyền sở hữu cho người trong tổ chức sở hữu file")
    to.add_argument("file")
    to.add_argument("person")
    to.add_argument("--type", default="")
    to.add_argument("--app", default="")
    to.add_argument("--remove-app-access", action="store_true", help="App mất hẳn quyền sau khi chuyển")
    to.add_argument("--move", action="store_true", help="Dời file sang Drive cá nhân của chủ mới")
    to.add_argument("--yes", action="store_true", help="Chuyển thật (không có cờ này thì chỉ xem trước)")

    lk = sub.add_parser("link", help="Bật/tắt chia sẻ bằng link")
    lk.add_argument("file")
    lk.add_argument("mode", choices=list(LINK_SHARE_MODES))
    lk.add_argument("--type", default="")
    lk.add_argument("--app", default="")

    a = ap.parse_args()
    try:
        if a.cmd == "find":
            people = find_people(a.query)
            print("\n".join(describe_person(p) for p in people) or "Không tìm thấy ai.")
        elif a.cmd == "create":
            r = create_file(a.title, a.type, a.folder, a.app)
            print(f"✓ Đã tạo {CREATABLE_TYPES[r['type']]} '{r['title']}' bằng app {app_label(r['app'])}: {r['url'] or r['token']}")
            for person in a.share:
                try:
                    s = share_file(r["url"] or r["token"], person, a.perm, r["type"], r["app"])
                    print(f"✓ Đã cấp quyền {PERMS[a.perm]} cho {describe_person(s['person']) if s['via'] == 'openid' else person}")
                except (LarkError, ValueError) as exc:
                    print(f"✗ Không chia sẻ được cho '{person}': {exc}")
        elif a.cmd == "share":
            for person in a.people:
                try:
                    s = share_file(a.file, person, a.perm, a.type, a.app, notify=not a.no_notify)
                    print(f"✓ Đã cấp quyền {PERMS[a.perm]} cho {describe_person(s['person']) if s['via'] == 'openid' else person}")
                except (LarkError, ValueError) as exc:
                    print(f"✗ Không chia sẻ được cho '{person}': {exc}")
        elif a.cmd == "members":
            for m in list_members(a.file, a.type, a.app):
                print(f"- {m.get('name') or '(ngoài tổ chức)'} · {m.get('member_type')} · {PERMS.get(m.get('perm'), m.get('perm'))}")
        elif a.cmd == "transfer":
            r = transfer_owner(
                a.file, a.person, a.type, a.app,
                keep_app_access=not a.remove_app_access, stay_put=not a.move, dry_run=not a.yes,
            )
            who = describe_person(r["person"])
            if r["done"]:
                print(f"✓ Đã chuyển quyền sở hữu cho {who}")
            else:
                print(f"Xem trước: sẽ chuyển quyền sở hữu cho {who}. Thêm --yes để chuyển thật.")
        elif a.cmd == "link":
            set_link_share(a.file, a.mode, a.type, a.app)
            print(f"✓ {LINK_SHARE_MODES[a.mode]}")
    except (LarkError, ValueError) as exc:
        print(f"✗ {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    _cli()
