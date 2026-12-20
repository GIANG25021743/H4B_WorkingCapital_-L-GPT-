# ĐẶC TẢ 62 NGHIỆP VỤ

HACK4BIZ • ROUND 2 • TOPIC 1  
AI Working Capital Financing Agent – phiên bản V3

Tài liệu tái lập danh mục nghiệp vụ từ mã nguồn V3 và đề thi chính thức. Số thứ tự NV là cách phân nhóm mới, không phải số dòng code hoặc danh sách gốc của ban tổ chức. Các ngưỡng ngoài Appendix A là giả định của engine.

## I. Kiểm tra dữ liệu đầu vào

*Tham chiếu: engine.py – validate_case, validate_product, main*

### NV01. Định danh hồ sơ

- **Đầu vào:** case_id, sme_id
- **Xử lý / đầu ra:** Hai mã phải trùng và không rỗng; sai thì báo lỗi.

### NV02. Chống trùng hồ sơ

- **Đầu vào:** case_id, ma_san_pham
- **Xử lý / đầu ra:** Không chấp nhận mã hồ sơ hoặc sản phẩm trùng.

### NV03. Loại hình doanh nghiệp

- **Đầu vào:** loai_hinh
- **Xử lý / đầu ra:** Chỉ nhận TNHH MTV, TNHH, DNTN, CP, Hộ kinh doanh.

### NV04. Phạm vi tư vấn hợp lệ

- **Đầu vào:** pham_vi_tu_van
- **Xử lý / đầu ra:** Chỉ nhận thi_truong hoặc chi_vpbank.

### NV05. Kiểm tra CIC

- **Đầu vào:** nhom_no_cic
- **Xử lý / đầu ra:** Chỉ nhận số nguyên từ 1 đến 5.

### NV06. Kiểm tra cờ nghiệp vụ

- **Đầu vào:** no_qua_han, co_hoa_don_dien_tu, co_chuong_trinh_chuoi, co_bo_chung_tu_xuat
- **Xử lý / đầu ra:** Chỉ nhận 0 hoặc 1.

### NV07. Kiểm tra số liệu không âm

- **Đầu vào:** Doanh thu, chi phí, tài sản, hạn mức, công nợ, thời gian hoạt động
- **Xử lý / đầu ra:** Giá trị âm bị từ chối.

### NV08. Nhất quán tài sản bảo đảm

- **Đầu vào:** loai_tsbd, gia_tri_tsbd_vnd
- **Xử lý / đầu ra:** Loại khong phải tương ứng giá trị 0; loại tài sản phải hợp lệ.

### NV09. Kiểm tra tỷ lệ và ngày

- **Đầu vào:** Biên gộp, tỷ lệ chi phí, lãi suất, ngày đánh giá
- **Xử lý / đầu ra:** Tỷ lệ hữu hạn; chi phí và lãi suất không âm; ngày đúng ISO.

### NV10. Kiểm tra danh mục sản phẩm

- **Đầu vào:** Lãi suất, phí, tỷ lệ ứng trước, kỳ hạn, phân khúc
- **Xử lý / đầu ra:** Tỷ lệ trong [0,1], lãi tối thiểu không vượt tối đa, kỳ hạn dương.

## II. Dự báo dòng tiền

*Tham chiếu: engine.py – forecast*

### NV11. Đối chiếu khách hàng

- **Đầu vào:** sme_id của hồ sơ và dòng tiền
- **Xử lý / đầu ra:** Không dùng dòng tiền của khách hàng khác.

### NV12. Kiểm tra đủ 26 tuần

- **Đầu vào:** tuan, ngay_bat_dau, ngay_ket_thuc
- **Xử lý / đầu ra:** Tuần 1–26 không trùng hoặc thiếu; ngày theo chu kỳ 7 ngày từ ngày đánh giá.

### NV13. Kiểm tra dòng tiền

