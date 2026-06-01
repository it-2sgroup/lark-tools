# Quy trình làm việc với Claude để xây Lark

> Bản này dành cho Sếp M. Mở ra mỗi khi muốn nhờ Claude dựng / sửa một quy trình trên Lark.
> Nguyên tắc gốc: **Anh mô tả NGHIỆP VỤ — Claude lo KỸ THUẬT.** Anh không cần biết Base, field, API là gì.

---

## 1. Hiểu 1 phút: một quy trình Lark "đầy đủ" gồm 3 tầng

| Tầng | Là gì (nói kiểu người) | Ai làm |
|---|---|---|
| **Dữ liệu** | Cái bảng để nhập và lưu (KOC, Booking, Thanh toán...) | Claude dựng 100% |
| **Tự động** | Việc máy tự chạy: kéo số liệu, nhắc deadline, báo cáo | Claude giữ trong code + cron |
| **Con người** | Form nhập, view lọc, dashboard, thông báo nhóm | Claude dựng phần lớn, anh click vài bước cuối |

→ **Mẹo vàng:** việc nào cần "suy nghĩ / tính toán" thì để Claude lo ở tầng Tự động. Lark Base chỉ làm chỗ **nhập và xem**. Như vậy né được giới hạn của Lark và anh đỡ thao tác tay.

---

## 2. Vòng làm việc 5 bước (lặp lại mỗi lần)

1. **Anh kể nhu cầu** — kể như kể chuyện cho nhân viên mới: ai làm, làm gì, lúc nào, muốn ra kết quả gì.
2. **Claude trình thiết kế** — Claude vẽ lại bảng/luồng bằng lời, **chờ anh gật** trước khi đụng tay. (Bước này quan trọng nhất — duyệt kỹ ở đây đỡ sửa về sau.)
3. **Anh duyệt hoặc sửa** — "ok làm đi" hoặc "thêm cái này, bỏ cái kia".
4. **Claude dựng** — tạo bảng, view, dashboard, nối cron tự động; báo lại link Lark.
5. **Anh dùng thử + phản hồi** — xài vài hôm, vướng đâu nói đó, Claude chỉnh.

---

## 3. Cách "đặt hàng" Claude cho nhanh (copy mẫu này)

Anh chỉ cần điền 4 dòng:

```
Việc: (vd: quản lý booking KOC / theo dõi đơn hàng / chấm công...)
Người dùng: (ai sẽ nhập, ai sẽ xem — vd: AM nhập, em xem báo cáo)
Muốn ra: (kết quả cuối — vd: biết chiến dịch nào đạt KPI, KOC nào hiệu quả)
Tự động giúp: (việc muốn máy tự lo — vd: tự kéo views/GMV, tự nhắc deadline)
```

Càng kể rõ "muốn ra cái gì", Claude càng dựng đúng. Không cần dùng từ kỹ thuật.

---

## 4. Claude tự quyết gì — hỏi anh gì

**Claude tự làm, không hỏi vặt:** chọn loại field, đặt tên cột, màu sắc, cách dựng view, viết code, sửa logic kỹ thuật.

**Claude sẽ DỪNG hỏi anh khi:**
- Liên quan **lựa chọn kinh doanh** (vd: free cast hay paid? ai được duyệt thanh toán?)
- Sắp **tạo / xoá thật** trên workspace Lark của anh (luôn xác nhận trước, xoá thì backup trước)
- Cần **mật khẩu / quyền truy cập** mới

→ Nghĩa là: anh cứ giao việc, Claude tự lo chi tiết, chỉ ngẩng lên hỏi đúng những chỗ chỉ anh mới quyết được.

---

## 5. Vài thói quen giúp việc nhanh hơn

- **Một lần một quy trình.** Làm xong booking KOC rồi qua cái khác, đừng ôm 5 cái cùng lúc.
- **Cho ví dụ thật.** "Booking thằng A cho chiến dịch Tết, giá 5 triệu, deadline 20/12" — một ví dụ cụ thể giúp Claude hiểu nhanh hơn ba đoạn mô tả chung chung.
- **Phản hồi bằng cái anh thấy.** "View này thiếu cột giá", "nhắc deadline sớm quá" — Claude tự dịch ra phần kỹ thuật.
- **Không hài lòng cứ nói thẳng.** Sửa lại rẻ, không mất gì.

---

## 6. Trạng thái hiện tại (cập nhật 2026-05-30)

- App Lark `KOC Booking Tools` + toolkit Python: ✅ đã chạy.
- Schema 7 bảng KOC Booking (`src/design_base.py`): ✅ đã thiết kế xong, **chưa dựng thật** (chờ xác nhận để chạy `--create`).
- Tự động (cron kéo metrics + nhắc deadline + báo cáo): ⏳ chưa làm.
- Báo cáo TikTok → Lark (`report-bot`): ✅ đang chạy, có thể tái dùng cơ chế gửi nhóm.
