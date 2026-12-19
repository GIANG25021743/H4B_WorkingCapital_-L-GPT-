---
name: rm-profile
description: Chất lượng hồ sơ doanh nghiệp, giấy tờ còn thiếu, chứng từ RM cần xác minh, tình trạng tín dụng (CIC, dư nợ, tài sản bảo đảm).
data_keys: profile_audit, ho_so_chung_con_thieu, phuong_an_phi_tin_dung, ho_so_tin_dung, ranking
---
# Hồ sơ và giấy tờ cần xác minh cho RM

## Nguồn dữ liệu
- `profile_audit`: % hoàn thiện, các mục thiếu bắt buộc, các điểm yếu cần củng cố.
- `ho_so_chung_con_thieu`: giấy tờ chung còn thiếu (đăng ký kinh doanh, ủy quyền CIC, tờ khai thuế, sao kê, báo cáo tài chính).
- `product_docs_to_verify` trong từng gói: chứng từ riêng của sản phẩm mà RM cần xác minh với doanh nghiệp.
- `ho_so_tin_dung`: nhóm nợ CIC, nợ quá hạn, dư nợ, hạn mức, loại và giá trị tài sản bảo đảm.

## Cách trả lời
- Liệt kê giấy tờ theo mức ưu tiên: thiếu bắt buộc trước, điểm yếu sau, chứng từ sản phẩm cuối.
- CIC lấy từ bước tra cứu sau khi doanh nghiệp đồng ý ủy quyền. Nhóm 1 là tốt nhất, nhóm 5 là xấu nhất. Có nợ quá hạn thì nhiều sản phẩm không nhận hồ sơ mới.
- Với từng giấy tờ, nói ngắn gọn vì sao cần (ví dụ sao kê để đối chiếu doanh thu và dòng tiền thật).
- Không tự điền hay đoán dữ liệu thiếu. Nói rõ trường nào đang thiếu và ảnh hưởng gì đến kết quả.
