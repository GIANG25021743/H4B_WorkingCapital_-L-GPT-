---
name: rm-eligibility
description: Giải thích vì sao một gói vay bị loại (mã R01 đến R10), các cờ chặn an toàn sau vay (safety_blockers), và doanh nghiệp cần làm gì để đủ điều kiện.
data_keys: rejected_eligibility, rejected_baseline, ranking, ho_so_tin_dung
---
# Giải thích điều kiện sản phẩm và cờ chặn cho RM

Nguồn: `analysis_skill/references/error-codes.md` (đầy đủ mã R01 đến R10 và các cờ chặn). Tra cứu mã ở đó, không suy đoán nguyên nhân khác.

## Hai lớp kiểm tra khác nhau
1. **Điều kiện sản phẩm (R01 đến R10):** hồ sơ có đủ điều kiện cơ bản của sản phẩm không (CIC, thâm niên, doanh thu, ngành, tài sản bảo đảm, nguồn tài trợ...). Không đạt thì sản phẩm bị loại hẳn (`rejected_eligibility`).
2. **Cổng an toàn sau vay (`safety_blockers`):** gói đã đạt R01 đến R10 nhưng mô phỏng dòng tiền sau khi vay cho thấy rủi ro (thiếu nguồn trả nợ, số dư âm sau vay, giải ngân trễ...). Gói vẫn nằm trong bảng xếp hạng nhưng bị đánh dấu chưa an toàn.

## Cách trả lời
- Nêu mã kèm lời giải thích bằng lời, ví dụ "R04 (doanh thu 12 tháng thấp hơn mức tối thiểu của sản phẩm)".
- Nói điều doanh nghiệp có thể làm (bổ sung tài sản bảo đảm, chờ đủ thâm niên, bổ sung chứng từ...) và nhắc đó là điều kiện cần xác minh, không cam kết kết quả.
- R02 liên quan CIC: dữ liệu CIC đến từ bước tra cứu sau khi doanh nghiệp đồng ý, nằm trong `ho_so_tin_dung`.
- Không đề xuất RM "bỏ qua" quy tắc. Ngoại lệ là quyết định của RM và cấp có thẩm quyền, không phải của chatbot.
