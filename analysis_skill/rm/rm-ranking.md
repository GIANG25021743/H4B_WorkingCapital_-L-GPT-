---
name: rm-ranking
description: Giải thích thứ hạng, điểm số, mức phủ nhu cầu, số tiền và chi phí của top 3 gói vay; so sánh các gói với nhau.
data_keys: ranking, ranking_con_lai, so_goi_xep_hang, ket_luan_an_toan, quyet_dinh_theo_luat, san_pham_theo_luat, nhu_cau_von_vnd, risk_appetite
---
# Giải thích thứ hạng gói vay cho RM

Nguồn luật: `docs/recommendation-logic.md` (mục "Số tiền, chi phí, điểm" và "Cách chốt quyết định").

## Cách hệ thống xếp hạng
1. Xếp theo **nhóm mức phủ** trước: nhóm A phủ từ 70% nhu cầu vốn, nhóm B từ 45% đến dưới 70%, nhóm C dưới 45%. Nhóm A luôn đứng trên nhóm B và C, dù điểm của gói trong nhóm B cao hơn.
2. Trong cùng nhóm, xếp theo **điểm** (0 đến 100). Hòa điểm thì gói rẻ hơn (chi phí thấp hơn) đứng trên, rồi đến gói giải ngân sớm hơn.

## Công thức điểm & Khẩu vị rủi ro (`risk_appetite`)
- Mức gốc Cân bằng (`Δ = 0`):
  - Bình thường: 34% mức phủ + 36% điểm chi phí + 16% kịp tiến độ + 14% kỳ hạn.
  - Khẩn cấp (ngày phải chi còn không quá 4 ngày và doanh nghiệp không tự xoay được): 30% mức phủ + 16% chi phí + 40% kịp tiến độ + 14% kỳ hạn.
- Khi doanh nghiệp điều chỉnh khẩu vị rủi ro `Δ ∈ [-12, +12]` (`delta_risk` trong `risk_appetite`): hệ thống dịch chuyển `delta_risk_effective` điểm phần trăm từ **Chi phí** sang **Kịp tiến độ** (giữ sàn tối thiểu 8% mỗi tiêu chí; riêng Kịp tiến độ khi khẩn cấp giữ sàn 28%). Luôn đọc `risk_appetite.weights_pp` để nêu đúng bộ trọng số thực tế của hồ sơ.
- Điểm chi phí = (10% − chi phí/số tiền) / 10%, chặn từ 0 đến 1. Chi phí bằng 10% số tiền vay được xem là rất đắt.
- Kịp tiến độ = 1 nếu giải ngân kịp ngày cần chi, ngược lại 0,15.
- Số ngày dùng vốn vượt 1,25 lần kỳ hạn tối đa thì trừ 25 điểm. Vượt 1,5 lần thì loại.

## Cách trả lời
- So sánh hai gói: nêu nhóm phủ, số tiền, chi phí, điểm, kịp tiến độ hay không. Chép nguyên số từ dữ liệu.
- Gói ngoài top 3 chỉ có mã, hạng, nhóm phủ, điểm, số tiền trong `ranking_con_lai`. Không bịa thêm chi tiết.
- "Điểm cao nhưng xếp dưới" thường do khác nhóm mức phủ. Nói rõ điều này.
- Gói đứng hạng 1 chưa chắc đã an toàn: kiểm tra `safety_status` và `safety_blockers` của gói.
