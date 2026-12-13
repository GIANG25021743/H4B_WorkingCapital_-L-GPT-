# Snapshot điều kiện VPBank dùng trong bộ dữ liệu

Ngày chốt hồ sơ là 03/12/2026. Các trang dưới đây được đọc để lấy số đã viết công khai. Số không xuất hiện trên trang không được bịa thành biểu phí.

Không dùng mức **từ 1,5%/tháng**. Trang ưu đãi đó chỉ áp dụng 04/04/2026–04/10/2026, trước ngày chốt.

## Có số tuyệt đối

Thấu chi hóa đơn trên Hilo, trang không ghi ngày kết thúc:

https://www.vpbank.com.vn/uu-dai/sme/co-hoa-don-dien-tu-nhan-han-muc-thau-chi-vpbank-ngay-tren-phan-mem-hilo

- Lãi từ 1,7%/tháng. File ghi `lai_suat_thang_cong_khai = 0.017` và `lai_suat_nam = 0.204` vì 1,7% × 12. Phép nhân chỉ để so với sản phẩm khác đang ghi theo năm.
- Hạn mức tới 500 triệu đồng.
- Giải ngân sau khoảng 2 ngày.

Grow 500 trên Hi1, hiệu lực trang đến 31/12/2026:

https://www.vpbank.com.vn/uu-dai/sme/vay-von-uu-dai-tren-hi1

- Hạn mức tới 500 triệu đồng.
- Trang không nêu lãi suất. `P-VPB-ECOM` và `P-VPB-GROW` lấy trần này, lãi suất để minh họa. `co_so_lai_suat` của hai sản phẩm là `mot_phan_cong_khai`.

## Chỉ có mức giảm, không có lãi suất tuyệt đối

Thông cáo 21/10/2026, áp dụng từ 26/10/2026:

https://www.vpbank.com.vn/tin-tuc/thong-cao-bao-chi/2026/vpbank-giam-15-lai-suat-cho-vay-dong-hanh-cung-khach-hang-but-pha-tang-truong

- Giảm tới 1,5 điểm phần trăm/năm so với lãi suất đang áp dụng, không phải một lãi suất niêm yết.
- Hộ kinh doanh, cá nhân kinh doanh và chủ doanh nghiệp tư nhân trong sáu ngành: dược; bán lẻ hàng tiêu dùng và ăn uống; vật liệu xây dựng; du lịch; nông nghiệp và thủy sản; thủ công mỹ nghệ.
- Hoạt động liên tục từ 6 tháng. Ân hạn gốc tới 12 tháng.
- Bộ dữ liệu có mã cho năm ngành đầu trong nhóm hộ kinh doanh. Du lịch và thủ công mỹ nghệ không có mã ngành nên không sinh hồ sơ.

Gói 10.000 tỷ cho SME, 17/08/2026–31/12/2026:

https://www.vpbank.com.vn/uu-dai/sme/goi-tin-dung-uu-dai-10000-ty-dong-cho-doanh-nghiep-sme

- Giảm 1%/năm so với lãi suất cơ sở thông thường. Trang không nêu lãi suất cơ sở.
- Có nói thêm ưu đãi cho doanh nghiệp xuất khẩu và tín dụng xanh, không nêu số.

Vì vậy `P-VPB-OD-TSBD`, `P-VPB-REV`, `P-VPB-FACT`, `P-VPB-PO`, `P-VPB-SCF`, `P-VPB-EXP`, `P-VPB-AGR` và `P-VPB-HKD` có `co_so_lai_suat = minh_hoa`.
