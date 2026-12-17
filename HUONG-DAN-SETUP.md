# 🚀 HƯỚNG DẪN SETUP LARK API — TỪNG BƯỚC

> Mục tiêu: Sau khi làm xong, em (Claude) sẽ đọc được dữ liệu trong Lark Base của anh và thiết kế Base mới tự động.

---

## 📋 Tổng quan 4 bước

```
[Bước 1] Tạo Custom App trên Lark Developer Console
   ↓
[Bước 2] Cấp quyền (Permissions/Scopes) cho App
   ↓
[Bước 3] Publish App + Add vào Base
   ↓
[Bước 4] Lấy credentials → đưa em → chạy script test
```

⏱️ Thời gian: **15-20 phút**

---

## 🔵 BƯỚC 1: Tạo Custom App

### 1.1 Mở Lark Developer Console
Anh truy cập:

- **Nếu dùng Lark (quốc tế / VN):** https://open.larksuite.com/app
- **Nếu dùng Feishu (Trung Quốc):** https://open.feishu.cn/app

> 💡 Cách phân biệt: vào Lark của anh xem URL — `larksuite.com` là Lark, `feishu.cn` là Feishu.

### 1.2 Đăng nhập
Đăng nhập bằng tài khoản Lark của anh (phải là **Admin** hoặc được Admin uỷ quyền tạo app).

### 1.3 Tạo App mới
- Click nút **"Create Custom App"** (Tạo ứng dụng tuỳ chỉnh)
- Điền:
  - **App Name:** `KOC Booking Tools` (hoặc tên anh muốn)
  - **Description:** `Tool tự động hoá Booking KOC TikTok`
  - **App Icon:** upload logo (tuỳ chọn)
- Click **"Create"**

### 1.4 Lấy App ID + App Secret
Sau khi tạo, anh sẽ thấy trang **Credentials & Basic Info**:

```
App ID:     cli_a1b2c3d4e5f6g7h8       ← copy
App Secret: xY9zAbCdEfGhIjKlMnOpQrSt   ← copy
```

🔒 **GIỮ BÍ MẬT 2 thông tin này** — coi như mật khẩu hệ thống.

---

## 🟢 BƯỚC 2: Cấp quyền cho App

### 2.1 Vào tab "Permissions & Scopes"
Trong trang App, chọn menu **"Permissions & Scopes"** (Quyền & Phạm vi).

### 2.2 Thêm các scope cần thiết
Click **"Add Permission"** và tìm + chọn các quyền sau:

#### 📊 Quyền cho Lark Base (Bitable)
| Scope | Mô tả | Bắt buộc? |
|---|---|---|
| `bitable:app` | Tạo/sửa/xoá Base, table, field, record | ✅ Bắt buộc |
| `bitable:app:readonly` | Đọc Base (nếu chỉ muốn readonly) | ⚠️ Thay thế cho `bitable:app` nếu chỉ đọc |

#### 💬 Quyền gửi tin nhắn (cho automation báo cáo)
| Scope | Mô tả | Bắt buộc? |
|---|---|---|
| `im:message` | Gửi tin nhắn đến user/group | ⚪ Tuỳ chọn |
| `im:message:send_as_bot` | Gửi tin nhắn dưới dạng bot | ⚪ Tuỳ chọn |
| `im:chat` | Đọc thông tin group chat | ⚪ Tuỳ chọn |

#### 👤 Quyền user info (để map Person field)
| Scope | Mô tả | Bắt buộc? |
|---|---|---|
| `contact:user.base:readonly` | Đọc info nhân viên (tên) | ⚪ Tuỳ chọn — cần để chia sẻ file theo tên |
| `contact:user.email:readonly` | Đọc email nhân viên | ⚪ Tuỳ chọn — cần để chia sẻ file theo email |
| `contact:department.base:readonly` | Đọc phòng ban (để lấy đủ người trong phòng ban được cấp) | ⚪ Tuỳ chọn — cần để chia sẻ file |
| `contact:user.id:readonly` | Đọc User ID | ⚪ Tuỳ chọn |

#### 📁 Quyền Drive (cho file/attachment)
| Scope | Mô tả | Bắt buộc? |
|---|---|---|
| `drive:drive` | Upload/download file attachment, tạo thư mục, **chia sẻ quyền file** | ⚪ Tuỳ chọn — cần cho `lark_create_file` / `lark_share_file` |
| `sheets:spreadsheet` | Tạo bảng tính | ⚪ Tuỳ chọn — cần khi tạo Sheet |

