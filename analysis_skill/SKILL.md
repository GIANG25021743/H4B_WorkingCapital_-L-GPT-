---
name: sme-analysis
description: >-
  Phân tích dòng tiền 26 tuần, nhu cầu vốn lưu động, điều kiện sản phẩm vay (R01-R10),
  chẩn đoán hồ sơ thiếu/yếu theo sme_id từ cơ sở dữ liệu SQLite, và hỗ trợ doanh nghiệp
  đã đăng nhập cập nhật từng mục hồ sơ qua hội thoại. Kích hoạt khi người dùng yêu cầu
  đánh giá doanh nghiệp theo sme_id, kiểm tra hồ sơ thiếu gì, cập nhật hồ sơ doanh nghiệp,
  hoặc tư vấn phương án vốn lưu động cho SME / RM.
---

# SME Working Capital Analysis & Profile Assistant Skill

Skill này kết nối AI Agent với hệ thống đánh giá vốn lưu động tất định V3 và kho lưu trữ SQLite (`storage/working_capital.db`).

## Nguyên tắc cốt lõi

1. **Tách biệt lưu trữ và phân tích:** Hàm phân tích (`analyze_case.py`) **chỉ nhận `sme_id`** và đọc dữ liệu từ các bảng đã lưu trong Database. Tuyệt đối **không** tự cộng trừ dòng tiền 26 tuần hay tự chấm luật `R01–R10` bằng suy luận của LLM.
2. **Bắt buộc kiểm tra đăng nhập trước khi sửa hồ sơ:** Doanh nghiệp chỉ được cập nhật hồ sơ qua hội thoại nếu đang có phiên đăng nhập hoạt động trên App (`sme_sessions`). Không bao giờ ghi thẳng vào SQLite bỏ qua kiểm tra phiên đăng nhập của `manage_profile.py`.
3. **Không bịa số liệu tài chính:** Khi doanh nghiệp cập nhật thiếu thông tin, không tự điền số giả định — hãy chỉ rõ họ đang thiếu trường nào và ảnh hưởng ra sao đến kết quả đánh giá.

---

## Quy trình 1: Phân tích hồ sơ doanh nghiệp qua `sme_id`

Khi người dùng yêu cầu phân tích/đánh giá một doanh nghiệp:

1. **Xác định `sme_id`:**
   - Nếu người dùng đã nêu `sme_id` (ví dụ `SME1091`, `SME1351`), dùng mã đó.
   - Nếu người dùng nói *"phân tích hồ sơ của tôi"* mà chưa nêu mã, kiểm tra phiên đang đăng nhập:
     ```powershell
     python manage_profile.py whoami
     ```
2. **Gọi công cụ phân tích tất định theo `sme_id`:**
   ```powershell
   python analyze_case.py <SME_ID> --summary-only --save-run --delta-risk 0
   ```
   *(Nếu doanh nghiệp có chỉ định khẩu vị rủi ro ưu tiên giảm chi phí hoặc ưu tiên kịp tiến độ, có thể phân loại qua `core.risk_appetite.classify_preference(...)` hoặc truyền `--delta-risk` trong `[-12, +12]`. Nếu cần xem chi tiết bảng dòng tiền mô phỏng sau vay 26 tuần, bỏ `--summary-only` và thêm `--include-simulations`).*
