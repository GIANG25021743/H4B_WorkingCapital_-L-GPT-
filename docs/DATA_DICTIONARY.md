# Từ điển dữ liệu

Ngày chốt: 2026-12-03. Tiền tệ mặc định: VND, số nguyên. Tỷ lệ ghi dạng số thập phân (`0.12` = 12%). Khóa nối chính là `sme_id`.

Mọi mã số thuế có tiền tố `SYN`. Mọi số tài khoản bắt đầu bằng `880`. Đừng đối soát với đăng ký kinh doanh hay ngân hàng thật.

## Quan hệ

- `working_capital_cases` là bảng quyết định, một dòng một SME.
- `sme_profiles` là phần nhận diện rút ra từ bảng đó.
- `customers`, `suppliers`, `bank_accounts`, `recurring_expenses` nối bằng `sme_id`.
- `accounts_receivable.customer_id` trỏ tới `customers`. `accounts_payable.supplier_id` trỏ tới `suppliers`.
- `bank_transactions.account_id` trỏ tới `bank_accounts`.
- `weekly_cashflow_forecast` có 26 dòng mỗi SME, `tuan` từ 1 đến 26.
- `sales_orders` chỉ có ở các SME tình huống hợp đồng mới (110 đơn).
- `credit_file_items` là giấy tờ của phương án đang được xét.

## working_capital_cases

Một dòng một hồ sơ, là đầu vào của agent. Mức an toàn, nhu cầu vốn và phương án không có sẵn: đội tự tính theo đề bài.

| Cột | Ý nghĩa |
| --- | --- |
| `case_id`, `sme_id` | Mã hồ sơ, dạng `SME0001` |
| `ngay_danh_gia` | 2026-12-03 |
| `ten_doanh_nghiep`, `loai_hinh` | Tên và loại hình giả lập |
| `ma_so_thue_gia_lap` | Mã số thuế giả, tiền tố `SYN` |
| `ma_nganh`, `nganh` | Ngành |
| `tinh_thanh`, `nam_thanh_lap`, `so_nam_hoat_dong`, `so_thang_hoat_dong`, `so_nhan_su` | Nhân khẩu học. Hộ kinh doanh dùng số tháng vì có hộ chưa đủ một năm |
| `pham_vi_tu_van` | `thi_truong` hoặc `chi_vpbank` |
| `co_hoa_don_dien_tu` | 1 nếu được xét thấu chi hóa đơn công khai |
| `doanh_thu_12_thang_vnd` | Doanh thu chạy đều 12 tháng, chưa cộng khoản đột biến tháng 11 |
| `loi_nhuan_gop_pct` | Biên lợi nhuận gộp |
| `chi_phi_van_hanh_tren_doanh_thu` | Chi phí vận hành / doanh thu |
| `chi_phi_van_hanh_thang_vnd`, `ngan_sach_doanh_thu_thang_vnd` | Mức tháng dùng cho định kỳ và ngân sách |
| `tien_kha_dung_vnd`, `so_du_so_sach_vnd` | Tại ngày chốt hai số này bằng nhau |
| `nhom_no_cic` | 1 đến 5, 1 là tốt nhất |
| `no_qua_han` | 1 nếu đang quá hạn |
| `ngan_hang_chinh` | Ngân hàng giao dịch chính, giả lập |
| `du_no_hien_huu_vnd`, `han_muc_tong_vnd`, `han_muc_chua_dung_vnd` | Dư nợ và hạn mức |
| `lai_suat_han_muc_hien_huu` | Lãi suất hạn mức đã có |
| `loai_tsbd`, `gia_tri_tsbd_vnd` | Loại và giá trị tài sản bảo đảm. Giá trị theo đúng loại đã ghi và bằng 0 nếu loại là `khong`. |
| `ngay_thu_vu_du_kien` | Ngày dự kiến thu tiền vụ mùa để tính thời gian dùng vốn nông nghiệp. Để trống nếu không áp dụng. |
| `cong_no_xac_nhan_vnd` | Phải thu đã xác nhận, dùng cho bao thanh toán |
| `doanh_thu_san_cho_ve_vnd` | Tiền sàn chưa về |
| `chi_phi_don_hang_vnd` | Chi phí thực hiện hợp đồng đã ký |
| `chung_tu_xuat_vnd` | Giá trị bộ chứng từ xuất đã quy đổi |
| `co_chuong_trinh_chuoi`, `co_bo_chung_tu_xuat` | 0/1 |
| `so_ngay_co_the_tu_xoay` | 0 hoặc 7 |
| `ngay_chi_trong_yeu` | Ngày khoản chi bắt buộc |