- **Đầu vào:** thu_ky_vong_vnd, chi_ky_vong_vnd
- **Xử lý / đầu ra:** Thu và chi không âm.

### NV14. Số dư đầu kỳ

- **Đầu vào:** tien_kha_dung_vnd
- **Xử lý / đầu ra:** B(0) bằng tiền khả dụng tại ngày đánh giá.

### NV15. Số dư cuối tuần

- **Đầu vào:** B(k−1), thu, chi
- **Xử lý / đầu ra:** B(k) = B(k−1) + thu(k) − chi(k); chuyển số dư sang tuần sau.

### NV16. Thiếu hụt thực tế

- **Đầu vào:** B(k)
- **Xử lý / đầu ra:** Thiếu từng tuần = max(0, −B(k)); thiếu lớn nhất = max(0, −min B).

### NV17. Tuần thiếu tiền đầu tiên

- **Đầu vào:** B(k)
- **Xử lý / đầu ra:** Tuần đầu có B(k) âm; không có thì để trống.

### NV18. Đáy dòng tiền

- **Đầu vào:** B(1)…B(26)
- **Xử lý / đầu ra:** Lấy số dư nhỏ nhất và tuần đầu tiên đạt đáy.

### NV19. Thời gian thiếu hụt

- **Đầu vào:** Các tuần âm
- **Xử lý / đầu ra:** Đếm tuần âm, nhóm các đợt liên tiếp; số ngày quy đổi = số tuần × 7.

### NV20. Mức an toàn chính

- **Đầu vào:** chi_phi_van_hanh_thang_vnd
- **Xử lý / đầu ra:** max(chi phí tháng × 14/30, 30 triệu), làm tròn nghìn; giả định của engine.

### NV21. Nhu cầu vốn chính

- **Đầu vào:** Mức an toàn, đáy dòng tiền
- **Xử lý / đầu ra:** max(0, mức an toàn − đáy), làm tròn lên triệu đồng.

### NV22. Mức an toàn BRD25

- **Đầu vào:** Chi phí tháng
- **Xử lý / đầu ra:** Chi phí tháng/4, làm tròn nghìn; nhu cầu = max(0, mức này − đáy).

### NV23. Nhu cầu vay mới BRD25

- **Đầu vào:** Nhu cầu BRD25, hạn mức chưa dùng
- **Xử lý / đầu ra:** max(0, nhu cầu BRD25 − hạn mức chưa dùng).

### NV24. Dự báo 13 tuần

- **Đầu vào:** B(1)…B(13)
- **Xử lý / đầu ra:** Tính đáy và nhu cầu vốn chính trên 13 tuần đầu.

### NV25. Phục hồi thanh khoản

- **Đầu vào:** Đáy, mức an toàn
- **Xử lý / đầu ra:** Tìm tuần sau đáy có số dư đạt mức an toàn; ghi ngày cuối tuần.

### NV26. Thiếu hụt cơ cấu

- **Đầu vào:** Biên gộp, tỷ lệ chi phí, nhu cầu
- **Xử lý / đầu ra:** Cờ bật khi biên gộp < tỷ lệ chi phí − 0,005 và nhu cầu vượt chi phí tháng.

## III. Điều kiện sản phẩm bắt buộc

*Tham chiếu: engine.py – eligibility, source_value; Appendix A*

### NV27. Phạm vi thị trường (R01)

- **Đầu vào:** pham_vi_tu_van, pham_vi
- **Xử lý / đầu ra:** Case thi_truong chỉ nhận sản phẩm thi_truong.

### NV28. Phạm vi VPBank (R01)

- **Đầu vào:** nha_cung_cap
- **Xử lý / đầu ra:** Case chi_vpbank chỉ nhận nhà cung cấp VPBank.

### NV29. Phân khúc (R01)

- **Đầu vào:** loai_hinh, doi_tuong
- **Xử lý / đầu ra:** Loại sản phẩm dành riêng cho phân khúc khác.

