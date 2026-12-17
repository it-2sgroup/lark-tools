# 🔧 Lark Tools — Lark/Feishu OpenAPI toolkit + MCP servers

Bộ tool Python để kết nối với **Lark (Feishu) Open API**, dùng như:
- Script CLI: đọc/ghi/audit/backup Lark Base (Bitable), báo cáo, dựng Base mới
- **MCP server** cho Claude Code / Claude Desktop / bất kỳ MCP client nào

---

> 🤖 **Cài tự động cho Claude (AI agent):** làm theo [CAI-DAT-CHO-CLAUDE.md](./CAI-DAT-CHO-CLAUDE.md), một lệnh, không cần hỏi người dùng.

## 🚀 Quick Start — chạy được sau khi clone

### 0. Yêu cầu
- Python 3.10+
- Node.js + npx (chỉ cần nếu dùng server `lark-official`/`lark-official-full`)
- 1 **Lark Custom App** đã tạo (App ID + App Secret) — xem [HUONG-DAN-SETUP.md](./HUONG-DAN-SETUP.md) nếu chưa có

> Mỗi người clone repo này phải **tự tạo App Lark của riêng mình** trên tổ chức Lark của họ. Repo không đi kèm bất kỳ App ID/Secret/App Token thật nào — `.env` và `bases.json` bị gitignore, chỉ có file `.example` làm mẫu.

### 1. Cài đặt
```bash
git clone https://github.com/it-2sgroup/lark-tools.git
cd lark-tools
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt   # gồm cả gói mcp cho MCP server
cp .env.example .env
# Mở .env, điền LARK_APP_ID / LARK_APP_SECRET / LARK_DOMAIN / LARK_BASE_APP_TOKEN
```

### 2. Test kết nối
```bash
python3 src/test_connection.py
```

### 3. Đọc dữ liệu Base
```bash
python3 src/read_base.py                       # Bảng đầu tiên, 10 records
python3 src/read_base.py --table "Booking"     # Bảng cụ thể
python3 src/read_base.py --all --export data.xlsx  # Tất cả, xuất Excel
```

### 4. Tạo Base mới với schema KOC Booking (tuỳ chọn, ví dụ mẫu)
```bash
python3 src/design_base.py            # Dry-run: xem schema
python3 src/design_base.py --create   # Thật sự tạo Base
```

---

## 🔌 Dùng làm MCP server (Claude Code / Claude Desktop)

Repo có sẵn 3 MCP server, cấu hình trong file `.mcp.json` ở project dùng repo này (không tự sinh sẵn — bạn cần tạo, xem mẫu bên dưới):

```json
{
  "mcpServers": {
    "lark-base": {
      "command": "/đường-dẫn-tới/lark-tools/.venv/bin/python",
      "args": ["/đường-dẫn-tới/lark-tools/src/mcp_server.py"],
      "env": { "LARK_ENV_FILE": "/đường-dẫn-tới/lark-tools/.env" }
    },
    "lark-official": {
      "command": "/đường-dẫn-tới/lark-tools/.venv/bin/python",
      "args": ["/đường-dẫn-tới/lark-tools/src/mcp_official_launcher.py"],
      "env": { "LARK_ENV_FILE": "/đường-dẫn-tới/lark-tools/.env" }
    },
    "lark-official-full": {
      "command": "/đường-dẫn-tới/lark-tools/.venv/bin/python",
      "args": ["/đường-dẫn-tới/lark-tools/src/mcp_official_full_launcher.py"],
      "env": { "LARK_ENV_FILE": "/đường-dẫn-tới/lark-tools/.env" }
    }
  }
}
```

