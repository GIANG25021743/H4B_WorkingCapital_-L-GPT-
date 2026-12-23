-- Hệ thống Quản trị Tài khoản, Hồ sơ & Đánh giá Vốn lưu động SME (SQLite Schema)
-- Hỗ trợ: Đăng ký tài khoản với hồ sơ cơ bản trống -> Cập nhật từng bảng hồ sơ -> Phân tích theo sme_id.

PRAGMA foreign_keys = ON;

-- 1. Hồ sơ định danh & pháp lý cơ bản của doanh nghiệp (1 dòng / doanh nghiệp)
CREATE TABLE IF NOT EXISTS sme_profiles (
    sme_id TEXT PRIMARY KEY CHECK (length(trim(sme_id)) > 0),
    ten_doanh_nghiep TEXT NOT NULL CHECK (length(trim(ten_doanh_nghiep)) > 0),
    ma_so_thue_gia_lap TEXT NOT NULL DEFAULT '',
    loai_hinh TEXT NOT NULL DEFAULT '' CHECK (loai_hinh = '' OR loai_hinh IN ('TNHH MTV', 'TNHH', 'DNTN', 'CP', 'Hộ kinh doanh')),
    ma_nganh TEXT NOT NULL DEFAULT '',
    nganh TEXT NOT NULL DEFAULT '',
    tinh_thanh TEXT NOT NULL DEFAULT '',
    nam_thanh_lap INTEGER DEFAULT NULL,
    so_nam_hoat_dong INTEGER DEFAULT NULL CHECK (so_nam_hoat_dong IS NULL OR so_nam_hoat_dong >= 0),
    so_thang_hoat_dong INTEGER DEFAULT NULL CHECK (so_thang_hoat_dong IS NULL OR so_thang_hoat_dong >= 0),
    so_nhan_su INTEGER DEFAULT NULL CHECK (so_nhan_su IS NULL OR so_nhan_su >= 0),
    co_hoa_don_dien_tu INTEGER DEFAULT NULL CHECK (co_hoa_don_dien_tu IS NULL OR co_hoa_don_dien_tu IN (0, 1)),
    updated_at TEXT NOT NULL DEFAULT ''
);

-- 2. Tài khoản đăng nhập của doanh nghiệp trên App (1-1 với sme_id)
CREATE TABLE IF NOT EXISTS sme_accounts (
    account_id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE CHECK (length(trim(username)) > 0),
    password_hash TEXT NOT NULL,
    sme_id TEXT NOT NULL UNIQUE REFERENCES sme_profiles(sme_id) ON DELETE CASCADE,
    is_demo INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0, 1)),
    created_at TEXT NOT NULL,
    last_login_at TEXT NOT NULL DEFAULT ''
);

-- 3. Phiên đăng nhập (dùng chung cho Web App và xác thực khi AI Agent hỗ trợ cập nhật hồ sơ)
CREATE TABLE IF NOT EXISTS sme_sessions (
    session_token TEXT PRIMARY KEY,
    sme_id TEXT NOT NULL REFERENCES sme_profiles(sme_id) ON DELETE CASCADE,
    username TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);