### NV30. Nợ quá hạn (R02)

- **Đầu vào:** no_qua_han
- **Xử lý / đầu ra:** Giá trị 1 thì loại sản phẩm.

### NV31. Trần CIC (R02)

- **Đầu vào:** nhom_no_cic, cic_toi_da
- **Xử lý / đầu ra:** Loại nếu CIC vượt trần sản phẩm.

### NV32. Thời gian hoạt động (R03)

- **Đầu vào:** Số tháng, số năm hoạt động
- **Xử lý / đầu ra:** Phải đạt ngưỡng tối thiểu của sản phẩm.

### NV33. Doanh thu (R04)

- **Đầu vào:** doanh_thu_12_thang_vnd
- **Xử lý / đầu ra:** Phải đạt doanh_thu_toi_thieu_vnd.

### NV34. Ngành nghề (R05)

- **Đầu vào:** ma_nganh, nganh_ap_dung
- **Xử lý / đầu ra:** Chấp nhận all hoặc mã ngành nằm trong danh sách.

### NV35. Hóa đơn điện tử (R06)

- **Đầu vào:** co_hoa_don_dien_tu
- **Xử lý / đầu ra:** P-VPB-OD-HDDT yêu cầu cờ bằng 1.

### NV36. Ngân hàng chính (R06)

- **Đầu vào:** ngan_hang_chinh
- **Xử lý / đầu ra:** P-VPB-LIMIT yêu cầu VPBank.

### NV37. Chương trình chuỗi (R07)

- **Đầu vào:** yeu_cau_chuong_trinh_scf, co_chuong_trinh_chuoi
- **Xử lý / đầu ra:** Nếu sản phẩm yêu cầu thì doanh nghiệp phải tham gia.

### NV38. Tài sản bảo đảm (R08)

- **Đầu vào:** yeu_cau_tsbd, loai_tsbd
- **Xử lý / đầu ra:** Đối chiếu tài sản cứng, hàng tồn hoặc tài sản nông nghiệp theo sản phẩm.

### NV39. Nguồn tài trợ (R09)

- **Đầu vào:** nguon_tai_san, các giá trị nguồn
- **Xử lý / đầu ra:** Nguồn có giá trị xác định phải dương; chứng từ xuất khẩu cần cờ xác nhận.

### NV40. Doanh thu sàn (R09)

- **Đầu vào:** doanh_thu_san_cho_ve_vnd
- **Xử lý / đầu ra:** Có doanh thu sàn chờ về thì loại tín chấp chung; bao thanh toán dùng công nợ xác nhận, không dùng khoản thu sàn.

### NV41. Vay tuần hoàn (R10)

- **Đầu vào:** Tài sản, CIC, doanh thu
- **Xử lý / đầu ra:** P-VPB-REV cần tài sản cứng/hàng tồn hoặc CIC 1 và doanh thu từ 20 tỷ.

## IV. Đánh giá tài trợ

*Tham chiếu: baseline_evaluate.py – evaluate*

### NV42. Số tiền tài trợ

- **Đầu vào:** Nhu cầu, trần sản phẩm, giá trị nguồn, tỷ lệ ứng trước
- **Xử lý / đầu ra:** Lấy nhỏ nhất các giới hạn áp dụng; hạn mức sẵn có dùng trần hạn mức chưa sử dụng.

### NV43. Trần vay tuần hoàn

- **Đầu vào:** P-VPB-REV, loại tài sản
- **Xử lý / đầu ra:** Không có tài sản cứng/hàng tồn thì trần tối đa 2 tỷ theo giả định engine.

### NV44. Ngày giải ngân giả định

- **Đầu vào:** Ngày đánh giá, số ngày giải ngân
- **Xử lý / đầu ra:** Ngày đánh giá cộng thời gian xử lý sản phẩm.

### NV45. Ngày chi trọng yếu