#### 📄 Quyền Doc/Wiki/Calendar (chỉ cần nếu dùng MCP server `lark-official`)
| Scope | Mô tả | Bắt buộc? |
|---|---|---|
| `docx:document` | Đọc/import/search Lark Docs | ⚪ Tuỳ chọn — cần cho `docx.*` |
| `wiki:wiki` | Tìm & đọc node Wiki | ⚪ Tuỳ chọn — cần cho `wiki.*` |
| `calendar:calendar` | Tạo/sửa sự kiện, xem lịch rảnh/bận | ⚪ Tuỳ chọn — cần cho `calendar.*` |

> ✅ **Tối thiểu cho test ban đầu:** chỉ cần `bitable:app` là đủ.
> 💡 Muốn biết chính xác 1 tool cần scope nào: tra tên tool trong [docs/LARK_MCP_TOOLS_CATALOG.md](./docs/LARK_MCP_TOOLS_CATALOG.md) rồi xem link tài liệu API tương ứng.

### 2.3 Submit để Admin duyệt (nếu cần)
- Nếu anh là Admin: quyền được active ngay
- Nếu không phải Admin: gửi yêu cầu → Admin Lark Workspace duyệt

---

## 🟡 BƯỚC 3: Publish App + Add vào Base

### 3.1 Publish App (Release version)
- Vào tab **"Version Management & Release"**
- Click **"Create Version"** → điền:
  - **Version:** `1.0.0`
  - **Update Note:** `Initial release`
  - **Availability:** chọn **"All Members"** (hoặc nhóm cụ thể)
- Click **"Submit for Release"**
- Admin (anh) approve → App active

### 3.2 Add App vào Lark Base anh muốn cho phép truy cập

Mở **Lark Base** mà anh muốn em đọc/sửa:

1. Click icon **"..."** (3 chấm) ở góc trên phải → **"Base Settings"** (Cài đặt Base)
2. Chọn tab **"Add-ons"** hoặc **"Authorized Apps"**
3. Click **"Add"** → tìm tên app `KOC Booking Tools` → **Authorize**

> ⚠️ **Quan trọng:** App chỉ truy cập được Base nào được add vào đó. Đây là cơ chế bảo mật của Lark.

### 3.3 Lấy App Token của Base
Mở Base trên trình duyệt, copy URL:

```
https://xxx.larksuite.com/base/bascnABC123XYZ456?table=tblXXX&view=vewYYY
                              └────── đây là App Token ──────┘
```

Phần `bascnABC123XYZ456` là **App Token** của Base này — em cần thông tin này.

---

## 🔴 BƯỚC 4: Đưa credentials cho em + chạy test

### 4.1 Tạo file `.env` (KHÔNG commit lên Git!)

Trong folder `lark-tools`, copy file `.env.example` thành `.env`:

```bash
cp .env.example .env
```

Mở `.env`, điền vào:

```ini
LARK_DOMAIN=https://open.larksuite.com
LARK_APP_ID=cli_a1b2c3d4e5f6g7h8
LARK_APP_SECRET=xY9zAbCdEfGhIjKlMnOpQrSt

# Một hoặc nhiều App Token của Base (cách nhau bằng dấu phẩy)
LARK_BASE_APP_TOKEN=bascnABC123XYZ456
```

> 📌 Nếu dùng Feishu: đổi `LARK_DOMAIN=https://open.feishu.cn`

### 4.2 Cài Python dependencies

```bash
cd lark-tools
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 4.3 Chạy script test kết nối

```bash
python3 src/test_connection.py
```

Kết quả mong đợi:
```
✅ Lấy tenant_access_token thành công
✅ Kết nối được Base: <tên base của anh>
📋 Danh sách bảng trong Base:
   - Bảng 1: tbl_xxx (KOC Database)
   - Bảng 2: tbl_yyy (Chiến dịch)
   ...
```

Nếu báo lỗi, em sẽ xử lý:
- `99991663`: Sai App ID/Secret
- `1254003`: Chưa add app vào Base
- `91402`: Sai App Token

### 4.4 Đọc thử dữ liệu

```bash
python3 src/read_base.py
```

Script sẽ:
- List tất cả bảng trong Base
- Đọc 10 record đầu của bảng đầu tiên
- In ra terminal

---

## ✅ Khi nào xong Bước 4

Anh báo em "**đã chạy được test_connection.py**", em sẽ:
1. Phân tích cấu trúc Base hiện tại của anh
2. Đề xuất schema 7 bảng đã thiết kế
3. Viết script tạo Base mới tự động
4. Setup automation (báo cáo, sync stats...)

---

## 🆘 Gặp lỗi? Hỏi em ngay

Gửi em screenshot lỗi hoặc copy paste error message — em sẽ debug giúp anh.

## 📚 Tài liệu chính thức

- Lark Open Platform: https://open.larksuite.com/document/home/index
- Bitable API Reference: https://open.larksuite.com/document/server-docs/docs/bitable-v1/app/overview
- SDK Python chính thức: https://github.com/larksuite/oapi-sdk-python