3. **Đọc `analysis_mode` và `profile_audit` trong JSON trả về để tư vấn đúng cấp độ:**
   - **Trường hợp `INCOMPLETE_PROFILE` (Tài khoản mới / thiếu thông tin cơ bản):**
     - Nêu rõ tỷ lệ hoàn thiện hiện tại (`profile_audit.completeness_pct%`).
     - Liệt kê cụ thể các bảng và trường bắt buộc đang thiếu trong `profile_audit.missing_critical_items` và giải thích vì sao thiếu mục đó thì chưa chấm điểm vay được.
     - Đề nghị hỗ trợ doanh nghiệp cập nhật ngay qua hội thoại (nếu đã đăng nhập) hoặc trên Web App (`http://127.0.0.1:8000`).
   - **Trường hợp `PRELIMINARY_ELIGIBILITY_ONLY` (Đã có hồ sơ pháp lý + tài chính + CIC, nhưng thiếu dòng tiền 26 tuần):**
     - Trình bày kết quả sàng lọc sơ bộ các sản phẩm đạt/bị loại theo Phụ lục A (`R01–R10`).
     - Cảnh báo rõ doanh nghiệp đang thiếu **Dự báo dòng tiền 26 tuần (`weekly_cashflow_forecasts`)** nên chưa tính được đáy dòng tiền, nhu cầu vốn lưu động BTC và mô phỏng khả năng trả nợ.
   - **Trường hợp `FULL_EVALUATION` (Đủ dữ liệu chạy mô hình 26 tuần):**
     - Trình bày báo cáo đầy đủ theo 5 mục:
       1. **Đánh giá chất lượng hồ sơ (`profile_audit`):** Nêu `% hoàn thiện` và cảnh báo ngay các điểm yếu/thiếu sót trong `weakness_and_warning_items` (ví dụ: thiếu giấy tờ pháp lý, chưa kê khai hóa đơn phải thu chi tiết đối ứng, thiếu đơn hàng...).
       2. **Dòng tiền 26 tuần & Nhu cầu vốn (`cashflow_forecast.summary`):** Số dư mở đầu, đáy dòng tiền (`so_du_thap_nhat_vnd`, tuần chạm đáy), các đợt âm, đệm an toàn BTC, nhu cầu vốn (`nhu_cau_von_btc_vnd`) và cờ lỗ cơ cấu (`thieu_hut_co_cau`).
       3. **Sàng lọc sản phẩm (`eligibility`):** Các sản phẩm đạt và lý do các sản phẩm bị loại theo `R01–R10` (tra cứu tại [error-codes.md](./references/error-codes.md)).
       4. **Phương án tài trợ & Rủi ro (`financing_evaluations`, `recommendation_draft`):** Sản phẩm đề xuất (hoặc lý do không có sản phẩm nào vượt cổng an toàn `safety_blockers`), số tiền, chi phí ước tính, nguồn trả nợ định danh (`repayment_sources`), kết quả Stress Test (`stress_risk`), và so sánh phương án VPBank.
       5. **Checklist hồ sơ & Hành động tiếp theo:** Giấy tờ chung còn thiếu (`ho_so_chung_con_thieu`), chứng từ sản phẩm cần RM xác minh (`product_docs_to_verify`), và khuyến nghị phi tín dụng (`phuong_an_phi_tin_dung`).

---

## Quy trình 2: Hỗ trợ doanh nghiệp cập nhật hồ sơ qua hội thoại

Khi doanh nghiệp muốn bổ sung hoặc chỉnh sửa thông tin hồ sơ ngay trong cuộc trò chuyện:

1. **Kiểm tra phiên đăng nhập hoạt động:**
   ```powershell
   python manage_profile.py whoami --sme-id <SME_ID>
   ```
   - Nếu `is_logged_in: false`: Thông báo doanh nghiệp cần đăng nhập trên Web App (`python run_app.py` -> `http://127.0.0.1:8000`) trước khi cập nhật hồ sơ.
2. **Chuẩn hóa dữ liệu cần cập nhật:**
   - Tra cứu tên trường, kiểu dữ liệu và giá trị hợp lệ của từng bảng trong [profile-sections.md](./references/profile-sections.md).
   - Nếu người dùng cung cấp thiếu thông số hoặc mâu thuẫn (ví dụ: chọn `loai_tsbd = "khong"` nhưng khai giá trị TSBĐ > 0), hỏi lại để xác nhận rõ.
3. **Cập nhật đúng bảng qua `manage_profile.py`:**
   - Lưu payload JSON tạm (hoặc truyền chuỗi JSON) và gọi:
     ```powershell
     python manage_profile.py update --sme-id <SME_ID> --section <profile|financial|credit|weekly|ar|ap|orders|docs> --data <duong_dan_json_hoac_chuoi_json>
     ```
