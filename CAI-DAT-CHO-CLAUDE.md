# Cài lark-tools cho Claude (hướng dẫn dành cho AI agent)

> **Đọc file này nếu bạn là Claude (hoặc AI agent khác) được giao "cài lark-tools" trên máy người dùng.**
> Mục tiêu: sau khi cài, mỗi khi người dùng gửi link Lark Base, Claude ở mọi phiên chat đều đọc được Base đó
> qua MCP server `lark-base`.

## Quy tắc bắt buộc

1. **Cài từ A đến Z, không hỏi lại người dùng.** Không hỏi chọn thư mục, phiên bản Python hay có muốn tiếp tục
   không. Mọi lựa chọn đã có mặc định trong script.
2. **Không xin key trong lúc cài.** Key Lark (App ID / App Secret) người dùng sẽ cấp sau. Cài xong khi chưa có
   key vẫn là **cài thành công**.
3. Chỉ dừng khi một bước lỗi và đã thử cách khắc phục trong mục [Xử lý lỗi](#xử-lý-lỗi) mà vẫn lỗi. Khi đó
   báo người dùng đúng dòng lỗi.
4. **Không bao giờ in App Secret ra chat, không commit `.env`.**

## Bước 1: Chạy script cài đặt

**macOS / Linux** (Terminal, hoặc tool Bash của Claude Code):

```bash
curl -fsSL https://raw.githubusercontent.com/it-2sgroup/lark-tools/main/scripts/install.sh | bash
```

**Windows**: script chạy trong **Git Bash** (đi kèm Git for Windows).

1. Nếu chưa có Git: `winget install --id Git.Git -e --accept-source-agreements --accept-package-agreements`
2. Chạy bằng Git Bash:
   ```powershell
   & "C:\Program Files\Git\bin\bash.exe" -lc "curl -fsSL https://raw.githubusercontent.com/it-2sgroup/lark-tools/main/scripts/install.sh | bash"
   ```

Nếu máy đã có repo ở chỗ khác, chạy thẳng `bash <repo>/scripts/install.sh` cũng được. Script chạy lại bao nhiêu
lần cũng an toàn, và không đụng tới file `.env` đã có.

### Script làm gì (7 bước, tự động hết)

| # | Việc | Ghi chú |
|---|---|---|
| 1 | Cài `uv` nếu chưa có | Từ astral.sh, vào `~/.local/bin` |
| 2 | Tải repo vào `~/code/it-2sgroup/lark-tools` | Đã có thì `git pull`; máy không có git thì tải bản nén |
| 3 | Tạo `.venv` Python 3.12 | `uv` tự tải Python, không đụng Python hệ thống |
| 4 | Cài thư viện trong `requirements.txt` | Có cả gói `mcp` |
| 5 | Tạo `.env` từ `.env.example` | Key để trống; `.env` đã có thì giữ nguyên |
| 6 | Cấu hình Claude | Đăng ký MCP `lark-base` cho **Claude Code** (`~/.claude.json`, scope user) và **Claude Desktop** (nếu đã cài app); chèn quy tắc "link Base → dùng MCP" vào `~/.claude/CLAUDE.md` (giữa 2 dòng đánh dấu `lark-tools:start/end`, không đụng phần khác) |
| 7 | Kiểm tra | MCP server trả về 12 tool; báo tình trạng key |

## Bước 2: Đọc kết quả

Cài **thành công** khi cuối output có dòng:

```
✓ MCP lark-base chạy được: 12 tool (...)
```

Dòng `· Key Lark: CHƯA CÓ ...` là **bình thường** khi người dùng chưa cấp key.

## Bước 3: Báo người dùng (ngắn gọn)

Báo đúng 3 ý:
- Đã cài lark-tools tại `~/code/it-2sgroup/lark-tools` và đăng ký MCP `lark-base` cho Claude.
- **Cần người dùng cấp key Lark**: App ID + App Secret của app Lark (mặc định là app **KOC Booking Tools**).
  Có nhiều app thì gửi cả danh sách.
- Sau khi có key, **mở phiên Claude mới** (hoặc khởi động lại Claude) rồi gửi link Base để dùng.

---

## Khi người dùng cấp key

Ghi vào `~/code/it-2sgroup/lark-tools/.env` (sửa file bằng tool, **không nhắc lại giá trị secret trong chat**):

- **App mặc định** (MCP `lark-base` dùng app này): thay 2 dòng
  ```
  LARK_APP_ID=cli_...
  LARK_APP_SECRET=...
  ```
- **Nhiều app** (tuỳ chọn): thêm 1 dòng `LARK_APPS` dạng JSON trên **một dòng**. `key` đặt theo tên app,
  viết thường, nối bằng gạch ngang:
  ```
  LARK_APPS=[{"key":"koc-booking","label":"KOC Booking Tools","appId":"cli_...","appSecret":"..."},{"key":"sismo","label":"SISMO","appId":"cli_...","appSecret":"..."}]
  ```
  Khi người dùng nói "Base này đọc bằng app X" mà X không phải app mặc định: hoặc đổi `LARK_APP_ID`/`LARK_APP_SECRET`
  sang app X, hoặc chạy script với `LarkClient(app="<key>")`.
- **App tạo file** (tuỳ chọn): file mới tạo bằng `lark_create_file` mặc định dùng app có key `2sgroup`
  trong `LARK_APPS`. Muốn app khác thì thêm `LARK_FILE_APP=<key>`. Để chia sẻ được cho người ở tổ chức nào,
  `LARK_APPS` phải có app của tổ chức đó (app đó dùng để tra danh bạ).
- `LARK_DOMAIN` giữ `https://open.larksuite.com` (Lark quốc tế). Chỉ đổi sang `https://open.feishu.cn` nếu là Feishu.

Rồi kiểm tra (macOS/Linux; trên Windows thay `.venv/bin/python` bằng `.venv/Scripts/python.exe`):

```bash
~/code/it-2sgroup/lark-tools/.venv/bin/python ~/code/it-2sgroup/lark-tools/scripts/check_install.py
```

Kết quả đúng: `✓ Key Lark mặc định (...): đăng nhập OK`. Báo người dùng mở phiên Claude mới.

> Để đọc được 1 Base, app Lark phải được thêm làm **Collaborator** của Base đó (mở Base → `⋯` → thêm app).
> Việc này người dùng làm trong giao diện Lark, API không làm thay được.

> Tạo file và chia sẻ quyền cần thêm scope trên app (Developer Console → Permissions & Scopes):
> app tạo file cần `drive:drive`, `bitable:app`, `docx:document`, `sheets:spreadsheet`; **mọi** app trong
> `LARK_APPS` cần `contact:user.base:readonly`, `contact:user.email:readonly`, `contact:department.base:readonly`
> để tra danh bạ, và phạm vi danh bạ (Contacts Range) phải gồm người cần chia sẻ. Chia sẻ sang tổ chức khác cần
> tổ chức sở hữu file cho phép chia sẻ ra ngoài (Admin Console → bảo mật Docs/External sharing).

---

## Xử lý lỗi

| Lỗi | Cách khắc phục |
|---|---|
| `curl: command not found` | macOS/Linux luôn có curl. Trên Windows, chạy qua Git Bash như ở Bước 1 |
| `uv` cài xong nhưng không tìm thấy | `export PATH="$HOME/.local/bin:$PATH"` rồi chạy lại script |
| `git pull` lỗi (có thay đổi cục bộ) | Script tự bỏ qua và dùng bản đang có, không cần xử lý |
| `<thư mục> đã có file khác` | Chạy lại với `LARK_TOOLS_DIR=$HOME/code/lark-tools-2 bash install.sh` |
| Lỗi mạng khi tải Python/thư viện | Chạy lại script (an toàn) |
| `✗ MCP lark-base KHÔNG chạy` | Chạy `uv pip install --python .venv/bin/python -r requirements.txt` trong repo rồi chạy lại script |
| Lark `99991663` / `10014` | Sai App Secret → xin lại người dùng |
| Lark `1254003` / `1254005` / `403` | App chưa được thêm vào Base → người dùng thêm app làm Collaborator |
| Lark `91402 NOTEXIST` | Sai link Base, hoặc Base đã bị xoá |
| Claude chưa thấy tool `lark_*` | Phải mở phiên Claude mới hoặc khởi động lại app sau khi cài |

## Gỡ cài đặt

1. Xoá mục `lark-base` trong `mcpServers` của `~/.claude.json` (hoặc `claude mcp remove lark-base -s user`) và
   trong `claude_desktop_config.json` của Claude Desktop.
2. Xoá đoạn giữa `<!-- lark-tools:start` và `<!-- lark-tools:end -->` trong `~/.claude/CLAUDE.md`.
3. Xoá thư mục `~/code/it-2sgroup/lark-tools`.
