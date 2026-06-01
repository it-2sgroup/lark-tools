# 🔧 Lark Tools — KOC Booking Management

Bộ tool Python để kết nối với **Lark Open API**:
- Đọc dữ liệu từ Lark Base hiện có
- Tự động tạo Base mới với schema đã thiết kế
- Tổng hợp dữ liệu, gửi báo cáo automation

---

## 🚀 Quick Start

### 1. Đọc hướng dẫn chi tiết
👉 **[HUONG-DAN-SETUP.md](./HUONG-DAN-SETUP.md)** — hướng dẫn từng bước tạo Lark App, lấy credential

### 2. Cài đặt
```bash
cd "/Users/macbookairm2/Documents/Claude/CODE /lark-tools"
pip3 install -r requirements.txt
cp .env.example .env
# Mở .env, điền App ID + Secret + App Token
```

### 3. Test kết nối
```bash
python3 src/test_connection.py
```

### 4. Đọc dữ liệu Base
```bash
python3 src/read_base.py                       # Bảng đầu tiên, 10 records
python3 src/read_base.py --table "Booking"     # Bảng cụ thể
python3 src/read_base.py --all --export data.xlsx  # Tất cả, xuất Excel
```

### 5. Tạo Base mới với schema KOC Booking
```bash
python3 src/design_base.py            # Dry-run: xem schema
python3 src/design_base.py --create   # Thật sự tạo Base
```

---

## 📂 Cấu trúc project

```
lark-tools/
├── HUONG-DAN-SETUP.md       ← Hướng dẫn setup Lark App (đọc trước!)
├── README.md                ← File này
├── .env.example             ← Template credential
├── .env                     ← Credential thật (KHÔNG commit)
├── .gitignore
├── requirements.txt
└── src/
    ├── lark_client.py       ← Client gọi Lark API
    ├── test_connection.py   ← Test kết nối
    ├── read_base.py         ← Đọc dữ liệu
    └── design_base.py       ← Tạo Base mới (KOC Booking)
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
