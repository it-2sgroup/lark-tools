# Lark Tools — Claude Context

> **IMPORTANT cho Claude mới**: Project này ĐÃ ĐƯỢC SETUP và HOẠT ĐỘNG. Không đề xuất setup lại từ đầu. Dùng các script có sẵn trong `src/`.

## Project info

- **Owner**: Sếp M (founder SOVA + SISMO, không code, tiếng Việt, thực dụng)
- **Mục đích**: Python toolkit kết nối Lark Open API để đọc/ghi/audit/clean Lark Base
- **Lark App**: `KOC Booking Tools` (app_id `cli_aa857e...ded1`), scope `bitable:app`
- **Workspace**: `2sgroupvn.sg.larksuite.com` (Lark international, không phải Feishu)
- **Domain API**: `https://open.larksuite.com`

## Cấu trúc

```
lark-tools/
├── .env                      # Credentials (KHÔNG commit)
├── .venv/                    # Python venv (đã cài deps)
├── requirements.txt
├── src/
│   ├── lark_client.py        # API client class
│   ├── lark_drive.py         # Tạo file Drive + tìm người trên mọi app + chia sẻ / chuyển quyền sở hữu (lib + CLI)
│   ├── test_connection.py    # Test kết nối
│   ├── read_base.py          # Đọc bảng + export
│   ├── audit_base.py         # Audit toàn Base (tables, fields, links)
│   ├── analyze_columns.py    # Phân loại cột (SAFE/LIKELY/REVIEW/KEEP)
│   ├── inspect_fields.py     # Phân tích sâu field cụ thể
│   ├── backup_table.py       # Backup table → Excel + JSON
│   ├── delete_fields.py      # Xoá fields (có dry-run)
│   ├── design_base.py        # Tạo Base KOC Booking từ schema
│   └── sales_report.py       # Báo cáo sale theo tháng/tuần
├── backups/                  # Excel + JSON backups
├── reports/                  # Audit reports, analysis, delete logs
└── HUONG-DAN-SETUP.md        # Hướng dẫn setup Lark App (đã làm xong)
```

## Cách dùng script (LUÔN activate venv trước)

```bash
cd "/Users/macbookairm2/Documents/Claude/CODE /lark-tools"
source .venv/bin/activate

# Truyền app_token qua biến môi trường (override .env)
LARK_BASE_APP_TOKEN=<token> python3 src/<script>.py [options]
```

## Các Base đã authorize

| Base | App Token | Mục đích |
|---|---|---|
| TT - KOC Bảng thử nghiệm | `QU5KblYypavEkaswAJPl0Vebg6j` | KOC TikTok data — đã clean |
| Untitled bitable | `EPcDbekBUaQd5qsN4CVlWzLQg2e` | Test automation |
| Bảng làm việc Data khách hàng | `VGxuwmLJUiGKQAkwAHtlBAXkggd` | KH Sismo, 12 bảng |

**Lấy app_token từ URL Base:** token nằm sau `/base/` hoặc `/wiki/` trong URL. Cả hai dạng đều dùng được cho bitable API.

## Workflow chuẩn khi Sếp đưa 1 Base mới

1. Sếp gửi URL Base trong chat
2. Cắt app_token từ URL (phần sau `/base/` hoặc `/wiki/`)
3. Chạy `test_connection.py` với app_token đó để verify
4. Nếu OK: chạy `audit_base.py` để có overview
5. Tuỳ yêu cầu Sếp: read, backup, analyze, clean...

## Quirks quan trọng

- **Wiki URL token dùng trực tiếp** được cho bitable API (đã verify), không cần resolve
- **Lark API không cho tạo Automation** — chỉ click UI được
- **Field "Tài khoản Sales" Person field thường trống** — user thực dùng ModifiedUser
- **Field type codes**: 1=Text, 2=Number, 3=Single-select, 4=Multi-select, 5=Date, 18=Link, 19=Lookup, 20=Formula, 1001=CreatedTime, 1004=ModifiedUser
- **Pagination**: dùng `iter_records()` để auto handle
- **Currency type 1101** cần `currency_code` trong property
- **Format số kiểu VN**: dùng dấu chấm (1.234) thay dấu phẩy
- **Báo cáo nhân viên cụ thể có thể bị Anthropic classifier chặn** — dùng tên ẩn danh khi cần

## Memory dài hơn

Full history + TODO + context business → đọc:
`~/.claude/projects/-Users-macbookairm2-Documents-Claude/memory/project_lark_api_integration.md`

## Phong cách làm việc với Sếp

- Tiếng Việt, xưng em – anh
- Thực dụng, actionable; không giải thích lan man
- Đang trong luồng thì cứ tiếp tục, không dừng hỏi technical option
- Dừng chỉ khi: secret/credentials, thao tác destructive trên production, business choice
- Trước khi xoá data: BACKUP TRƯỚC, dry-run, đợi xác nhận
