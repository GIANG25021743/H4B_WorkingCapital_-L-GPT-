# Đặc tả các Bảng Hồ sơ Doanh nghiệp (Dùng khi hỗ trợ cập nhật qua `manage_profile.py`)

Khi doanh nghiệp đã đăng nhập (`python manage_profile.py whoami --sme-id <SME_ID>` trả về `is_logged_in: true`), dùng đúng `--section` và tên trường dưới đây để cập nhật:

## 1. `--section profile` (Bảng `sme_profiles`)
JSON object gồm các trường (chỉ cần truyền các trường muốn sửa, hệ thống tự giữ nguyên các trường cũ):
- `ten_doanh_nghiep` (chuỗi, bắt buộc)
- `ma_so_thue_gia_lap` (chuỗi, ví dụ `"SYN0001351"`)
- `loai_hinh` (bắt buộc một trong: `"TNHH MTV"`, `"TNHH"`, `"DNTN"`, `"CP"`, `"Hộ kinh doanh"`)
- `ma_nganh` (ví dụ: `"thuc_pham"`, `"duoc_phan_phoi"`, `"co_khi"`, `"nong_san"`, `"det_may"`, `"ban_le"`, `"tmdt"`, `"xay_dung"`, `"logistics"`, `"dich_vu"`)
- `tinh_thanh` (chuỗi)
- `nam_thanh_lap` (số nguyên)
- `so_nam_hoat_dong` (số nguyên `>= 0`, bắt buộc)
- `so_thang_hoat_dong` (số nguyên `>= 0`, bắt buộc)
- `so_nhan_su` (số nguyên `>= 0`)
- `co_hoa_don_dien_tu` (`0` hoặc `1`, bắt buộc)

## 2. `--section financial` (Bảng `sme_financial_assessments`)
JSON object:
- `ngay_danh_gia` (ngày ISO `"YYYY-MM-DD"`, ví dụ `"2026-12-03"`, bắt buộc)
- `pham_vi_tu_van` (`"thi_truong"` hoặc `"chi_vpbank"`, bắt buộc)
- `doanh_thu_12_thang_vnd` (số nguyên VND `>= 0`, bắt buộc)
- `loi_nhuan_gop_pct` (chuỗi thập phân, ví dụ `"0.2450"`, bắt buộc)
- `chi_phi_van_hanh_tren_doanh_thu` (chuỗi thập phân `>= 0`, ví dụ `"0.1800"`, bắt buộc)
- `chi_phi_van_hanh_thang_vnd` (số nguyên VND `>= 0`, bắt buộc)
- `ngan_sach_doanh_thu_thang_vnd` (số nguyên VND `>= 0`)
- `tien_kha_dung_vnd` (số nguyên VND, bắt buộc)
- `so_ngay_co_the_tu_xoay` (số nguyên `>= 0`, thường là `0` hoặc `7`, bắt buộc)
- `ngay_chi_trong_yeu` (ngày ISO `"YYYY-MM-DD"` hoặc `""`)
- `ngay_thu_vu_du_kien` (ngày ISO `"YYYY-MM-DD"` hoặc `""`, cần thiết cho ngành nông sản)

## 3. `--section credit` (Bảng `sme_credit_collateral`)
JSON object:
- **Không nhập** `nhom_no_cic` và `no_qua_han`. Hai trường này do ngân hàng tra cứu CIC sau khi doanh nghiệp đồng ý chia sẻ dữ liệu và ủy quyền tra cứu CIC (popup xác nhận khi bấm Phân tích trên Web App). Không hỏi doanh nghiệp và không tự điền hai giá trị này.
- `ngan_hang_chinh` (chuỗi, ví dụ `"VPBank"`, `"Vietcombank"`, bắt buộc)
- `du_no_hien_huu_vnd`, `han_muc_tong_vnd` (số nguyên VND `>= 0`)
- `han_muc_chua_dung_vnd` (số nguyên VND `>= 0`, bắt buộc)
- `lai_suat_han_muc_hien_huu` (chuỗi thập phân `>= 0`, ví dụ `"0.1050"` hoặc `"0"`, bắt buộc)
- `loai_tsbd` (một trong: `"khong"`, `"bat_dong_san"`, `"may_moc"`, `"so_tiet_kiem"`, `"hang_ton"`, `"dat_nong_nghiep"`, `"kho_nong_san"`, bắt buộc)
- `gia_tri_tsbd_vnd` (số nguyên VND: **phải bằng `0` nếu `loai_tsbd = "khong"`, và `> 0` nếu có TSBĐ**)
- `cong_no_xac_nhan_vnd`, `doanh_thu_san_cho_ve_vnd`, `chi_phi_don_hang_vnd`, `chung_tu_xuat_vnd` (số nguyên VND `>= 0`, nhập `0` nếu không có)
- `co_chuong_trinh_chuoi`, `co_bo_chung_tu_xuat` (`0` hoặc `1`)

## 4. `--section weekly` (Bảng `weekly_cashflow_forecasts`)
Mảng JSON gồm **26 phần tử** (`tuan` từ `1` đến `26`). Nếu đã lưu `ngay_danh_gia` và `tien_kha_dung_vnd` ở bảng `financial`, chỉ cần truyền:
```json
[
  {"tuan": 1, "thu_ky_vong_vnd": 850000000, "chi_ky_vong_vnd": 700000000},
  ...
  {"tuan": 26, "thu_ky_vong_vnd": 900000000, "chi_ky_vong_vnd": 750000000}
]
```
Hệ thống sẽ tự động tính `ngay_bat_dau`, `ngay_ket_thuc`, `cua_so`, `so_du_dau_vnd` và `so_du_cuoi_vnd` khớp chuẩn 7 ngày.

## 5. `--section ar` (`accounts_receivable`), `--section ap` (`accounts_payable`) & `--section orders` (`sales_orders`)
- `ar`: Mảng các hóa đơn phải thu `{"invoice_id": "...", "ten_khach_hang": "...", "phan_loai_khach": "doanh_nghiep", "ngay_thu_du_kien": "YYYY-MM-DD", "gia_tri_vnd": 1000000000, "con_lai_vnd": 1000000000, "trang_thai": "chua_den_han", "xac_nhan_cong_no": 1, "bo_chung_tu_xuat": 0}`.
- `ap`: Mảng các hóa đơn phải trả nhà cung cấp `{"bill_id": "...", "ten_nha_cung_cap": "...", "han_thanh_toan": "YYYY-MM-DD", "gia_tri_vnd": 600000000, "da_tra_vnd": 100000000, "con_lai_vnd": 500000000, "trang_thai": "chua_den_han"}`.
- `orders`: Mảng các đơn hàng `{"order_id": "...", "ten_khach_hang": "...", "ngay_thu_tien_du_kien": "YYYY-MM-DD", "gia_tri_hop_dong_vnd": 2000000000, "chi_phi_thuc_hien_vnd": 1500000000, "da_tam_ung_vnd": 0, "trang_thai": "da_ky_chua_giao", "la_nguon_tai_tro_don_hang": 1}`.

## 6. `--section docs` (Bảng `credit_file_items`)
Mảng cập nhật trạng thái giấy tờ (`"co_san"` hoặc `"thieu"`):
```json
[
  {"ma_ho_so": "dk_kd", "trang_thai": "co_san"},
  {"ma_ho_so": "uy_quyen_cic", "trang_thai": "co_san"},
  {"ma_ho_so": "to_khai_thue", "trang_thai": "co_san"},
  {"ma_ho_so": "sao_ke", "trang_thai": "co_san"},
  {"ma_ho_so": "bctc", "trang_thai": "thieu"}
]
```
