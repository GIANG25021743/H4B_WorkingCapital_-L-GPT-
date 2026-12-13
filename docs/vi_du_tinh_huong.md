# Ví dụ có lời giải — Chủ đề 1

Sáu hồ sơ dưới đây lấy từ tập luyện tập (practice set), không thuộc các hồ sơ bắt buộc trình diễn. Số liệu tính theo luật tham chiếu trong `docs/recommendation-logic.md` và điều kiện sản phẩm ở Phụ lục A của đề bài Chủ đề 1. Phần "Loại" theo luật tham chiếu, nên có thể loại thêm sản phẩm vì số tiền dưới 50 triệu, kỳ hạn hoặc vì không có thiếu hụt; tập luyện tập chỉ dùng mười điều kiện của Phụ lục A. Đơn vị VND.

Mỗi ví dụ gồm ba bước: số liệu đầu vào, mức an toàn và nhu cầu vốn, sàng lọc sản phẩm. Ví dụ không xếp hạng sản phẩm và không đưa ra phương án đề xuất: đội thi tự xây dựng và giải thích cách so sánh, xếp hạng và khuyến nghị của mình.

## SME0136 — TNHH MTV, Xây dựng và MEP, phạm vi tư vấn toàn thị trường

**1. Đầu vào**

- Hoạt động 4 năm; doanh thu 12 tháng 90.481.361.000; nhóm nợ CIC 2; nợ quá hạn: không.
- Biên lợi nhuận gộp 12,7%; chi phí vận hành 8,5% doanh thu, tức 636.930.000 mỗi tháng.
- Tiền khả dụng 583.852.000; hạn mức chưa dùng 106.622.000; công nợ đã xác nhận 5.414.675.000; tài sản bảo đảm: không.

**2. Mức an toàn và nhu cầu vốn**

- Mức an toàn = max(14/30 × 636.930.000; 30.000.000), làm tròn hàng nghìn = **297.234.000**.
- Số dư cuối tuần thấp nhất trong 26 tuần: -3.726.897.000 ở tuần 4; trong 13 tuần: -3.726.897.000 ở tuần 4.
- Nhu cầu 26 tuần = làm tròn lên hàng triệu của max(0; mức an toàn − số dư thấp nhất) = **4.025.000.000**; nhu cầu 13 tuần = **4.025.000.000**.
- Tuần thiếu hụt đầu tiên: **3**.

**3. Sàng lọc sản phẩm trong phạm vi**

- 14 sản phẩm trong phạm vi; 5 đạt điều kiện, 9 bị loại.
- Đạt (5): P-ACB-INV, P-BIDV-FACT, P-EXIST, P-NV-FAST, P-VLH-INV.
- Loại (2): Sản phẩm không áp dụng cho ngành này — P-AGR-SEA, P-TPB-ECOM.
- Loại (1): Thiếu tài sản bảo đảm cứng — P-VCB-OD.
- Loại (1): Nhóm nợ CIC 2 vượt trần 1 của sản phẩm — P-TCB-OD.
- Loại (1): Không có hàng tồn hoặc tài sản mà sản phẩm nhận — P-MB-WC.
- Loại (1): Chưa đủ điều kiện tín chấp hoặc chưa có tài sản cho vay tuần hoàn — P-VPB-REV.
- Loại (1): Không có tài sản hoặc hạn mức phù hợp với sản phẩm — P-BIDV-PO.
- Loại (1): Chưa tham gia chương trình tài trợ chuỗi — P-CTG-SCF.
- Loại (1): Chưa có bộ chứng từ xuất khẩu — P-STB-EXP.

## SME1022 — TNHH, Bao bì và nhựa, phạm vi tư vấn chỉ sản phẩm VPBank

**1. Đầu vào**

- Hoạt động 14 năm; doanh thu 12 tháng 21.441.858.000; nhóm nợ CIC 1; nợ quá hạn: không.
- Biên lợi nhuận gộp 21,9%; chi phí vận hành 17,9% doanh thu, tức 320.728.000 mỗi tháng.
- Tiền khả dụng 294.001.000; hạn mức chưa dùng 1.455.000.000; công nợ đã xác nhận 0; tài sản bảo đảm: không.

**2. Mức an toàn và nhu cầu vốn**

