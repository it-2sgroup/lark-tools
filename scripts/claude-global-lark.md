## Lark: link Base → đọc bằng MCP `lark-base`

Toolkit lark-tools đã cài tại `{{REPO}}` (Python: `{{PYTHON}}`).

Khi người dùng gửi link Lark Base, ví dụ `https://<tenant>.larksuite.com/base/<app_token>?table=...`
hoặc `.../wiki/<token>`, thì **dùng các tool của MCP `lark-base`** để đọc. Không mở trình duyệt, không
web-fetch link đó.

- Tham số `base` của các tool nhận thẳng URL đầy đủ (hoặc app_token, hoặc key/alias trong `bases.json`).
- Trình tự đọc chuẩn:
  1. `lark_base_overview(base=<URL>)`: danh sách bảng, số cột, số record.
  2. `lark_table_schema(...)`: cấu trúc cột của bảng cần xem (bảng lấy từ `?table=` trong URL nếu có).
  3. `lark_query_records(...)`: đọc dữ liệu.
- Ghi, sửa, xoá (`lark_create_*`, `lark_update_records`, `lark_delete_*`) chỉ làm khi người dùng yêu cầu rõ;
  trước khi xoá thì `lark_backup_table` và hỏi lại.
- MCP dùng app mặc định trong `.env` (`LARK_APP_ID`, thường là **KOC Booking Tools**). Nếu Lark báo lỗi quyền
  (`1254003`, `1254005`, `403`), nhắc người dùng mở Base → `⋯` → thêm app đó làm Collaborator.
- Nếu MCP báo thiếu key (`LARK_APP_ID is missing` hoặc key còn dạng `cli_xxxx`): người dùng chưa cấp key.
  Xin key rồi ghi vào `{{REPO}}/.env` theo mục "Khi người dùng cấp key" trong `{{REPO}}/CAI-DAT-CHO-CLAUDE.md`.
- Nếu phiên hiện tại không có MCP `lark-base`, chạy script trực tiếp:
  `LARK_BASE_APP_TOKEN=<token> {{PYTHON}} {{REPO}}/src/read_base.py`.

### Tạo file và chia sẻ quyền
Khi người dùng nói kiểu "tạo một Base/tài liệu/sheet/thư mục ... rồi chia sẻ cho <tên hoặc email>"
hoặc "chia sẻ file <link> cho ...", dùng MCP `lark-base`:
- `lark_create_file(title, file_type, share_with, perm)`: `file_type` là `bitable` (Base), `docx`, `sheet`,
  `folder`; `share_with` là tên hoặc email, nhiều người cách nhau bằng dấu phẩy. Tạo và chia sẻ trong 1 lần gọi.
- `lark_share_file(file=<link>, people, perm)`: chia sẻ file có sẵn. `perm`: `view`, `edit`, `full_access`
  (mặc định `full_access`; người dùng nói "chỉ xem" thì `view`, "cho sửa" thì `edit`).
- Người nhận được tìm theo tên (không cần dấu) hoặc email trong danh bạ của **mọi** app trong `LARK_APPS`, nên
  chia sẻ được cả cho người ở tổ chức khác (SISMO, SAIZA...). Tool báo khớp nhiều người thì hỏi lại người dùng,
  không tự chọn. Cần dò trước thì dùng `lark_find_person`.
- File mới được tạo bằng app `2sgroup` (hoặc `LARK_FILE_APP` trong `.env`), không phải app mặc định.
- Kiểm tra sau khi chia sẻ: `lark_file_members(file=<link>)`.
- `lark_set_link_share` (mở link cho cả tổ chức hoặc ai có link) chỉ dùng khi người dùng yêu cầu rõ.
- Chuyển quyền sở hữu: `lark_transfer_owner(file, person)`. Chỉ chuyển được cho người **cùng tổ chức** với app
  sở hữu file (file tạo bằng `2sgroup` thì chỉ cho thành viên 2SGROUP); người tổ chức khác thì cấp `full_access`
  bằng `lark_share_file`. Gọi trước với `confirm=False` để xem trước, nói rõ người nhận cho người dùng, chỉ gọi
  `confirm=True` sau khi họ đồng ý. Mặc định app vẫn giữ toàn quyền và file không bị dời thư mục.
- Không có MCP: `{{PYTHON}} {{REPO}}/src/lark_drive.py create "<tên>" --type bitable --share "<người>"`
  (các lệnh khác: `find`, `share`, `members`, `link`, `transfer`; thêm `-h` để xem).

### Link không phải Base
- Link `/docx/`, `/docs/`, `/sheets/` **không phải Base**: MCP `lark-base` không đọc được. Đọc qua
  `LarkClient` trong `{{REPO}}/src/lark_client.py` (ví dụ API
  `GET /open-apis/docx/v1/documents/<id>/raw_content`), và báo cho người dùng biết đó không phải Base.

### Nhiều app Lark
- Credential ở `{{REPO}}/.env`. **Không bao giờ in App Secret ra chat hay commit lên git.**
- Nếu `.env` có `LARK_APPS`, chọn app khác trong script bằng `LarkClient(app="<key>")`.
- Cập nhật toolkit: chạy lại `bash {{REPO}}/scripts/install.sh` (an toàn, không đụng `.env`).
