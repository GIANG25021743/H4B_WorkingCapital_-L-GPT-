# Luật phương án tham chiếu

Phương án tham chiếu được tính từ các bảng số và từ `financing_products.csv` theo luật dưới đây. Đây là một baseline minh bạch, không phải phê duyệt tín dụng thật. Đây là hướng dẫn, không phải đáp án. Đề bài Vòng 2, Chủ đề 1 là văn bản ràng buộc; điều kiện sản phẩm bắt buộc nằm ở Phụ lục A của đề bài.

`NhanhVon` và `VonLinhHoat` không phải tổ chức có thật.

Lãi suất lấy từ website VPBank chỉ khi `co_so_lai_suat = cong_khai`. Hiện chỉ có thấu chi hóa đơn điện tử: trang Hilo nêu **từ 1,7%/tháng**, hạn mức **500 triệu**, giải ngân khoảng **2 ngày**. Bộ dữ liệu quy đổi 1,7% × 12 = 0,204 để so với sản phẩm ghi theo năm. Đây không phải lãi suất năm VPBank công bố. Chi tiết và các trang không có số tuyệt đối nằm ở `docs/vpbank-public-snapshot.md`.

## Phạm vi sản phẩm theo hồ sơ

- `pham_vi_tu_van = thi_truong`: 1.000 SME đầu. Sản phẩm `pham_vi = tu_van_vpbank` không được xét. `P-VPB-REV` vẫn nằm trong tập này.
- `pham_vi_tu_van = chi_vpbank`: 300 doanh nghiệp và 50 hộ kinh doanh. Chỉ sản phẩm `nha_cung_cap = VPBank` được xét. Ngân hàng giao dịch của các hồ sơ này là VPBank.

Hộ kinh doanh (`loai_hinh = Hộ kinh doanh`) không dùng sản phẩm `doi_tuong = doanh_nghiep`. Sản phẩm `P-VPB-HKD` chỉ nhận hộ kinh doanh, hoạt động từ 6 tháng, và ngành `duoc_phan_phoi`, `phan_phoi_fmcg`, `f_and_b`, `xay_dung` hoặc `nong_san`. Điều kiện 6 tháng và danh sách ngành bám thông cáo 21/10/2026. Du lịch và thủ công mỹ nghệ có trong thông cáo nhưng bộ dữ liệu không có mã ngành đó. Trần 2 tỷ và dải lãi của `P-VPB-HKD` là minh họa.

## Nhu cầu vốn

Với số dư đầu kỳ bằng tiền khả dụng VND:

```text
số dư cuối tuần = số dư đầu tuần + thu kỳ vọng − chi kỳ vọng
nhu cầu = làm tròn lên hàng triệu của max(0, mức an toàn − số dư thấp nhất trong 26 tuần)
```

Mức an toàn = max(14/30 chi phí vận hành tháng, 30.000.000 VND), làm tròn đến nghìn VND gần nhất.

Nếu nhu cầu bằng 0, quyết định là `khong_can_von`.

## Sản phẩm bị loại khi

Mười điều kiện ràng buộc ở Phụ lục A của đề bài là phần bắt buộc; tập luyện tập (`practice_set/`) theo đúng mười điều kiện đó. Danh sách dưới đây là luật tham chiếu và có thêm hai điều kiện về số tiền và kỳ hạn (đánh dấu *). Hai điều kiện này phụ thuộc nhu cầu vốn đội tự tính, nên không nằm trong Phụ lục A và không có trong tập luyện tập. Tương tự, khi nhu cầu bằng 0, luật tham chiếu không xét sản phẩm nào; theo Phụ lục A, các sản phẩm đó vẫn có thể đủ điều kiện hồ sơ.

Theo luật tham chiếu, một điều kiện sau đây đủ để loại sản phẩm:

- Nhóm nợ CIC cao hơn `cic_toi_da`. Hồ sơ `no_qua_han = 1` không được cấp mới, kể cả kênh nhận đến nhóm 3.
- Số tháng hoạt động dưới `so_thang_hoat_dong_toi_thieu`, hoặc số năm dưới `so_nam_hoat_dong_toi_thieu`.
- Doanh thu 12 tháng dưới sàn của sản phẩm.
- Thiếu hóa đơn điện tử đối với `P-VPB-OD-HDDT`, hoặc hạn mức hiện hữu không thuộc VPBank đối với `P-VPB-LIMIT`.
- Sai ngành. `nganh_ap_dung` có thể là `all` hoặc nhiều mã cách nhau bởi `|`.
- Cần chương trình chuỗi (`yeu_cau_chuong_trinh_scf = 1`) nhưng `co_chuong_trinh_chuoi = 0`.
- Cần tài sản cứng nhưng SME không có bất động sản, máy móc hoặc sổ tiết kiệm.
- Cần hàng tồn hoặc tài sản mà SME không có.
- Cần tài sản nông nghiệp nhưng SME không có.
- Không có đúng nguồn tiền: hạn mức trống, công nợ đã xác nhận, chi phí đơn hàng, bộ chứng từ xuất, doanh thu sàn, hoặc giá trị tài sản.
- (*) Số tiền tính được dưới 50 triệu.
- (*) Số ngày dùng vốn lớn hơn 1,5 lần kỳ hạn tối đa.

Bao thanh toán ngân hàng không nhận khoản phải thu của sàn thương mại điện tử. Khoản đó chỉ đi vào sản phẩm ứng doanh thu nhà bán. Khi doanh thu sàn đang chờ về, nhóm sản phẩm có nguồn `tin_chap` không được xét cho nhu cầu này.