4. **Phân tích lại ngay sau khi cập nhật:**
   - Gọi lại `python analyze_case.py <SME_ID> --summary-only --save-run` để thông báo mức độ hoàn thiện mới và kết quả đánh giá cập nhật.

---

## Vai trò, đồng ý của doanh nghiệp và luồng RM duyệt

- **Đồng ý và CIC:** trước khi phân tích, doanh nghiệp phải đồng ý chia sẻ dữ liệu cho ngân hàng và ủy quyền tra cứu CIC (popup xác nhận trên Web App). Nhóm nợ CIC và nợ quá hạn do ngân hàng tra cứu sau bước này, không hỏi và không nhập tay.
- **Hai vai trò:**
  - **Doanh nghiệp (SME):** cập nhật hồ sơ, bấm Phân tích, xem kết quả chất lượng hồ sơ. Doanh nghiệp thấy ngay top 3 gói do hệ thống chọn dưới dạng **đề xuất tạm thời**. Trong lúc chờ, giao diện hiện trạng thái "chờ RM duyệt". Khi RM phản hồi, trạng thái (duyệt, yêu cầu bổ sung, từ chối) và ghi chú của RM hiện cùng các gói. Bản gửi RM gồm các gói vay và thông tin doanh nghiệp, không kèm lời AI giải thích dành cho doanh nghiệp.
  - **RM:** xem hàng chờ, xem top 3 phương án hệ thống chọn, quyết định Duyệt / Yêu cầu bổ sung / Từ chối kèm lý do hoặc ghi chú gửi doanh nghiệp, và dùng chatbot nghiệp vụ.
- **Chatbot RM** (`chat/rm_chatbot.py`): khớp câu hỏi giả định (what-if) để gọi engine tính thử trên bản sao in-memory (`scenarios/whatif.py`, không ghi đè DB) nếu RM muốn thử đổi số liệu; nếu không thì khớp câu hỏi thường gặp trước (đáp án soạn sẵn trong `chat/rm_faq.py`), nếu chưa khớp thì chọn tối đa 2 mô-đun trong `rm/` (`rm-ranking`, `rm-eligibility`, `rm-cashflow`, `rm-profile`, `rm-decision`, `rm-whatif`) và chỉ nạp dữ liệu của các mô-đun đó. Không nạp tất cả mô-đun cho mỗi câu hỏi.
- **Văn phong theo vai trò:** giải thích cho SME dùng ngôn ngữ đời thường và không chép mã kỹ thuật. Giải thích cho RM vẫn dễ hiểu nhưng giữ mã (ví dụ R05) kèm lời giải thích và số liệu đầy đủ.

---

## Rào chắn an toàn bắt buộc (Guardrails)

- **Chỉ là dự thảo nội bộ cho RM:** Luôn nêu rõ trạng thái `DRAFT_RM_REVIEW_REQUIRED` (`loan_approved = 0`). Tuyệt đối không kết luận doanh nghiệp "đã được duyệt vay" hay "chắc chắn được giải ngân".
- **Thiếu hụt cơ cấu (`thieu_hut_co_cau = 1`):** Khi biên lợi nhuận gộp thấp hơn tỷ lệ OPEX/doanh thu và nhu cầu vốn vượt OPEX tháng, phải khuyến nghị tái cơ cấu chi phí/biên gộp, không khuyến nghị vay vốn lưu động để bù lỗ vận hành.
- **Đề xuất tạm thời:** khi RM chưa duyệt, mọi lời diễn giải gửi doanh nghiệp phải nói rõ đây là đề xuất tạm thời, có thể thay đổi sau khi RM xem xét.
- **Chỉ RM mới quyết định duyệt:** AI và chatbot không tự duyệt, từ chối hay cam kết thay RM. Không sửa dữ liệu hồ sơ, không đổi thứ hạng do hệ thống tính.
- **Không che giấu rủi ro Stress Test:** Khi `stress_risk = 1`, bắt buộc cảnh báo khả năng thiếu hụt dòng tiền nếu thu giảm 5% / chi tăng 5% hoặc khoản thu định danh bị trễ 14 ngày.