Mã quyết định dùng trong luật tham chiếu (`docs/recommendation-logic.md`), không phải một cột trong `data/`. Đội thi có thể dùng bộ mã riêng: `khong_can_von`, `su_dung_han_muc_san_co`, `thau_chi`, `vay_von_luu_dong`, `bao_thanh_toan`, `tai_tro_don_hang`, `tai_tro_chuoi_cung_ung`, `chiet_khau_chung_tu_xuat_khau`, `ung_von_san_tmdt`, `vay_nong_fintech`, `vay_thoi_vu_nong_nghiep`, `tai_tro_mot_phan_va_von_chu`, `khong_nen_vay_thieu_hut_co_cau`, `khong_du_dieu_kien_tin_dung`.

## Sao kê và số dư

`bank_accounts`

- `so_du_dau_ky_vnd` là số dư đầu ngày 01/12/2025.
- `so_du_so_sach_vnd` là số dư đầu ngày 03/12/2026.
- Với tài khoản VND: số dư đầu kỳ + ghi có thành công trước 03/12/2026 − ghi nợ thành công trước ngày đó = số dư sổ sách.
- Tài khoản USD ghi số dư bằng USD ở `so_du_so_sach_vnd` (tên cột giữ nguyên vì cùng khuôn). Không cộng vào dự báo. `ty_gia_quy_doi_minh_hoa` = 25400.

`bank_transactions`

- `huong`: `ghi_co` hoặc `ghi_no`.
- `trang_thai`: `thanh_cong`.
- `loai`: `thu_khach_hang`, `chi_nha_cung_cap`, `chi_luong`, `chi_mat_bang`, `chi_dien_nuoc`, `chi_van_hanh_khac`, `chi_lai_vay`, `phi_ngan_hang`, `rut_von_chu`.
- `rut_von_chu` là bút toán để số dư cuối khớp thiết kế khi lịch sử thu chi dương quá nhiều. Không phải giao dịch kinh doanh.

## Công nợ, đơn hàng, lãi lỗ

`accounts_receivable`: `da_thu`, `con_lai`, `trang_thai` (`da_thu`, `qua_han`, `chua_den_han`), `xac_nhan_cong_no`, `bo_chung_tu_xuat`, `ngoai_te`. Hóa đơn USD có `gia_tri_ngoai_te` và `ty_gia_quy_doi`.

`accounts_payable`: cùng kiểu, với `da_tra` / `con_lai`; hạn thanh toán nằm ở `han_thanh_toan`.

`monthly_financials`: doanh thu, giá vốn, chi phí vận hành và EBITDA từng tháng từ 2025-12 đến 2026-11. Đây là hoạt động chạy đều. Khoản đột biến nằm ở hóa đơn, không cộng vào doanh thu tháng, để không làm phình dự báo các tháng sau.

`recurring_expenses`: lương, mặt bằng, điện nước, vận hành, và lãi vay nếu còn dư nợ. Ngày lương là 28, riêng nhóm cần tiền gấp là ngày 5.

`sales_orders`: hợp đồng đã ký, chưa giao. `chi_phi_thuc_hien_vnd` là cơ sở tài trợ trước giao hàng.

`weekly_cashflow_forecast` trong `data/`: `thu_ky_vong_vnd` và `chi_ky_vong_vnd` đã gồm vòng thu-chi chạy đều, chi phí định kỳ, lãi vay và khoản đột biến. `cua_so` = `13_tuan_dau` hoặc `tuan_14_den_26`. Mức an toàn và số thiếu từng tuần không có sẵn: đội tự tính.

## Sản phẩm và hồ sơ vay

`financing_products`: một dòng một sản phẩm. Các cột trần, tỷ lệ ứng, CIC, năm, tháng, doanh thu, tài sản, ngành và cờ chuỗi là điều kiện sản phẩm ràng buộc (Phụ lục A của đề bài). `co_so_lai_suat` nhận `cong_khai`, `mot_phan_cong_khai`, `theo_han_muc_da_cap` hoặc `minh_hoa`. `url_tham_chieu` và `ghi_chu_nguon` giải thích số đó lấy từ đâu. `pham_vi = tu_van_vpbank` không tham gia 1.000 hồ sơ thị trường. `doi_tuong` là `doanh_nghiep`, `ho_kinh_doanh` hoặc `all`.

`credit_file_items` trong `data/` chỉ còn giấy tờ chung (đăng ký, CIC, thuế, sao kê, báo cáo tài chính). Giấy tờ riêng của từng nhóm sản phẩm không được cung cấp, vì chúng gợi ý nhóm sản phẩm đã chọn.

`pain_points`: chỉ gồm danh mục khó khăn dùng chung (`la_danh_muc = 1`, `sme_id` trống). Khó khăn của từng SME không được cung cấp; agent tự nhận diện.

`customers.la_anchor = 1` là khách tổ chức lớn. `dieu_khoan_ngay` là số ngày được nợ.