- Mức an toàn = max(14/30 × 320.728.000; 30.000.000), làm tròn hàng nghìn = **149.673.000**.
- Số dư cuối tuần thấp nhất trong 26 tuần: -1.305.008.000 ở tuần 4; trong 13 tuần: -1.305.008.000 ở tuần 4.
- Nhu cầu 26 tuần = làm tròn lên hàng triệu của max(0; mức an toàn − số dư thấp nhất) = **1.455.000.000**; nhu cầu 13 tuần = **1.455.000.000**.
- Tuần thiếu hụt đầu tiên: **3**.

**3. Sàng lọc sản phẩm trong phạm vi**

- 12 sản phẩm trong phạm vi; 4 đạt điều kiện, 8 bị loại.
- Đạt (4): P-VPB-GROW, P-VPB-LIMIT, P-VPB-OD-HDDT, P-VPB-REV.
- Loại (2): Không có tài sản hoặc hạn mức phù hợp với sản phẩm — P-VPB-FACT, P-VPB-PO.
- Loại (2): Sản phẩm không áp dụng cho ngành này — P-VPB-AGR, P-VPB-ECOM.
- Loại (1): Thiếu tài sản bảo đảm cứng — P-VPB-OD-TSBD.
- Loại (1): Chưa tham gia chương trình tài trợ chuỗi — P-VPB-SCF.
- Loại (1): Chưa có bộ chứng từ xuất khẩu — P-VPB-EXP.
- Loại (1): Sản phẩm chỉ dành cho hộ kinh doanh — P-VPB-HKD.

## SME0131 — CP, Chế biến thực phẩm, phạm vi tư vấn toàn thị trường

**1. Đầu vào**

- Hoạt động 14 năm; doanh thu 12 tháng 74.282.545.000; nhóm nợ CIC 1; nợ quá hạn: không.
- Biên lợi nhuận gộp 26,3%; chi phí vận hành 20,4% doanh thu, tức 1.264.929.000 mỗi tháng.
- Tiền khả dụng 5.903.002.000; hạn mức chưa dùng 2.476.085.000; công nợ đã xác nhận 0; tài sản bảo đảm: không.

**2. Mức an toàn và nhu cầu vốn**

- Mức an toàn = max(14/30 × 1.264.929.000; 30.000.000), làm tròn hàng nghìn = **590.300.000**.
- Số dư cuối tuần thấp nhất trong 26 tuần: 5.952.691.000 ở tuần 4; trong 13 tuần: 5.952.691.000 ở tuần 4.
- Nhu cầu 26 tuần = làm tròn lên hàng triệu của max(0; mức an toàn − số dư thấp nhất) = **0**; nhu cầu 13 tuần = **0**.
- Tuần thiếu hụt đầu tiên: **không có**.

**3. Sàng lọc sản phẩm trong phạm vi**

- 14 sản phẩm trong phạm vi; 0 đạt điều kiện, 14 bị loại.
- Loại (14): Không phát sinh thiếu hụt trong cửa sổ dự báo — P-EXIST, P-VCB-OD, P-TCB-OD, P-MB-WC, P-VPB-REV, P-BIDV-FACT, P-ACB-INV, P-BIDV-PO, P-CTG-SCF, P-STB-EXP, P-AGR-SEA, P-TPB-ECOM, P-NV-FAST, P-VLH-INV.

## SME0403 — TNHH, Phân phối hàng tiêu dùng, phạm vi tư vấn toàn thị trường

**1. Đầu vào**

- Hoạt động 13 năm; doanh thu 12 tháng 24.148.781.000; nhóm nợ CIC 1; nợ quá hạn: không.
- Biên lợi nhuận gộp 17,5%; chi phí vận hành 26,1% doanh thu, tức 525.022.000 mỗi tháng.
- Tiền khả dụng 208.258.000; hạn mức chưa dùng 117.043.000; công nợ đã xác nhận 0; tài sản bảo đảm: bat_dong_san.

**2. Mức an toàn và nhu cầu vốn**

- Mức an toàn = max(14/30 × 525.022.000; 30.000.000), làm tròn hàng nghìn = **245.010.000**.
- Số dư cuối tuần thấp nhất trong 26 tuần: -2.917.067.000 ở tuần 26; trong 13 tuần: -2.013.102.000 ở tuần 13.
- Nhu cầu 26 tuần = làm tròn lên hàng triệu của max(0; mức an toàn − số dư thấp nhất) = **3.163.000.000**; nhu cầu 13 tuần = **2.259.000.000**.
- Tuần thiếu hụt đầu tiên: **2**.

**3. Sàng lọc sản phẩm trong phạm vi**

