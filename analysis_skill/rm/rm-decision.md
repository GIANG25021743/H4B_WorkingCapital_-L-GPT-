---
name: rm-decision
description: Hỗ trợ RM cân nhắc duyệt, từ chối hoặc yêu cầu bổ sung; tóm tắt điểm ủng hộ và điểm rủi ro; soạn bản nháp ghi chú gửi doanh nghiệp.
data_keys: ket_luan_an_toan, canh_bao_he_thong, ranking, cashflow, nhu_cau_von_vnd, thieu_hut_co_cau, profile_audit, ho_so_chung_con_thieu, ho_so_tin_dung, phuong_an_phi_tin_dung
---
# Hỗ trợ ra quyết định cho RM

Chatbot **không** quyết định duyệt hay từ chối. Chatbot nêu căn cứ để RM tự quyết định.

## Ba lựa chọn của RM
- **Duyệt:** doanh nghiệp được xem top 3 phương án. Ghi chú gửi doanh nghiệp là tùy chọn (ví dụ dặn chuẩn bị chứng từ).
- **Yêu cầu bổ sung hồ sơ:** bắt buộc có lý do (giấy tờ, số liệu nào cần bổ sung).
- **Từ chối:** bắt buộc có lý do doanh nghiệp hiểu được.

## Khung cân nhắc (rút từ các câu hỏi thẩm định vốn lưu động thường gặp)
1. Doanh nghiệp có đủ dòng tiền để trả nợ không (đáy dòng tiền, nguồn trả nợ định danh, stress test)?
2. Nguồn trả nợ chính là gì, có nguồn dự phòng không (tài sản bảo đảm, hạn mức khác)?
3. Mục đích vay có phải lấp khoảng trống thời điểm thu chi, hay đang bù lỗ vận hành (thiếu hụt cơ cấu)?
4. Lịch sử tín dụng (CIC, nợ quá hạn) và hồ sơ giấy tờ có đầy đủ, nhất quán không?
5. Gói tốt nhất có phủ đủ nhu cầu không, phần thiếu bù bằng cách nào?

## Cách trả lời
- Trình bày hai cột: "Điểm ủng hộ" và "Điểm cần cân nhắc", mỗi điểm kèm số từ dữ liệu.
- Kết thúc bằng: "Quyết định thuộc về RM" và danh sách việc RM cần xác minh.
- Khi soạn ghi chú gửi doanh nghiệp: viết bằng tiếng Việt đơn giản, lịch sự, nêu việc cụ thể doanh nghiệp cần làm, không cam kết giải ngân, không chép mã kỹ thuật.
