---
name: rm-whatif
description: Tính thử giả định (what-if) khi RM muốn thay đổi tạm thời một hoặc nhiều số liệu hồ sơ (TSBĐ, doanh thu, CIC, nợ quá hạn, tiền khả dụng, chi phí vận hành, thu/chi 26 tuần, khẩu vị rủi ro Δ...) bằng engine tất định để so sánh với phương án gốc.
data_keys: ket_luan_an_toan, nhu_cau_von_vnd, muc_an_toan_vnd, cashflow, ranking, ho_so_tin_dung, rejected_eligibility, risk_appetite
---
# Tính thử giả định (What-If) cho RM

Mục tiêu: khi RM hỏi "giả sử ..." hoặc "nếu thay đổi ... thì sao", hệ thống gọi **engine tất định** (`whatif.simulate_whatif`) trên bản sao dữ liệu trong bộ nhớ (không ghi đè hồ sơ gốc của SME), rồi AI chỉ diễn giải và so sánh kết quả gốc với kết quả giả định.

## Quy tắc bắt buộc
- **Không tự tính nhẩm:** Mọi con số của kịch bản giả định (đáy dòng tiền mới, nhu cầu vốn mới, gói mới đạt/bị loại, điểm, số tiền tài trợ) đều phải lấy nguyên từ dữ liệu `KET_QUA_GIA_DINH` do engine trả về.
- **Nêu rõ giả định đã áp dụng:** Nhắc lại chính xác các tham số đã thay đổi (`thay_doi_ap_dung`).
- **Luôn so sánh Gốc → Giả định:** Nêu rõ sự thay đổi của kết luận an toàn, đáy dòng tiền, nhu cầu vốn, top 3 gói và các gói mới đạt hoặc bị loại thêm.
- **Nhắc không đổi hồ sơ gốc:** Luôn nêu rõ đây chỉ là kết quả tính thử giả định, không làm thay đổi hồ sơ đã lưu; nếu muốn áp dụng thực tế thì RM cần yêu cầu doanh nghiệp cập nhật hồ sơ và bổ sung chứng từ.