- 14 sản phẩm trong phạm vi; 6 đạt điều kiện, 8 bị loại.
- Đạt (6): P-EXIST, P-MB-WC, P-NV-FAST, P-TCB-OD, P-VCB-OD, P-VPB-REV.
- Loại (4): Không có tài sản hoặc hạn mức phù hợp với sản phẩm — P-BIDV-FACT, P-ACB-INV, P-BIDV-PO, P-VLH-INV.
- Loại (2): Sản phẩm không áp dụng cho ngành này — P-AGR-SEA, P-TPB-ECOM.
- Loại (1): Chưa tham gia chương trình tài trợ chuỗi — P-CTG-SCF.
- Loại (1): Chưa có bộ chứng từ xuất khẩu — P-STB-EXP.

## SME0193 — CP, Dệt may gia công, phạm vi tư vấn toàn thị trường

**1. Đầu vào**

- Hoạt động 9 năm; doanh thu 12 tháng 17.982.851.000; nhóm nợ CIC 4; nợ quá hạn: có.
- Biên lợi nhuận gộp 19,3%; chi phí vận hành 11,3% doanh thu, tức 169.489.000 mỗi tháng.
- Tiền khả dụng 155.365.000; hạn mức chưa dùng 0; công nợ đã xác nhận 0; tài sản bảo đảm: không.

**2. Mức an toàn và nhu cầu vốn**

- Mức an toàn = max(14/30 × 169.489.000; 30.000.000), làm tròn hàng nghìn = **79.095.000**.
- Số dư cuối tuần thấp nhất trong 26 tuần: -642.019.000 ở tuần 4; trong 13 tuần: -642.019.000 ở tuần 4.
- Nhu cầu 26 tuần = làm tròn lên hàng triệu của max(0; mức an toàn − số dư thấp nhất) = **722.000.000**; nhu cầu 13 tuần = **722.000.000**.
- Tuần thiếu hụt đầu tiên: **2**.

**3. Sàng lọc sản phẩm trong phạm vi**

- 14 sản phẩm trong phạm vi; 0 đạt điều kiện, 14 bị loại.
- Loại (14): Đang có nợ quá hạn, kênh này không nhận hồ sơ mới — P-EXIST, P-VCB-OD, P-TCB-OD, P-MB-WC, P-VPB-REV, P-BIDV-FACT, P-ACB-INV, P-BIDV-PO, P-CTG-SCF, P-STB-EXP, P-AGR-SEA, P-TPB-ECOM, P-NV-FAST, P-VLH-INV.

## SME1245 — TNHH MTV, Ẩm thực và đồ uống, phạm vi tư vấn chỉ sản phẩm VPBank

**1. Đầu vào**

- Hoạt động 2 năm; doanh thu 12 tháng 4.321.151.000; nhóm nợ CIC 2; nợ quá hạn: không.
- Biên lợi nhuận gộp 60,6%; chi phí vận hành 38,3% doanh thu, tức 137.885.000 mỗi tháng.
- Tiền khả dụng 126.394.000; hạn mức chưa dùng 4.178.000; công nợ đã xác nhận 0; tài sản bảo đảm: không.

**2. Mức an toàn và nhu cầu vốn**

- Mức an toàn = max(14/30 × 137.885.000; 30.000.000), làm tròn hàng nghìn = **64.346.000**.
- Số dư cuối tuần thấp nhất trong 26 tuần: -370.562.000 ở tuần 2; trong 13 tuần: -370.562.000 ở tuần 2.
- Nhu cầu 26 tuần = làm tròn lên hàng triệu của max(0; mức an toàn − số dư thấp nhất) = **435.000.000**; nhu cầu 13 tuần = **435.000.000**.
- Tuần thiếu hụt đầu tiên: **1**.

**3. Sàng lọc sản phẩm trong phạm vi**

- 12 sản phẩm trong phạm vi; 2 đạt điều kiện, 10 bị loại.
- Đạt (2): P-VPB-GROW, P-VPB-OD-HDDT.
- Loại (6): Doanh thu dưới mức tối thiểu của sản phẩm — P-VPB-REV, P-VPB-OD-TSBD, P-VPB-FACT, P-VPB-PO, P-VPB-SCF, P-VPB-EXP.
- Loại (2): Sản phẩm không áp dụng cho ngành này — P-VPB-AGR, P-VPB-ECOM.
- Loại (1): Số tiền có thể tài trợ dưới 50 triệu — P-VPB-LIMIT.
- Loại (1): Sản phẩm chỉ dành cho hộ kinh doanh — P-VPB-HKD.