| Server | Tool | Cần scope Lark App |
|---|---|---|
| `lark-base` | 12 tool Bitable tự viết (list/overview/schema/query/create/update/delete record & field, backup, gửi tin) — dùng file `bases.json` (copy từ `bases.example.json`) để đăng ký nhiều Base. Thêm 6 tool **tạo file, chia sẻ & chuyển quyền sở hữu**: `lark_create_file`, `lark_share_file`, `lark_find_person`, `lark_file_members`, `lark_set_link_share`, `lark_transfer_owner` (logic ở `src/lark_drive.py`) | `bitable:app`, `im:message` (nếu dùng `lark_send_message`); tạo file & chia sẻ cần thêm `drive:drive`, `docx:document`, `sheets:spreadsheet`, `contact:user.base:readonly`, `contact:user.email:readonly`, `contact:department.base:readonly` |
| `lark-official` | 11 tool chính thức: Doc (đọc/import/search doc, permission Drive, Wiki) + Calendar | `docx:document`, `drive:drive`, `wiki:wiki`, `calendar:calendar` |
| `lark-official-full` | Toàn bộ **1.255 tool** của gói `@larksuiteoapi/lark-mcp` — xem danh mục đầy đủ ở [docs/LARK_MCP_TOOLS_CATALOG.md](./docs/LARK_MCP_TOOLS_CATALOG.md) | Tuỳ tool gọi tới — chỉ tool nào **App của bạn có scope tương ứng** mới chạy được, còn lại sẽ lỗi 403/permission denied |

Sau khi sửa `.mcp.json`, **khởi động lại Claude Code/Claude Desktop** để nạp server mới.

---

## 📂 Cấu trúc project

```
lark-tools/
├── HUONG-DAN-SETUP.md              ← Hướng dẫn tạo Lark App + scope (đọc trước!)
├── README.md                       ← File này
├── .env.example                    ← Template credential
├── .env                            ← Credential thật (KHÔNG commit, đã gitignore)
├── bases.example.json              ← Template đăng ký nhiều Base cho lark-base
├── bases.json                      ← Đăng ký Base thật (KHÔNG commit, đã gitignore)
├── docs/LARK_MCP_TOOLS_CATALOG.md  ← Danh mục 1255 tool của lark-official-full
├── requirements.txt
└── src/
    ├── lark_client.py                    ← Client gọi Lark API
    ├── mcp_server.py                     ← MCP server "lark-base" (Bitable tự viết)
    ├── mcp_official_launcher.py          ← MCP server "lark-official" (preset doc+calendar)
    ├── mcp_official_full_launcher.py     ← MCP server "lark-official-full" (toàn bộ 1255 tool)
    ├── lark_all_tools.txt                ← Danh sách tên 1255 tool feed cho -t
    ├── test_connection.py                ← Test kết nối
    ├── read_base.py                      ← Đọc dữ liệu
    └── design_base.py                    ← Tạo Base mới (ví dụ KOC Booking)
```

---

## 🎯 Schema "KOC Booking Management" (7 bảng)

| # | Bảng | Vai trò |
|---|---|---|
| 1 | **Nhân sự** | Account Manager team |
| 2 | **Brand** | Khách hàng / Nhãn hàng |
| 3 | **KOC** | Master 20.000+ KOC TikTok |
| 4 | **Chiến dịch** | Campaign từ Brand |
| 5 | **Booking** ⭐ | Junction: KOC × Chiến dịch (bảng làm việc) |
| 6 | **Thanh toán** | Lịch sử thanh toán cho Booking |
| 7 | **Nội dung** | Content draft của KOC |

Quan hệ: `Brand → Chiến dịch → Booking ← KOC` · `Booking → Thanh toán` · `Booking → Nội dung`

---

## 🆘 Troubleshooting

| Lỗi | Nguyên nhân | Cách fix |
|---|---|---|
| `LARK_APP_ID is missing` | Chưa tạo file .env | `cp .env.example .env` |
| Lark code `99991663` | App Secret sai | Copy lại từ Lark Developer Console |
| Lark code `1254003` | App chưa được add vào Base | Mở Base → ⋯ → Add-ons → Authorize |
| Lark code `1254004` | App Token sai | Copy lại từ URL Base |
| Lark code `99991672` | Thiếu scope `bitable:app` | Thêm scope + Release version mới |

Gặp lỗi khác? Gửi screenshot cho Claude để debug.