-- 4. Kỳ đánh giá & sức khỏe tài chính - thanh khoản (có thể để trống khi mới tạo tài khoản)
CREATE TABLE IF NOT EXISTS sme_financial_assessments (
    case_id TEXT PRIMARY KEY CHECK (length(trim(case_id)) > 0),
    sme_id TEXT NOT NULL REFERENCES sme_profiles(sme_id) ON DELETE CASCADE,
    ngay_danh_gia TEXT NOT NULL DEFAULT '',
    pham_vi_tu_van TEXT NOT NULL DEFAULT '' CHECK (pham_vi_tu_van = '' OR pham_vi_tu_van IN ('thi_truong', 'chi_vpbank')),
    doanh_thu_12_thang_vnd INTEGER DEFAULT NULL CHECK (doanh_thu_12_thang_vnd IS NULL OR doanh_thu_12_thang_vnd >= 0),
    loi_nhuan_gop_pct TEXT NOT NULL DEFAULT '',
    chi_phi_van_hanh_tren_doanh_thu TEXT NOT NULL DEFAULT '',
    chi_phi_van_hanh_thang_vnd INTEGER DEFAULT NULL CHECK (chi_phi_van_hanh_thang_vnd IS NULL OR chi_phi_van_hanh_thang_vnd >= 0),
    ngan_sach_doanh_thu_thang_vnd INTEGER DEFAULT NULL CHECK (ngan_sach_doanh_thu_thang_vnd IS NULL OR ngan_sach_doanh_thu_thang_vnd >= 0),
    tien_kha_dung_vnd INTEGER DEFAULT NULL,
    so_du_so_sach_vnd INTEGER DEFAULT NULL,
    so_ngay_co_the_tu_xoay INTEGER DEFAULT NULL CHECK (so_ngay_co_the_tu_xoay IS NULL OR so_ngay_co_the_tu_xoay >= 0),
    ngay_chi_trong_yeu TEXT NOT NULL DEFAULT '',
    ngay_thu_vu_du_kien TEXT NOT NULL DEFAULT '',
    muc_dich_von TEXT NOT NULL DEFAULT 'inventory',
    updated_at TEXT NOT NULL DEFAULT '',
    CHECK (case_id = sme_id)
);

-- 5. Quan hệ tín dụng, CIC, tài sản bảo đảm & tổng nguồn tài trợ đối ứng
CREATE TABLE IF NOT EXISTS sme_credit_collateral (
    case_id TEXT PRIMARY KEY REFERENCES sme_financial_assessments(case_id) ON DELETE CASCADE,
    sme_id TEXT NOT NULL REFERENCES sme_profiles(sme_id) ON DELETE CASCADE,
    nhom_no_cic INTEGER DEFAULT NULL CHECK (nhom_no_cic IS NULL OR nhom_no_cic BETWEEN 1 AND 5),
    no_qua_han INTEGER DEFAULT NULL CHECK (no_qua_han IS NULL OR no_qua_han IN (0, 1)),
    ngan_hang_chinh TEXT NOT NULL DEFAULT '',
    du_no_hien_huu_vnd INTEGER DEFAULT NULL CHECK (du_no_hien_huu_vnd IS NULL OR du_no_hien_huu_vnd >= 0),
    han_muc_tong_vnd INTEGER DEFAULT NULL CHECK (han_muc_tong_vnd IS NULL OR han_muc_tong_vnd >= 0),
    han_muc_chua_dung_vnd INTEGER DEFAULT NULL CHECK (han_muc_chua_dung_vnd IS NULL OR han_muc_chua_dung_vnd >= 0),
    lai_suat_han_muc_hien_huu TEXT NOT NULL DEFAULT '',
    loai_tsbd TEXT NOT NULL DEFAULT '' CHECK (
        loai_tsbd = '' OR loai_tsbd IN ('khong', 'bat_dong_san', 'may_moc', 'so_tiet_kiem', 'hang_ton', 'dat_nong_nghiep', 'kho_nong_san')
    ),
    gia_tri_tsbd_vnd INTEGER DEFAULT NULL CHECK (gia_tri_tsbd_vnd IS NULL OR gia_tri_tsbd_vnd >= 0),
    cong_no_xac_nhan_vnd INTEGER DEFAULT NULL CHECK (cong_no_xac_nhan_vnd IS NULL OR cong_no_xac_nhan_vnd >= 0),
    doanh_thu_san_cho_ve_vnd INTEGER DEFAULT NULL CHECK (doanh_thu_san_cho_ve_vnd IS NULL OR doanh_thu_san_cho_ve_vnd >= 0),
    chi_phi_don_hang_vnd INTEGER DEFAULT NULL CHECK (chi_phi_don_hang_vnd IS NULL OR chi_phi_don_hang_vnd >= 0),
    chung_tu_xuat_vnd INTEGER DEFAULT NULL CHECK (chung_tu_xuat_vnd IS NULL OR chung_tu_xuat_vnd >= 0),
    co_chuong_trinh_chuoi INTEGER DEFAULT NULL CHECK (co_chuong_trinh_chuoi IS NULL OR co_chuong_trinh_chuoi IN (0, 1)),
    co_bo_chung_tu_xuat INTEGER DEFAULT NULL CHECK (co_bo_chung_tu_xuat IS NULL OR co_bo_chung_tu_xuat IN (0, 1)),
    updated_at TEXT NOT NULL DEFAULT '',
    CHECK (
        loai_tsbd = ''
        OR gia_tri_tsbd_vnd IS NULL
        OR (loai_tsbd = 'khong' AND gia_tri_tsbd_vnd = 0)
        OR (loai_tsbd <> 'khong' AND gia_tri_tsbd_vnd > 0)
    )
);

