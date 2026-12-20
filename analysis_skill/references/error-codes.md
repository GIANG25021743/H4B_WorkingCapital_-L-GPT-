# Từ điển Mã quy tắc, Cờ chặn An toàn & Quyết định Sơ bộ

Tài liệu tham chiếu nhanh cho AI Agent khi giải thích kết quả JSON từ `analyze_case.py`.

## 1. Mười nhóm quy tắc điều kiện sản phẩm bắt buộc (Phụ lục A: `R01–R10`)

| Mã | Nhóm kiểm tra | Ý nghĩa khi vi phạm |
|---|---|---|
| `R01` | Phạm vi & Phân khúc | Sản phẩm nằm ngoài `pham_vi_tu_van` (`thi_truong` vs `chi_vpbank`), hoặc lệch đối tượng (`doanh_nghiep` vs `Hộ kinh doanh`). |
| `R02` | Lịch sử tín dụng CIC | Doanh nghiệp đang có nợ quá hạn (`no_qua_han = 1`) hoặc `nhom_no_cic` vượt trần cho phép của sản phẩm. |
| `R03` | Thâm niên hoạt động | Chưa đủ số tháng (`so_thang_hoat_dong`) hoặc số năm hoạt động tối thiểu của sản phẩm. |
| `R04` | Quy mô doanh thu | `doanh_thu_12_thang_vnd` thấp hơn mức doanh thu tối thiểu sản phẩm yêu cầu. |
| `R05` | Ngành nghề áp dụng | `ma_nganh` của doanh nghiệp không nằm trong danh sách ngành sản phẩm tài trợ (ví dụ vay nông nghiệp, sàn TMĐT). |
| `R06` | Điều kiện vận hành riêng | Thấu chi hóa đơn điện tử yêu cầu `co_hoa_don_dien_tu = 1`; hạn mức hiện hữu VPBank yêu cầu `ngan_hang_chinh = VPBank`. |
| `R07` | Chương trình chuỗi (SCF) | Sản phẩm tài trợ chuỗi yêu cầu người mua lớn đã mở chương trình SCF (`co_chuong_trinh_chuoi = 1`). |
| `R08` | Tài sản bảo đảm (TSBĐ) | Thiếu TSBĐ cứng (`bat_dong_san`, `may_moc`, `so_tiet_kiem`), hàng tồn kho (`hang_ton`), hoặc tài sản nông nghiệp (`dat_nong_nghiep`, `kho_nong_san`) theo yêu cầu sản phẩm. |
| `R09` | Nguồn tài trợ đối ứng | Giá trị nguồn đối ứng bằng 0; hoặc doanh nghiệp có doanh thu sàn TMĐT đang chờ về nên ưu tiên kênh ứng vốn sàn thay vì tín chấp chung. |
| `R10` | Điều kiện riêng `P-VPB-REV` | Vay tuần hoàn VPBank yêu cầu có TSBĐ cứng/hàng tồn kho, hoặc nếu tín chấp thì phải đạt `CIC nhóm 1` và doanh thu 12 tháng `>= 20 tỷ VND` (trần tín chấp 2 tỷ VND). |

---

## 2. Các cờ chặn cổng an toàn sau vay (`safety_blockers`)

Một sản phẩm dù đạt `R01–R10` vẫn sẽ bị chặn (`dat_danh_gia_so_bo = 0`, `safety_status = BLOCKED_OR_UNVERIFIED`) nếu dính bất kỳ cờ nào sau đây:

- `BASELINE_REJECTED`: Không đạt ngưỡng cơ sở (nhu cầu vốn = 0, số tiền tài trợ `< 50 triệu VND`, thời gian dùng vốn `> 1.5 × kỳ hạn tối đa`, hoặc không xác định được ngày trả nợ).
- `LATE_DISBURSEMENT_OR_BRIDGE_UNVERIFIED`: Ngày giải ngân dự kiến trễ hơn ngày khoản chi trọng yếu và vượt quá số ngày doanh nghiệp tự xoay được.
- `TENOR_EXCEEDED`: Số ngày sử dụng vốn thực tế vượt quá `1.5 × kỳ hạn tối đa` (`ky_han_toi_da_ngay`) của sản phẩm. *(Nếu nằm trong khoảng `1.0×` đến `1.5×`, hệ thống không chặn cứng nhưng ghi chú RM cần xác minh khả năng gia hạn/quay vòng và trừ `25` điểm khi vượt `1.25×`.)*
- `FUNDING_GAP_UNVERIFIED`: Số tiền sản phẩm tài trợ được nhỏ hơn tổng nhu cầu vốn BTC (`so_tien_tai_tro_vnd < nhu_cau_von_btc_vnd`), chưa có nguồn bù đắp phần thiếu hụt.
- `STRUCTURAL_DEFICIT`: Doanh nghiệp bị thiếu hụt cơ cấu (`thieu_hut_co_cau = 1` — lỗ vận hành kéo dài), không dùng vay ngắn hạn để bù lỗ.
- `NAMED_SOURCE_MISSING` / `NAMED_SOURCE_INSUFFICIENT`: Không có hoặc tổng giá trị các khoản thu định danh hợp lệ (hóa đơn phải thu, đơn hàng chưa giao, hoặc dòng tiền thu hoạch vụ mùa `NV62`) trong kỳ vay không đủ trả gốc + lãi + phí (`repayment_source_total_vnd < repayment_total_vnd`).
- `POST_FINANCING_NEGATIVE`: Sau khi mô phỏng giải ngân và trả nợ gốc + lãi cuối kỳ, vẫn xuất hiện tuần có số dư dòng tiền âm (`< 0`).
- `POST_FINANCING_BELOW_BUFFER`: Số dư sau vay không âm nhưng có tuần tụt xuống dưới mức đệm an toàn BTC (`< muc_an_toan_btc_vnd`).
- `SCHEDULE_OUTSIDE_HORIZON` / `REPAYMENT_DATE_MISSING`: Ngày trả nợ rơi ra ngoài cửa sổ dự báo 26 tuần hoặc thiếu ngày trả nợ tham chiếu.

---

## 3. Mã quyết định sơ bộ (`quyet_dinh_so_bo`)

- `chua_du_thong_tin_ho_so_can_cap_nhat`: Tài khoản mới hoặc chưa điền đủ hồ sơ pháp lý / tài chính / tín dụng cơ bản.
- `ho_so_thieu_du_bao_dong_tien_26_tuan`: Đã lọc được `R01–R10` nhưng chưa có bảng dự báo dòng tiền 26 tuần.
- `khong_can_von`: Dòng tiền 26 tuần luôn cao hơn mức đệm an toàn BTC (`nhu_cau_von_btc_vnd = 0`).
- `khong_nen_vay_thieu_hut_co_cau`: Doanh nghiệp lỗ vận hành cơ cấu; cần cải thiện biên lợi nhuận gộp và cắt giảm chi phí.
- `phuong_an_co_dieu_kien_rm_xac_minh`: Có ứng viên vượt qua toàn bộ cổng cơ sở, chuyển RM xác minh chứng từ thực tế (lưu ý kiểm tra thêm `stress_risk`).
- `chua_co_phuong_an_an_toan_du_bang_chung`: Có nhu cầu vốn nhưng tất cả sản phẩm đủ điều kiện đều bị chặn bởi ít nhất một `safety_blockers` (thường gặp nhất là thiếu nguồn thu định danh hoặc hạn mức không đủ bù nhu cầu).
