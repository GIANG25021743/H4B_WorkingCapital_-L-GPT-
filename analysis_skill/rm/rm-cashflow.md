---
name: rm-cashflow
description: Giải thích nhu cầu vốn, đáy dòng tiền 26 tuần, mức an toàn, nguồn trả nợ, stress test và chi phí vay.
data_keys: cashflow, muc_an_toan_vnd, nhu_cau_von_vnd, thieu_hut_co_cau, nguon_tra_no_engine, sme_summary, ranking
---
# Giải thích dòng tiền, nguồn trả nợ và stress test cho RM

Nguồn luật: `docs/recommendation-logic.md` (mục "Nhu cầu vốn").

## Khái niệm
- **Số dư cuối tuần** = số dư đầu tuần + thu kỳ vọng − chi kỳ vọng, tính cho 26 tuần.
- **Đáy dòng tiền** = số dư thấp nhất trong 26 tuần và tuần nó xảy ra.
- **Mức an toàn** = lớn hơn của (14/30 chi phí vận hành tháng) và 30 triệu đồng, làm tròn đến nghìn đồng.
- **Nhu cầu vốn** = max(0, mức an toàn − đáy dòng tiền), làm tròn lên hàng triệu. Nhu cầu bằng 0 nghĩa là không cần vay.
- **Thiếu hụt cơ cấu**: biên lợi nhuận gộp thấp hơn tỷ lệ chi phí vận hành trên doanh thu. Khi đó vay vốn lưu động chỉ che lỗ, không nên vay.
- **Nguồn trả nợ**: khoản thu cụ thể (hóa đơn phải thu, đơn hàng, chứng từ xuất, vụ mùa) về trước hoặc đúng ngày trả nợ. Nguồn chính phải là dòng tiền hoạt động, tài sản bảo đảm chỉ là nguồn dự phòng.
- **Stress test**: thu giảm 5% và chi tăng 5%, hoặc khoản thu dùng trả nợ về trễ 14 ngày. `stress_risk = 1` nghĩa là ít nhất một kịch bản làm dòng tiền thiếu.
- **Chi phí vay** = số tiền × (lãi suất năm × số ngày dùng vốn / 365 + phí khoản vay).

## Cách trả lời
- Luôn nêu số từ dữ liệu (đáy, tuần đáy, mức an toàn, nhu cầu). Không tự tính lại.
- Diễn đạt ví dụ đời thường: "tiền mặt thấp nhất của doanh nghiệp là X vào tuần Y, thấp hơn mức an toàn Z".
- Stress test: nêu số dư thấp nhất của hai kịch bản (`stress_5pct_min_vnd`, `stress_delay14_min_vnd`) nếu có.
- Nếu `nguon_tra_no_engine` trống, nói rõ chưa có nguồn trả nợ định danh và RM cần xác minh nguồn thu.