-- 6. Dự báo dòng tiền 26 tuần của doanh nghiệp
CREATE TABLE IF NOT EXISTS weekly_cashflow_forecasts (
    sme_id TEXT NOT NULL REFERENCES sme_profiles(sme_id) ON DELETE CASCADE,
    tuan INTEGER NOT NULL CHECK (tuan BETWEEN 1 AND 26),
    cua_so TEXT NOT NULL DEFAULT '',
    ngay_bat_dau TEXT NOT NULL,
    ngay_ket_thuc TEXT NOT NULL,
    so_du_dau_vnd INTEGER NOT NULL DEFAULT 0,
    thu_ky_vong_vnd INTEGER NOT NULL CHECK (thu_ky_vong_vnd >= 0),
    chi_ky_vong_vnd INTEGER NOT NULL CHECK (chi_ky_vong_vnd >= 0),
    so_du_cuoi_vnd INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (sme_id, tuan)
);

-- 7. Công nợ phải thu chi tiết (Hóa đơn bán hàng)
CREATE TABLE IF NOT EXISTS accounts_receivable (
    invoice_id TEXT PRIMARY KEY CHECK (length(trim(invoice_id)) > 0),
    sme_id TEXT NOT NULL REFERENCES sme_profiles(sme_id) ON DELETE CASCADE,
    customer_id TEXT NOT NULL DEFAULT '',
    ten_khach_hang TEXT NOT NULL DEFAULT '',
    phan_loai_khach TEXT NOT NULL DEFAULT '',
    ngay_hoa_don TEXT NOT NULL DEFAULT '',
    han_thanh_toan TEXT NOT NULL DEFAULT '',
    ngay_thu_du_kien TEXT NOT NULL DEFAULT '',
    gia_tri_vnd INTEGER NOT NULL DEFAULT 0 CHECK (gia_tri_vnd >= 0),
    da_thu_vnd INTEGER NOT NULL DEFAULT 0 CHECK (da_thu_vnd >= 0),
    con_lai_vnd INTEGER NOT NULL DEFAULT 0 CHECK (con_lai_vnd >= 0),
    trang_thai TEXT NOT NULL DEFAULT '',
    xac_nhan_cong_no INTEGER NOT NULL DEFAULT 0 CHECK (xac_nhan_cong_no IN (0, 1)),
    ngoai_te TEXT NOT NULL DEFAULT 'VND',
    bo_chung_tu_xuat INTEGER NOT NULL DEFAULT 0 CHECK (bo_chung_tu_xuat IN (0, 1)),
    gia_tri_ngoai_te TEXT NOT NULL DEFAULT '',
    ty_gia_quy_doi TEXT NOT NULL DEFAULT ''
);

-- 7b. Công nợ phải trả chi tiết (Hóa đơn nhà cung cấp)
CREATE TABLE IF NOT EXISTS accounts_payable (
    bill_id TEXT PRIMARY KEY CHECK (length(trim(bill_id)) > 0),
    sme_id TEXT NOT NULL REFERENCES sme_profiles(sme_id) ON DELETE CASCADE,
    supplier_id TEXT NOT NULL DEFAULT '',
    ten_nha_cung_cap TEXT NOT NULL DEFAULT '',
    ngay_hoa_don TEXT NOT NULL DEFAULT '',
    han_thanh_toan TEXT NOT NULL DEFAULT '',
    gia_tri_vnd INTEGER NOT NULL DEFAULT 0 CHECK (gia_tri_vnd >= 0),
    da_tra_vnd INTEGER NOT NULL DEFAULT 0 CHECK (da_tra_vnd >= 0),
    con_lai_vnd INTEGER NOT NULL DEFAULT 0 CHECK (con_lai_vnd >= 0),
    trang_thai TEXT NOT NULL DEFAULT ''
);