- **Đầu vào:** ngay_chi_trong_yeu, tuần thủng mức an toàn
- **Xử lý / đầu ra:** Ưu tiên ngày chi có sẵn, nếu thiếu lấy đầu tuần thủng mức an toàn.

### NV46. Nguồn trả nợ hóa đơn

- **Đầu vào:** Công nợ, invoice_id, ngày thu
- **Xử lý / đầu ra:** Chọn hóa đơn khớp giá trị nguồn, còn dư, ngày thu không trước giải ngân; lọc theo loại nguồn.

### NV47. Nguồn trả nợ đơn hàng

- **Đầu vào:** order_id, chi phí thực hiện, ngày thu
- **Xử lý / đầu ra:** Chọn đơn hàng được đánh dấu nguồn tài trợ và khớp chi phí.

### NV48. Ngày trả nợ tham chiếu

- **Đầu vào:** Ngày thu hóa đơn/đơn hàng/vụ mùa hoặc phục hồi
- **Xử lý / đầu ra:** Dùng ngày tương ứng; thiếu ngày thì không đủ đánh giá sơ bộ.

### NV49. Kỳ hạn sử dụng vốn

- **Đầu vào:** Ngày giải ngân và trả nợ
- **Xử lý / đầu ra:** Tối thiểu 7 ngày; nếu chưa có ngày trả nợ dùng cuối kỳ để tính chi phí tham khảo.

### NV50. Lãi suất ước tính

- **Đầu vào:** CIC, tuổi doanh nghiệp, khoảng lãi
- **Xử lý / đầu ra:** Nội suy theo hệ số CIC 0,15/0,55/0,85 (nhóm khác 1), cộng 0,1 nếu dưới 3 năm, chặn ở 1; hạn mức cũ dùng lãi hiện hữu.

### NV51. Chi phí tài trợ

- **Đầu vào:** Số tiền A, lãi r, ngày d, phí f
- **Xử lý / đầu ra:** A × (r × d/365 + f), làm tròn đồng.

### NV52. Điểm và sàng lọc sơ bộ

- **Đầu vào:** Tỷ lệ đáp ứng, chi phí, tốc độ, kỳ hạn
- **Xử lý / đầu ra:** Trọng số thường 34/36/16/14%; khẩn 30/16/40/14%; loại nếu không cần vốn, dưới 50 triệu, vượt 1,5 kỳ hạn hoặc thiếu ngày trả nợ.

## V. An toàn, quyết định và bản sửa V3

*Tham chiếu: safety.py – evaluate_safe, simulate, source_pool; evaluate.py*

### NV53. Cổng an toàn khoản vay

- **Đầu vào:** Kết quả sơ bộ, kỳ hạn, tiến độ, nhu cầu, thiếu hụt cơ cấu
- **Xử lý / đầu ra:** Chặn nếu sơ bộ không đạt, giải ngân trễ, kỳ hạn vượt 1,5 lần trần catalog, tài trợ thiếu hoặc thiếu hụt cơ cấu; nếu nằm trong (1,0×, 1,5×] kỳ hạn catalog thì ghi chú RM xác minh khả năng gia hạn/quay vòng.

### NV54. Đối soát nguồn trả nợ

- **Đầu vào:** Hóa đơn, đơn hàng, mã khách hàng, ngày và giá trị
- **Xử lý / đầu ra:** Chỉ chọn nguồn trong thời gian vay, không trùng mã, tổng nguồn từng tuần không vượt thu dự báo; tổng nguồn phải đủ gốc và chi phí.

### NV55. Mô phỏng sau tài trợ

- **Đầu vào:** Dòng tiền gốc, ngày giải ngân, ngày trả, gốc và phí
- **Xử lý / đầu ra:** Cộng giải ngân, trừ gốc và phí tại tuần trả; chặn nếu số dư âm hoặc dưới mức an toàn.

### NV56. Kiểm tra sức chịu đựng