Vay tuần hoàn (`P-VPB-REV`) đủ điều kiện khi doanh nghiệp có tài sản bảo đảm cứng hoặc hàng tồn kho, hoặc khi nhóm nợ là 1 và doanh thu 12 tháng từ 20 tỷ (Phụ lục A, điều kiện 10). Nếu chỉ dựa trên nhóm nợ và doanh thu (tín chấp), trần là **2 tỷ**. Nếu có tài sản, trần catalog 8 tỷ được dùng. Trần 2 tỷ là cố ý, để khoản vay tín chấp chung không che các kênh gắn với hóa đơn, đơn hàng hoặc chứng từ.

Hạn mức sẵn có (`P-EXIST`) lấy số tiền bằng `han_muc_chua_dung_vnd`, lãi suất bằng `lai_suat_han_muc_hien_huu`, giải ngân sau 1 ngày. Chỉ khi nhóm nợ không quá 2.

## Số tiền, chi phí, điểm

```text
số tiền = min(nhu cầu, trần sản phẩm, giá trị nguồn × tỷ lệ ứng trước)
chi phí = số tiền × (lãi suất năm × số ngày dùng vốn / 365 + phí khoản vay)
tỷ lệ đáp ứng = số tiền / nhu cầu
```

Số ngày dùng vốn:

- Với nguồn là hóa đơn, đơn hàng, chứng từ xuất, chuỗi, sàn hoặc vụ mùa, tính từ ngày giải ngân đến ngày nguồn đó thu về. Nguồn vụ mùa dùng `ngay_thu_vu_du_kien`.
- Với hạn mức, thấu chi và vay theo dòng tiền, tính đến tuần số dư tự vượt mức an toàn trở lại. Số ngày dùng vốn tối thiểu là 7.

Lãi suất minh họa nằm trong dải danh mục. Nội suy theo hệ số 0,15, 0,55, 0,85 và 1 cho CIC 1, 2, 3 và 4–5. Cộng 0,10 nếu hoạt động dưới 3 năm, giới hạn hệ số tối đa 1 và làm tròn lãi suất năm đến 4 chữ số thập phân. Hạn mức hiện hữu dùng lãi suất của hồ sơ.

Điểm 0–100, chưa kể phạt kỳ hạn:

- Bình thường: 34% tỷ lệ đáp ứng, 36% điểm chi phí, 16% kịp tiến độ, 14% kỳ hạn.
- Khi ngày chi bắt buộc còn không quá 4 ngày và chủ doanh nghiệp không có ngày tự xoay vốn: 30% đáp ứng, 16% chi phí, 40% kịp tiến độ, 14% kỳ hạn.

Điểm chi phí = `(0,10 − chi phí/số tiền) / 0,10`, chặn trong đoạn 0 đến 1. Chi phí bằng 10% số tiền giải ngân được xem là rất đắt cho một vòng vốn.

Kịp tiến độ = 1 nếu số ngày giải ngân không vượt số ngày còn lại đến ngày chi bắt buộc cộng số ngày chủ doanh nghiệp tự xoay. Nếu thiếu hụt bắt đầu ở tuần 1, giới hạn số ngày còn lại đến ngày chi ở tối đa 4. Ngược lại = 0,15. Sản phẩm chậm vẫn có thể là phương án hợp lệ, nhưng điểm thấp.

Nếu số ngày dùng vốn vượt 1,25 lần kỳ hạn, trừ 25 điểm. Vượt 1,5 lần thì loại.

Hòa điểm thì chọn chi phí tiền thấp hơn, rồi đến kênh giải ngân nhanh hơn.

## Cách chốt quyết định

1. Lấy các sản phẩm hợp lệ phủ ít nhất 70% nhu cầu. Chọn điểm cao nhất. Mã quyết định là nhóm của sản phẩm đó (`thau_chi`, `bao_thanh_toan`, `tai_tro_don_hang`, …).
2. Nếu không có sản phẩm nào đủ 70% nhưng có sản phẩm phủ từ 45%: `tai_tro_mot_phan_va_von_chu`. Phần thiếu là vốn chủ hoặc giảm quy mô.
3. Nếu không có kênh nào phủ từ 45%: `khong_du_dieu_kien_tin_dung`.
4. Sau các bước trên, nếu biên lợi nhuận gộp thấp hơn tỷ lệ chi phí vận hành trên doanh thu trên 0,5 điểm phần trăm và nhu cầu lớn hơn một tháng chi phí vận hành: ghi đè thành `khong_nen_vay_thieu_hut_co_cau`. Sản phẩm ngân hàng vẫn có thể nằm ở `san_pham_ngan_hang_san_sang_duyet` để thấy khoản vay bị từ chối vì lý do kinh doanh, không phải vì thiếu điều kiện hồ sơ.

`la_phuong_an_tham_chieu = 1` đúng một dòng trong `financing_evaluations` khi quyết định là có giải ngân. Hồ sơ không vay không có cờ này.

`goi_y_ket_hop` chỉ là gợi ý khi còn dư địa ở một nguồn tài sản khác. Không phải nhãn.

## Việc agent nên làm thêm

Luật trên không cộng hai sản phẩm thành một phương án chính thức, không mặc cả lãi suất, và không xử lý thưởng Tết. Một đội có thể tốt hơn baseline nếu chứng minh được phương án kết hợp rẻ hơn hoặc nếu chỉ ra lỗ hổng nằm ở tuần 14–26 chứ không nằm trong 13 tuần điều hành.