-- 8. Đơn hàng / Hợp đồng bán đã ký chưa giao
CREATE TABLE IF NOT EXISTS sales_orders (
    order_id TEXT PRIMARY KEY CHECK (length(trim(order_id)) > 0),
    sme_id TEXT NOT NULL REFERENCES sme_profiles(sme_id) ON DELETE CASCADE,
    ten_khach_hang TEXT NOT NULL DEFAULT '',
    phan_loai_khach TEXT NOT NULL DEFAULT '',
    ngay_ky TEXT NOT NULL DEFAULT '',
    ngay_giao_du_kien TEXT NOT NULL DEFAULT '',
    ngay_thu_tien_du_kien TEXT NOT NULL DEFAULT '',
    gia_tri_hop_dong_vnd INTEGER NOT NULL DEFAULT 0 CHECK (gia_tri_hop_dong_vnd >= 0),
    chi_phi_thuc_hien_vnd INTEGER NOT NULL DEFAULT 0 CHECK (chi_phi_thuc_hien_vnd >= 0),
    da_tam_ung_vnd INTEGER NOT NULL DEFAULT 0 CHECK (da_tam_ung_vnd >= 0),
    trang_thai TEXT NOT NULL DEFAULT 'da_ky_chua_giao',
    ngoai_te TEXT NOT NULL DEFAULT 'VND',
    ty_gia_quy_doi TEXT NOT NULL DEFAULT '',
    la_nguon_tai_tro_don_hang INTEGER NOT NULL DEFAULT 0 CHECK (la_nguon_tai_tro_don_hang IN (0, 1))
);

-- 9. Danh mục hồ sơ pháp lý / tín dụng chung của doanh nghiệp
CREATE TABLE IF NOT EXISTS credit_file_items (
    sme_id TEXT NOT NULL REFERENCES sme_profiles(sme_id) ON DELETE CASCADE,
    ma_ho_so TEXT NOT NULL CHECK (length(trim(ma_ho_so)) > 0),
    ten_ho_so TEXT NOT NULL,
    trang_thai TEXT NOT NULL CHECK (trang_thai IN ('co_san', 'thieu')),
    PRIMARY KEY (sme_id, ma_ho_so)
);

-- 10. Danh mục sản phẩm tài trợ chuẩn (dùng chung cho toàn hệ thống)
CREATE TABLE IF NOT EXISTS financing_products (
    ma_san_pham TEXT PRIMARY KEY CHECK (length(trim(ma_san_pham)) > 0),
    nha_cung_cap TEXT NOT NULL,
    nhom TEXT NOT NULL,
    ten_san_pham TEXT NOT NULL,
    mo_ta TEXT NOT NULL DEFAULT '',
    lai_suat_nam_toi_thieu TEXT NOT NULL,
    lai_suat_nam_toi_da TEXT NOT NULL,
    phi_khoan_vay_pct TEXT NOT NULL,
    so_ngay_giai_ngan INTEGER NOT NULL CHECK (so_ngay_giai_ngan >= 0),
    ky_han_toi_da_ngay INTEGER NOT NULL CHECK (ky_han_toi_da_ngay > 0),
    han_muc_toi_da_vnd INTEGER NOT NULL CHECK (han_muc_toi_da_vnd >= 0),
    ty_le_ung_truoc TEXT NOT NULL,
    nguon_tai_san TEXT NOT NULL,
    cic_toi_da INTEGER NOT NULL CHECK (cic_toi_da BETWEEN 1 AND 5),
    so_nam_hoat_dong_toi_thieu INTEGER NOT NULL CHECK (so_nam_hoat_dong_toi_thieu >= 0),
    doanh_thu_toi_thieu_vnd INTEGER NOT NULL CHECK (doanh_thu_toi_thieu_vnd >= 0),
    yeu_cau_tsbd TEXT NOT NULL,
    nganh_ap_dung TEXT NOT NULL,
    yeu_cau_chuong_trinh_scf INTEGER NOT NULL CHECK (yeu_cau_chuong_trinh_scf IN (0, 1)),
    pham_vi TEXT NOT NULL CHECK (pham_vi IN ('thi_truong', 'tu_van_vpbank')),
    doi_tuong TEXT NOT NULL CHECK (doi_tuong IN ('all', 'doanh_nghiep', 'ho_kinh_doanh')),
    so_thang_hoat_dong_toi_thieu INTEGER NOT NULL CHECK (so_thang_hoat_dong_toi_thieu >= 0),
    co_so_lai_suat TEXT NOT NULL DEFAULT '',
    lai_suat_thang_cong_khai TEXT NOT NULL DEFAULT '',
    url_tham_chieu TEXT NOT NULL DEFAULT '',
    ghi_chu_nguon TEXT NOT NULL DEFAULT '',
    bieu_phi TEXT NOT NULL DEFAULT ''
);