- **Đầu vào:** Dòng tiền, nguồn trả nợ
- **Xử lý / đầu ra:** Giảm thu 5%, tăng chi 5%; kịch bản khác dịch nguồn thu 14 ngày. Âm tiền thì gắn cờ rủi ro, không tự phê duyệt.

### NV57. Hồ sơ và kiểm duyệt

- **Đầu vào:** credit_file_items.csv, DOCS
- **Xử lý / đầu ra:** Liệt kê hồ sơ thiếu và hồ sơ cần xác minh; xuất bản nháp RM, loan_approved=0, customer_visible=0. Chưa có giao diện duyệt.

### NV58. Xếp hạng và quyết định

- **Đầu vào:** Điểm, chi phí, ngày giải ngân, cổng an toàn
- **Xử lý / đầu ra:** Sắp xếp điểm giảm, chi phí tăng, ngày giải ngân tăng, mã sản phẩm; chọn phương án đạt an toàn hoặc không vay/thiếu bằng chứng.

### NV59. Phương án VPBank và phi tín dụng

- **Đầu vào:** Danh sách hợp lệ, lý do loại, nhu cầu
- **Xử lý / đầu ra:** Xuất phương án VPBank đạt an toàn nếu có, phương án so sánh và lý do chặn; gợi ý giãn hạn, thu công nợ, vốn chủ hoặc giảm chi phí.

### NV60. Kiểm thử dòng tiền mẫu

- **Đầu vào:** practice_t1_cashflow.csv
- **Xử lý / đầu ra:** Đối chiếu đáy, tuần đáy và tuần âm đầu tiên; xuất kết quả pass/fail.

### NV61. Kiểm thử điều kiện sản phẩm

- **Đầu vào:** practice_t1_eligibility.csv
- **Xử lý / đầu ra:** Đối chiếu cờ phù hợp và lý do; tách kiểm tra phân loại khỏi khớp nguyên văn lý do.

### NV62. Nguồn trả nợ vụ mùa (bản sửa dòng 62)

- **Đầu vào:** ngay_thu_vu_du_kien, thu tuần thu hoạch và hai tuần liền kề, hóa đơn/đơn hàng
- **Xử lý / đầu ra:** Proxy = max(0, thu tuần vụ mùa − max(thu tuần trước, thu tuần sau) − khoản thu đã biết). Chỉ dùng nếu ngày thu nằm trong kỳ vay và có đủ hai tuần liền kề. Không cộng thêm vào dòng tiền gốc; RM xác minh đầu ra, số tiền, ngày thu.

## VI. Minh họa NV62 – SME0010

Theo docs/V3_HARVEST_FIX.md: tuần 19 thu 4.438.686.000 đồng, chi 306.292.000 đồng; nguồn vụ mùa ước tính 4.106.911.000 đồng. Nhu cầu 3.827.000.000 đồng, chi phí P-AGR-SEA 105.840.141 đồng, tổng trả 3.932.840.141 đồng. P-VPB-AGR ngoài phạm vi thị trường. Nếu thu chậm 14 ngày, số dư thấp nhất âm 3.634.053.141 đồng. Đây là phương án có điều kiện, không phải khoản vay được duyệt.

## VII. Phạm vi và nguồn đối chiếu

Nguồn: H4B_WorkingCapital_V3_Harvest_Fixed.zip (engine.py, baseline_evaluate.py, safety.py, evaluate.py, docs/V3_HARVEST_FIX.md); Official Round 2 Case Study, mục 5–7 và Appendix A. Theo báo cáo lưu trong ZIP: 50/50 kiểm thử dòng tiền, 684/684 phân loại sản phẩm, 47 unit test. Tài liệu này không chạy lại kiểm thử. Gói V3 là engine batch, chưa có UI, tích hợp CIC, ghi nhận đồng ý hoặc luồng duyệt RM hoàn chỉnh. Dữ liệu giả lập không đại diện chính sách tín dụng thực tế.