-- 11. Lịch sử kết quả đánh giá của từng doanh nghiệp (phục vụ AI Agent / UI tra cứu)
CREATE TABLE IF NOT EXISTS case_analysis_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL,
    sme_id TEXT NOT NULL REFERENCES sme_profiles(sme_id) ON DELETE CASCADE,
    analyzed_at TEXT NOT NULL,
    quyet_dinh_so_bo TEXT NOT NULL,
    san_pham_de_xuat TEXT NOT NULL DEFAULT '',
    nhu_cau_von_btc_vnd INTEGER NOT NULL DEFAULT 0,
    result_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_accounts_sme ON sme_accounts(sme_id);
CREATE INDEX IF NOT EXISTS idx_sessions_sme ON sme_sessions(sme_id, is_active);
CREATE INDEX IF NOT EXISTS idx_fin_assess_sme ON sme_financial_assessments(sme_id);
CREATE INDEX IF NOT EXISTS idx_credit_coll_sme ON sme_credit_collateral(sme_id);

-- Bằng chứng đồng ý chia sẻ dữ liệu & ủy quyền tra cứu CIC
CREATE TABLE IF NOT EXISTS sme_consents (
    sme_id TEXT PRIMARY KEY REFERENCES sme_profiles(sme_id) ON DELETE CASCADE,
    consent_data_sharing INTEGER NOT NULL CHECK (consent_data_sharing IN (0, 1)),
    consent_cic INTEGER NOT NULL CHECK (consent_cic IN (0, 1)),
    text_version TEXT NOT NULL DEFAULT 'v1',
    consented_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_weekly_cf_sme ON weekly_cashflow_forecasts(sme_id);
CREATE INDEX IF NOT EXISTS idx_ar_sme ON accounts_receivable(sme_id);
CREATE INDEX IF NOT EXISTS idx_ap_sme ON accounts_payable(sme_id);
CREATE INDEX IF NOT EXISTS idx_orders_sme ON sales_orders(sme_id);
CREATE INDEX IF NOT EXISTS idx_docs_sme ON credit_file_items(sme_id);
CREATE INDEX IF NOT EXISTS idx_runs_sme ON case_analysis_runs(sme_id, analyzed_at);

-- Tài khoản và phiên đăng nhập của RM (chuyên viên quan hệ khách hàng ngân hàng)
CREATE TABLE IF NOT EXISTS rm_accounts (
    rm_id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE CHECK (length(trim(username)) > 0),
    password_hash TEXT NOT NULL,
    ho_ten TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rm_sessions (
    session_token TEXT PRIMARY KEY,
    rm_id INTEGER NOT NULL REFERENCES rm_accounts(rm_id) ON DELETE CASCADE,
    username TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);

-- Hồ sơ phương án gửi RM duyệt. snapshot_json là bản chụp phương án tại thời điểm gửi (hoặc sau khi RM chỉnh sửa và duyệt).
-- ghi_chu_gui_sme: lý do/ghi chú RM gửi doanh nghiệp. ghi_chu_noi_bo: chỉ RM thấy.
CREATE TABLE IF NOT EXISTS rm_reviews (
    review_id INTEGER PRIMARY KEY AUTOINCREMENT,
    sme_id TEXT NOT NULL REFERENCES sme_profiles(sme_id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'cho_rm_duyet'
        CHECK (status IN ('cho_rm_duyet', 'rm_da_duyet', 'rm_tu_choi', 'can_bo_sung_ho_so')),
    snapshot_json TEXT NOT NULL,
    submitted_at TEXT NOT NULL,
    decided_at TEXT NOT NULL DEFAULT '',
    rm_username TEXT NOT NULL DEFAULT '',
    rm_ho_ten TEXT NOT NULL DEFAULT '',
    ghi_chu_gui_sme TEXT NOT NULL DEFAULT '',
    ghi_chu_noi_bo TEXT NOT NULL DEFAULT '',
    muc_dich_von TEXT NOT NULL DEFAULT '',
    requested_amount_vnd INTEGER DEFAULT NULL,
    requested_note TEXT NOT NULL DEFAULT '',
    requested_at TEXT NOT NULL DEFAULT '',
    return_reason_code TEXT NOT NULL DEFAULT '',
    reject_reason_code TEXT NOT NULL DEFAULT '',
    rm_edits_json TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_rm_reviews_sme ON rm_reviews(sme_id, review_id);
CREATE INDEX IF NOT EXISTS idx_rm_reviews_status ON rm_reviews(status);

-- Nhật ký phiên tư vấn & lịch sử đồng ý theo version
CREATE TABLE IF NOT EXISTS sme_session_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    sme_id TEXT NOT NULL REFERENCES sme_profiles(sme_id) ON DELETE CASCADE,
    version INTEGER NOT NULL DEFAULT 1,
    event_text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_session_events_sme ON sme_session_events(sme_id, event_id);
-- Quan điểm của doanh nghiệp về khoản vay sắp tới, thu thập qua chatbot SME. Mỗi loại chỉ có một bản hiện hành (superseded = 0); bản cũ giữ lại làm lịch sử.
CREATE TABLE IF NOT EXISTS sme_borrowing_views (
    view_id INTEGER PRIMARY KEY AUTOINCREMENT,
    sme_id TEXT NOT NULL REFERENCES sme_profiles(sme_id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('xac_nhan_nhu_cau', 'so_tien_mong_muon', 'ngay_can_von', 'uu_tien', 'san_sang_the_chap', 'ghi_chu')),
    value TEXT NOT NULL,
    source_text TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    superseded INTEGER NOT NULL DEFAULT 0 CHECK (superseded IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_sme_views_sme ON sme_borrowing_views(sme_id, superseded, kind);

-- Lịch sử hội thoại của chatbot SME.
CREATE TABLE IF NOT EXISTS sme_chat_messages (
    message_id INTEGER PRIMARY KEY AUTOINCREMENT,
    sme_id TEXT NOT NULL REFERENCES sme_profiles(sme_id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'bot')),
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sme_chat_sme ON sme_chat_messages(sme_id, message_id);

-- Nhật ký giám sát AI (không lưu PII hoặc nội dung nhạy cảm thô).
CREATE TABLE IF NOT EXISTS ai_audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    role TEXT NOT NULL,
    component TEXT NOT NULL,
    sme_id TEXT,
    model TEXT,
    prompt_version TEXT,
    prompt_hash TEXT,
    attempts INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    error_summary TEXT
);
CREATE INDEX IF NOT EXISTS idx_ai_audit_created ON ai_audit_logs(created_at);
CREATE INDEX IF NOT EXISTS idx_ai_audit_component ON ai_audit_logs(component, status);

-- Hộp thư thông báo kết quả RM trả về cho doanh nghiệp (SME) — không chứa ghi chú nội bộ của RM.
CREATE TABLE IF NOT EXISTS sme_notifications (
    notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
    sme_id TEXT NOT NULL REFERENCES sme_profiles(sme_id) ON DELETE CASCADE,
    review_id INTEGER,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    message TEXT NOT NULL DEFAULT '',
    rm_ho_ten TEXT NOT NULL DEFAULT '',
    is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sme_notif_sme ON sme_notifications(sme_id, notification_id);
