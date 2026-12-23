"""SQLite storage, authentication, session, and sectional profile management for SME working capital."""
from __future__ import annotations

import argparse
import csv
import hashlib
import hmac
import json
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

STORAGE_DIR = Path(__file__).resolve().parent
ROOT_DIR = STORAGE_DIR.parent
SCHEMA_PATH = STORAGE_DIR / 'schema.sql'
DEFAULT_DB_PATH = STORAGE_DIR / 'working_capital.db'
DEFAULT_DATA_DIR = ROOT_DIR / 'data'

DEMO_SME_IDS = (
    'SME0009', 'SME1091', 'SME0007', 'SME0157', 'SME0119', 'SME0131', 'SME0193', 'SME1301',
    'SME0663', 'SME0010', 'SME1350', 'SME0001',
)
DEMO_DEFAULT_PASSWORD = 'demo123'

PURPOSE_LABELS = {
    'inventory': 'Mua hàng tồn kho hoặc nguyên liệu',
    'supplier': 'Thanh toán nhà cung cấp',
    'payroll': 'Chi lương và vận hành',
    'order': 'Thực hiện đơn hàng',
    'ar': 'Bù công nợ chờ thu',
    'other': 'Bổ sung vốn lưu động khác',
}

RETURN_REASONS = {
    'source': 'Cần đối soát nguồn trả và ngày thu.',
    'cash': 'Cần kiểm tra số tiền khả dụng và lịch chi.',
    'priority': 'Cần xác nhận lại ưu tiên của doanh nghiệp.',
    'docs': 'Cần xác minh thêm chứng từ.',
}

REJECT_REASONS = {
    'risk': 'Rủi ro trả nợ cao hơn mức chấp nhận',
    'purpose': 'Mục đích vay chưa phù hợp với vốn lưu động',
    'structural': 'Thiếu hụt mang tính cơ cấu, vay thêm không giải quyết được',
    'policy': 'Ngoài phạm vi hoặc chính sách tư vấn',
    'other': 'Lý do khác',
}

STANDARD_CREDIT_DOCS = (
    ('dk_kd', 'Giấy chứng nhận đăng ký doanh nghiệp'),
    ('uy_quyen_cic', 'Giấy ủy quyền tra cứu CIC'),
    ('to_khai_thue', 'Tờ khai thuế 12 tháng gần nhất'),
    ('sao_ke', 'Sao kê tài khoản thanh toán 12 tháng'),
    ('bctc', 'Báo cáo tài chính năm gần nhất và số liệu tạm'),
)

SECTOR_LABELS = {
    'thuc_pham': 'Chế biến thực phẩm',
    'duoc_phan_phoi': 'Phân phối dược phẩm',
    'co_khi': 'Cơ khí chế tạo',
    'nong_san': 'Nông sản và chế biến',
    'det_may': 'Dệt may và phụ liệu',
    'ban_le': 'Bán lẻ và thương mại',
    'tmdt': 'Thương mại điện tử',
    'xay_dung': 'Xây dựng và vật liệu',
    'logistics': 'Vận tải và kho bãi',
    'dich_vu': 'Dịch vụ doanh nghiệp',
}

PROFILE_COLS = (
    'sme_id', 'ten_doanh_nghiep', 'ma_so_thue_gia_lap', 'loai_hinh',
    'ma_nganh', 'nganh', 'tinh_thanh', 'nam_thanh_lap',
    'so_nam_hoat_dong', 'so_thang_hoat_dong', 'so_nhan_su', 'co_hoa_don_dien_tu',
)

ASSESSMENT_COLS = (
    'case_id', 'sme_id', 'ngay_danh_gia', 'pham_vi_tu_van',
    'doanh_thu_12_thang_vnd', 'loi_nhuan_gop_pct', 'chi_phi_van_hanh_tren_doanh_thu',
    'chi_phi_van_hanh_thang_vnd', 'ngan_sach_doanh_thu_thang_vnd',
    'tien_kha_dung_vnd', 'so_du_so_sach_vnd', 'so_ngay_co_the_tu_xoay',
    'ngay_chi_trong_yeu', 'ngay_thu_vu_du_kien',
)

CREDIT_COLLATERAL_COLS = (
    'case_id', 'sme_id', 'nhom_no_cic', 'no_qua_han', 'ngan_hang_chinh',
    'du_no_hien_huu_vnd', 'han_muc_tong_vnd', 'han_muc_chua_dung_vnd',
    'lai_suat_han_muc_hien_huu', 'loai_tsbd', 'gia_tri_tsbd_vnd',
    'cong_no_xac_nhan_vnd', 'doanh_thu_san_cho_ve_vnd', 'chi_phi_don_hang_vnd',
    'chung_tu_xuat_vnd', 'co_chuong_trinh_chuoi', 'co_bo_chung_tu_xuat',
)

WEEKLY_COLS = (
    'sme_id', 'tuan', 'cua_so', 'ngay_bat_dau', 'ngay_ket_thuc',
    'so_du_dau_vnd', 'thu_ky_vong_vnd', 'chi_ky_vong_vnd', 'so_du_cuoi_vnd',
)

AR_COLS = (
    'invoice_id', 'sme_id', 'customer_id', 'ten_khach_hang', 'phan_loai_khach',
    'ngay_hoa_don', 'han_thanh_toan', 'ngay_thu_du_kien', 'gia_tri_vnd',
    'da_thu_vnd', 'con_lai_vnd', 'trang_thai', 'xac_nhan_cong_no',
    'ngoai_te', 'bo_chung_tu_xuat', 'gia_tri_ngoai_te', 'ty_gia_quy_doi',
)

AP_COLS = (
    'bill_id', 'sme_id', 'supplier_id', 'ten_nha_cung_cap',
    'ngay_hoa_don', 'han_thanh_toan', 'gia_tri_vnd',
    'da_tra_vnd', 'con_lai_vnd', 'trang_thai',
)

ORDER_COLS = (
    'order_id', 'sme_id', 'ten_khach_hang', 'phan_loai_khach', 'ngay_ky',
    'ngay_giao_du_kien', 'ngay_thu_tien_du_kien', 'gia_tri_hop_dong_vnd',
    'chi_phi_thuc_hien_vnd', 'da_tam_ung_vnd', 'trang_thai', 'ngoai_te',
    'ty_gia_quy_doi', 'la_nguon_tai_tro_don_hang',
)

DOC_COLS = ('sme_id', 'ma_ho_so', 'ten_ho_so', 'trang_thai')

PRODUCT_COLS = (
    'ma_san_pham', 'nha_cung_cap', 'nhom', 'ten_san_pham', 'mo_ta',
    'lai_suat_nam_toi_thieu', 'lai_suat_nam_toi_da', 'phi_khoan_vay_pct',
    'so_ngay_giai_ngan', 'ky_han_toi_da_ngay', 'han_muc_toi_da_vnd',
    'ty_le_ung_truoc', 'nguon_tai_san', 'cic_toi_da',
    'so_nam_hoat_dong_toi_thieu', 'doanh_thu_toi_thieu_vnd', 'yeu_cau_tsbd',
    'nganh_ap_dung', 'yeu_cau_chuong_trinh_scf', 'pham_vi', 'doi_tuong',
    'so_thang_hoat_dong_toi_thieu', 'co_so_lai_suat',
    'lai_suat_thang_cong_khai', 'url_tham_chieu', 'ghi_chu_nguon', 'bieu_phi',
)

NULLABLE_SECTION_INT_COLS = {
    'nam_thanh_lap', 'so_nam_hoat_dong', 'so_thang_hoat_dong', 'so_nhan_su',
    'co_hoa_don_dien_tu', 'doanh_thu_12_thang_vnd', 'chi_phi_van_hanh_thang_vnd',
    'ngan_sach_doanh_thu_thang_vnd', 'tien_kha_dung_vnd', 'so_du_so_sach_vnd',
    'so_ngay_co_the_tu_xoay', 'nhom_no_cic', 'no_qua_han', 'du_no_hien_huu_vnd',
    'han_muc_tong_vnd', 'han_muc_chua_dung_vnd', 'gia_tri_tsbd_vnd',
    'cong_no_xac_nhan_vnd', 'doanh_thu_san_cho_ve_vnd', 'chi_phi_don_hang_vnd',
    'chung_tu_xuat_vnd', 'co_chuong_trinh_chuoi', 'co_bo_chung_tu_xuat',
}

NON_NULL_INT_COLS = {
    'tuan', 'so_du_dau_vnd', 'thu_ky_vong_vnd', 'chi_ky_vong_vnd', 'so_du_cuoi_vnd',
    'gia_tri_vnd', 'da_thu_vnd', 'da_tra_vnd', 'con_lai_vnd', 'xac_nhan_cong_no', 'bo_chung_tu_xuat',
    'gia_tri_hop_dong_vnd', 'chi_phi_thuc_hien_vnd', 'da_tam_ung_vnd',
    'la_nguon_tai_tro_don_hang', 'so_ngay_giai_ngan', 'ky_han_toi_da_ngay',
    'han_muc_toi_da_vnd', 'cic_toi_da', 'so_nam_hoat_dong_toi_thieu',
    'doanh_thu_toi_thieu_vnd', 'yeu_cau_chuong_trinh_scf',
    'so_thang_hoat_dong_toi_thieu',
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def hash_password(password: str, salt: str | None = None) -> str:
    salt_hex = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt_hex.encode('utf-8'), 120_000)
    return f'pbkdf2_sha256${salt_hex}${dk.hex()}'


def verify_password(password: str, stored_hash: str) -> bool:
    parts = stored_hash.split('$')
    if len(parts) != 3 or parts[0] != 'pbkdf2_sha256':
        return False
    candidate = hash_password(password, salt=parts[1])
    return hmac.compare_digest(candidate, stored_hash)


@contextmanager
def connect(db_path: Path | str = DEFAULT_DB_PATH):
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys = ON;')
        yield conn
    finally:
        conn.close()


def _read_csv(path: Path) -> list[dict[str, str]]:
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def _coerce_tuple(record: dict[str, Any], cols: tuple[str, ...]) -> tuple[Any, ...]:
    values: list[Any] = []
    for col in cols:
        val = record.get(col, None)
        if col in NULLABLE_SECTION_INT_COLS:
            if val is None or (isinstance(val, str) and val.strip() == ''):
                values.append(None)
            else:
                values.append(int(val))
        elif col in NON_NULL_INT_COLS:
            if val is None or (isinstance(val, str) and val.strip() == ''):
                values.append(0)
            else:
                values.append(int(val))
        else:
            values.append('' if val is None else str(val).strip())
    return tuple(values)


def _insert_sql(table: str, cols: tuple[str, ...], replace: bool = True) -> str:
    verb = 'INSERT OR REPLACE' if replace else 'INSERT'
    placeholders = ', '.join('?' for _ in cols)
    col_list = ', '.join(cols)
    return f'{verb} INTO {table} ({col_list}) VALUES ({placeholders})'


def _upsert_sql(table: str, cols: tuple[str, ...], key: str) -> str:
    """Cập nhật tại chỗ theo khóa. Không dùng INSERT OR REPLACE cho bảng có bảng con: REPLACE xóa dòng cũ
    nên ON DELETE CASCADE xóa luôn dữ liệu của các bảng con (tín dụng, dòng tiền, công nợ, tài khoản...)."""
    placeholders = ', '.join('?' for _ in cols)
    updates = ', '.join(f'{c} = excluded.{c}' for c in cols if c != key)
    return f'INSERT INTO {table} ({", ".join(cols)}) VALUES ({placeholders}) ON CONFLICT({key}) DO UPDATE SET {updates}'


def _to_engine_dict(row: sqlite3.Row | dict[str, Any]) -> dict[str, str]:
    return {k: ('' if v is None else str(v)) for k, v in dict(row).items()}


def _migrate_columns(conn: sqlite3.Connection) -> None:
    """Bổ sung cột mới cho DB SQLite đã tạo từ phiên bản trước mà không làm mất dữ liệu."""
    fin_cols = {r['name'] for r in conn.execute('PRAGMA table_info(sme_financial_assessments)').fetchall()}
    if fin_cols and 'muc_dich_von' not in fin_cols:
        conn.execute("ALTER TABLE sme_financial_assessments ADD COLUMN muc_dich_von TEXT NOT NULL DEFAULT 'inventory'")

    rev_cols = {r['name'] for r in conn.execute('PRAGMA table_info(rm_reviews)').fetchall()}
    if rev_cols:
        additions = (
            ("muc_dich_von", "TEXT NOT NULL DEFAULT ''"),
            ("requested_amount_vnd", "INTEGER DEFAULT NULL"),
            ("requested_note", "TEXT NOT NULL DEFAULT ''"),
            ("requested_at", "TEXT NOT NULL DEFAULT ''"),
            ("return_reason_code", "TEXT NOT NULL DEFAULT ''"),
            ("reject_reason_code", "TEXT NOT NULL DEFAULT ''"),
            ("rm_edits_json", "TEXT NOT NULL DEFAULT ''"),
        )
        for col, ddl in additions:
            if col not in rev_cols:
                conn.execute(f'ALTER TABLE rm_reviews ADD COLUMN {col} {ddl}')


def init_db(db_path: Path | str = DEFAULT_DB_PATH, schema_path: Path | str = SCHEMA_PATH) -> Path:
    """Create all domain tables and indexes if they do not exist."""
    path = Path(db_path)
    schema_sql = Path(schema_path).read_text(encoding='utf-8')
    with connect(path) as conn:
        conn.executescript(schema_sql)
        _migrate_columns(conn)
        _seed_demo_rm(conn)
    return path


DEMO_RM_ACCOUNTS = (
    ('rm01', 'Nguyễn Minh Anh (RM demo)'),
    ('rm02', 'Trần Quốc Bảo (RM demo)'),
)


def _seed_demo_rm(conn: sqlite3.Connection) -> None:
    """Tạo sẵn tài khoản RM demo nếu bảng còn trống (mật khẩu demo123)."""
    if conn.execute('SELECT COUNT(*) FROM rm_accounts').fetchone()[0]:
        return
    now = _now_iso()
    with conn:
        for uname, name in DEMO_RM_ACCOUNTS:
            conn.execute(
                'INSERT INTO rm_accounts (username, password_hash, ho_ten, created_at) VALUES (?, ?, ?, ?)',
                (uname, hash_password(DEMO_DEFAULT_PASSWORD), name, now),
            )


def seed_products_only(
    db_path: Path | str = DEFAULT_DB_PATH,
    data_dir: Path | str = DEFAULT_DATA_DIR,
) -> int:
    """Ensure the 25 standard financing products exist in financing_products."""
    path = init_db(db_path)
    products_csv = Path(data_dir) / 'financing_products.csv'
    if not products_csv.exists():
        return 0
    products = _read_csv(products_csv)
    with connect(path) as conn:
        with conn:
            conn.executemany(
                _insert_sql('financing_products', PRODUCT_COLS),
                [_coerce_tuple(r, PRODUCT_COLS) for r in products],
            )
    return len(products)


def seed_from_csv(
    db_path: Path | str = DEFAULT_DB_PATH,
    data_dir: Path | str = DEFAULT_DATA_DIR,
    reset: bool = True,
    create_demo_accounts: bool = True,
) -> dict[str, int]:
    """Populate tables from data/*.csv and create demo login accounts for sample SMEs."""
    path = Path(db_path)
    if reset and path.exists():
        with connect(path) as conn:
            with conn:
                conn.execute('PRAGMA foreign_keys = OFF;')
                for tbl in (
                    'sme_session_events',
                    'rm_reviews',
                    'rm_sessions',
                    'rm_accounts',
                    'sme_consents',
                    'sme_sessions',
                    'sme_accounts',
                    'case_analysis_runs',
                    'credit_file_items',
                    'sales_orders',
                    'accounts_payable',
                    'accounts_receivable',
                    'weekly_cashflow_forecasts',
                    'sme_credit_collateral',
                    'sme_financial_assessments',
                    'sme_profiles',
                    'financing_products',
                ):
                    conn.execute(f'DROP TABLE IF EXISTS {tbl}')
                conn.execute('PRAGMA foreign_keys = ON;')

    init_db(path)
    d = Path(data_dir)
    cases = _read_csv(d / 'working_capital_cases.csv')
    products = _read_csv(d / 'financing_products.csv')
    weekly = _read_csv(d / 'weekly_cashflow_forecast.csv')
    ar = _read_csv(d / 'accounts_receivable.csv')
    ap_path = d / 'accounts_payable.csv'
    ap = _read_csv(ap_path) if ap_path.exists() else []
    orders = _read_csv(d / 'sales_orders.csv')
    docs = _read_csv(d / 'credit_file_items.csv')
    now = _now_iso()

    with connect(path) as conn:
        with conn:
            conn.executemany(
                _insert_sql('financing_products', PRODUCT_COLS),
                [_coerce_tuple(r, PRODUCT_COLS) for r in products],
            )
            conn.executemany(
                _insert_sql('sme_profiles', (*PROFILE_COLS, 'updated_at')),
                [(*_coerce_tuple(r, PROFILE_COLS), now) for r in cases],
            )
            conn.executemany(
                _insert_sql('sme_financial_assessments', (*ASSESSMENT_COLS, 'updated_at')),
                [(*_coerce_tuple(r, ASSESSMENT_COLS), now) for r in cases],
            )
            conn.executemany(
                _insert_sql('sme_credit_collateral', (*CREDIT_COLLATERAL_COLS, 'updated_at')),
                [(*_coerce_tuple(r, CREDIT_COLLATERAL_COLS), now) for r in cases],
            )
            conn.executemany(
                _insert_sql('weekly_cashflow_forecasts', WEEKLY_COLS),
                [_coerce_tuple(r, WEEKLY_COLS) for r in weekly],
            )
            conn.executemany(
                _insert_sql('accounts_receivable', AR_COLS),
                [_coerce_tuple(r, AR_COLS) for r in ar],
            )
            if ap:
                conn.executemany(
                    _insert_sql('accounts_payable', AP_COLS),
                    [_coerce_tuple(r, AP_COLS) for r in ap],
                )
            conn.executemany(
                _insert_sql('sales_orders', ORDER_COLS),
                [_coerce_tuple(r, ORDER_COLS) for r in orders],
            )
            conn.executemany(
                _insert_sql('credit_file_items', DOC_COLS),
                [_coerce_tuple(r, DOC_COLS) for r in docs],
            )

            if create_demo_accounts:
                demo_pw_hash = hash_password(DEMO_DEFAULT_PASSWORD)
                existing_ids = {r['sme_id'] for r in cases}
                for demo_id in DEMO_SME_IDS:
                    if demo_id in existing_ids:
                        conn.execute(
                            """
                            INSERT OR REPLACE INTO sme_accounts
                            (username, password_hash, sme_id, is_demo, created_at, last_login_at)
                            VALUES (?, ?, ?, 1, ?, '')
                            """,
                            (demo_id.lower(), demo_pw_hash, demo_id, now),
                        )

    return get_table_counts(path)


def get_table_counts(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, int]:
    tables = (
        'sme_profiles',
        'sme_accounts',
        'sme_sessions',
        'sme_financial_assessments',
        'sme_credit_collateral',
        'weekly_cashflow_forecasts',
        'accounts_receivable',
        'accounts_payable',
        'sales_orders',
        'credit_file_items',
        'financing_products',
        'case_analysis_runs',
    )
    with connect(db_path) as conn:
        return {
            t: conn.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]
            for t in tables
        }


def ensure_ready_db(
    db_path: Path | str = DEFAULT_DB_PATH,
    data_dir: Path | str = DEFAULT_DATA_DIR,
    auto_seed: bool = True,
) -> Path:
    """Ensure DB exists with full schema; seed products (and initial demo dataset if empty and auto_seed=True)."""
    path = Path(db_path)
    if path.exists():
        with connect(path) as conn:
            has_accounts = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sme_accounts'"
            ).fetchone()
            col_names = {
                r['name'] for r in conn.execute('PRAGMA table_info(sme_profiles)').fetchall()
            }
        if not has_accounts or 'updated_at' not in col_names:
            if auto_seed and Path(data_dir).exists():
                seed_from_csv(path, data_dir=data_dir, reset=True)
                return path
    init_db(path)
    with connect(path) as conn:
        prod_count = conn.execute('SELECT COUNT(*) FROM financing_products').fetchone()[0]
        sme_count = conn.execute('SELECT COUNT(*) FROM sme_profiles').fetchone()[0]
        ap_count = conn.execute('SELECT COUNT(*) FROM accounts_payable').fetchone()[0]
    if prod_count == 0 and Path(data_dir).exists():
        if auto_seed and sme_count == 0:
            seed_from_csv(path, data_dir=data_dir, reset=True)
        else:
            seed_products_only(path, data_dir=data_dir)
    elif auto_seed and sme_count >= 1350 and ap_count == 0:
        ap_csv = Path(data_dir) / 'accounts_payable.csv'
        if ap_csv.exists():
            ap_rows = _read_csv(ap_csv)
            with connect(path) as conn:
                existing_smes = {r['sme_id'] for r in conn.execute('SELECT sme_id FROM sme_profiles').fetchall()}
                valid_ap = [r for r in ap_rows if r.get('sme_id') in existing_smes]
                if valid_ap:
                    with conn:
                        conn.executemany(
                            _insert_sql('accounts_payable', AP_COLS),
                            [_coerce_tuple(r, AP_COLS) for r in valid_ap],
                        )
    if auto_seed:
        with connect(path) as conn:
            existing_smes = {r['sme_id'] for r in conn.execute('SELECT sme_id FROM sme_profiles').fetchall()}
            existing_accs = {r['sme_id'] for r in conn.execute('SELECT sme_id FROM sme_accounts').fetchall()}
            missing_demos = [sid for sid in DEMO_SME_IDS if sid in existing_smes and sid not in existing_accs]
            if missing_demos:
                demo_pw_hash = hash_password(DEMO_DEFAULT_PASSWORD)
                now = _now_iso()
                with conn:
                    for sid in missing_demos:
                        conn.execute(
                            'INSERT OR IGNORE INTO sme_accounts '
                            '(username, password_hash, sme_id, is_demo, created_at, last_login_at) '
                            "VALUES (?, ?, ?, 1, ?, '')",
                            (sid.lower(), demo_pw_hash, sid, now),
                        )
    return path


def save_consent(
    sme_id: str,
    consent_data_sharing: bool,
    consent_cic: bool,
    text_version: str = 'v1',
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Lưu bằng chứng đồng ý của doanh nghiệp (ghi đè bản cũ)."""
    sid = str(sme_id).strip()
    now = _now_iso()
    with connect(db_path) as conn:
        with conn:
            conn.execute(
                'INSERT OR REPLACE INTO sme_consents '
                '(sme_id, consent_data_sharing, consent_cic, text_version, consented_at) VALUES (?, ?, ?, ?, ?)',
                (sid, int(bool(consent_data_sharing)), int(bool(consent_cic)), text_version, now),
            )
        return dict(conn.execute('SELECT * FROM sme_consents WHERE sme_id = ?', (sid,)).fetchone())


def get_consent(sme_id: str, db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any] | None:
    with connect(db_path) as conn:
        row = conn.execute('SELECT * FROM sme_consents WHERE sme_id = ?', (str(sme_id).strip(),)).fetchone()
        return dict(row) if row else None


def revoke_consent(sme_id: str, db_path: Path | str = DEFAULT_DB_PATH) -> None:
    """Thu hồi đồng ý chia sẻ dữ liệu & CIC của doanh nghiệp và ghi nhật ký phiên."""
    sid = str(sme_id).strip()
    with connect(db_path) as conn:
        with conn:
            conn.execute('DELETE FROM sme_consents WHERE sme_id = ?', (sid,))
    append_session_event(sid, 'Doanh nghiệp thu hồi đồng ý và đóng phiên tư vấn', bump_version=True, db_path=db_path)


def append_session_event(
    sme_id: str,
    event_text: str,
    bump_version: bool = False,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Ghi một sự kiện vào nhật ký phiên tư vấn của doanh nghiệp."""
    sid = str(sme_id).strip()
    txt = str(event_text or '').strip()
    if not sid or not txt:
        raise ValueError('Thiếu sme_id hoặc nội dung nhật ký.')
    now = _now_iso()
    with connect(db_path) as conn:
        if not conn.execute('SELECT 1 FROM sme_profiles WHERE sme_id = ?', (sid,)).fetchone():
            return {'sme_id': sid, 'version': 1, 'event': txt, 'at': now}
        last = conn.execute(
            'SELECT version FROM sme_session_events WHERE sme_id = ? ORDER BY event_id DESC LIMIT 1',
            (sid,),
        ).fetchone()
        ver = (int(last['version']) + (1 if bump_version else 0)) if last else 1
        with conn:
            eid = conn.execute(
                'INSERT INTO sme_session_events (sme_id, version, event_text, created_at) VALUES (?, ?, ?, ?)',
                (sid, ver, txt, now),
            ).lastrowid
        return {'event_id': eid, 'sme_id': sid, 'version': ver, 'event': txt, 'at': now}


def list_session_events(
    sme_id: str,
    limit: int = 40,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    sid = str(sme_id).strip()
    with connect(db_path) as conn:
        rows = conn.execute(
            'SELECT event_id, version, event_text, created_at FROM sme_session_events '
            'WHERE sme_id = ? ORDER BY event_id DESC LIMIT ?',
            (sid, int(limit)),
        ).fetchall()
    return [
        {'event_id': r['event_id'], 'version': r['version'], 'event': r['event_text'], 'at': r['created_at']}
        for r in reversed(rows)
    ]


def get_purpose(sme_id: str, db_path: Path | str = DEFAULT_DB_PATH) -> str:
    sid = str(sme_id).strip()
    with connect(db_path) as conn:
        row = conn.execute(
            'SELECT muc_dich_von FROM sme_financial_assessments WHERE sme_id = ? OR case_id = ? LIMIT 1',
            (sid, sid),
        ).fetchone()
    val = str(row['muc_dich_von']).strip() if row and row['muc_dich_von'] else ''
    return val if val in PURPOSE_LABELS else 'inventory'


def update_purpose(sme_id: str, purpose: str, db_path: Path | str = DEFAULT_DB_PATH) -> str:
    sid = str(sme_id).strip()
    p = str(purpose or '').strip()
    if p not in PURPOSE_LABELS:
        raise ValueError(f'Mục đích sử dụng vốn không hợp lệ: {p}')
    now = _now_iso()
    with connect(db_path) as conn:
        if not conn.execute('SELECT 1 FROM sme_profiles WHERE sme_id = ?', (sid,)).fetchone():
            raise KeyError(f'Không tìm thấy doanh nghiệp "{sid}".')
        exists = conn.execute(
            'SELECT 1 FROM sme_financial_assessments WHERE case_id = ?', (sid,)
        ).fetchone()
        with conn:
            if exists:
                conn.execute(
                    'UPDATE sme_financial_assessments SET muc_dich_von = ?, updated_at = ? WHERE case_id = ?',
                    (p, now, sid),
                )
            else:
                conn.execute(
                    'INSERT INTO sme_financial_assessments (case_id, sme_id, muc_dich_von, updated_at) VALUES (?, ?, ?, ?)',
                    (sid, sid, p, now),
                )
    return p


def _next_sme_id(conn: sqlite3.Connection) -> str:
    rows = conn.execute("SELECT sme_id FROM sme_profiles WHERE sme_id LIKE 'SME%'").fetchall()
    max_num = 1350
    for r in rows:
        tail = r['sme_id'][3:]
        if tail.isdigit():
            max_num = max(max_num, int(tail))
    return f'SME{max_num + 1:04d}'


def register_sme_account(
    username: str,
    password: str,
    ten_doanh_nghiep: str,
    loai_hinh: str = '',
    ma_nganh: str = '',
    nganh: str = '',
    ma_so_thue_gia_lap: str = '',
    tinh_thanh: str = '',
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Register a brand-new SME account with an empty profile containing only basic business info."""
    uname = str(username or '').strip().lower()
    pw = str(password or '')
    biz_name = str(ten_doanh_nghiep or '').strip()
    if len(uname) < 3:
        raise ValueError('Tên đăng nhập phải có ít nhất 3 ký tự.')
    if len(pw) < 4:
        raise ValueError('Mật khẩu phải có ít nhất 4 ký tự.')
    if not biz_name:
        raise ValueError('Vui lòng nhập Tên doanh nghiệp.')

    ensure_ready_db(db_path=db_path)
    now = _now_iso()
    resolved_nganh = nganh.strip() or SECTOR_LABELS.get(ma_nganh.strip(), '')

    with connect(db_path) as conn:
        existing = conn.execute('SELECT 1 FROM sme_accounts WHERE username = ?', (uname,)).fetchone()
        if existing:
            raise ValueError(f'Tên đăng nhập "{uname}" đã tồn tại.')

        sme_id = _next_sme_id(conn)
        pw_hash = hash_password(pw)
        token = secrets.token_urlsafe(32)
        expires = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()

        with conn:
            conn.execute(
                """
                INSERT INTO sme_profiles (
                    sme_id, ten_doanh_nghiep, ma_so_thue_gia_lap, loai_hinh,
                    ma_nganh, nganh, tinh_thanh, nam_thanh_lap,
                    so_nam_hoat_dong, so_thang_hoat_dong, so_nhan_su,
                    co_hoa_don_dien_tu, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL, NULL, NULL, NULL, ?)
                """,
                (
                    sme_id,
                    biz_name,
                    ma_so_thue_gia_lap.strip(),
                    loai_hinh.strip(),
                    ma_nganh.strip(),
                    resolved_nganh,
                    tinh_thanh.strip(),
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO sme_accounts (username, password_hash, sme_id, is_demo, created_at, last_login_at)
                VALUES (?, ?, ?, 0, ?, ?)
                """,
                (uname, pw_hash, sme_id, now, now),
            )
            conn.executemany(
                'INSERT INTO credit_file_items (sme_id, ma_ho_so, ten_ho_so, trang_thai) VALUES (?, ?, ?, ?)',
                [(sme_id, code, label, 'thieu') for code, label in STANDARD_CREDIT_DOCS],
            )
            conn.execute(
                """
                INSERT INTO sme_sessions (session_token, sme_id, username, created_at, expires_at, is_active)
                VALUES (?, ?, ?, ?, ?, 1)
                """,
                (token, sme_id, uname, now, expires),
            )

    return {
        'sme_id': sme_id,
        'username': uname,
        'ten_doanh_nghiep': biz_name,
        'session_token': token,
        'expires_at': expires,
        'is_new_empty_profile': True,
    }


def login_sme_account(
    username: str,
    password: str,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Authenticate an SME account (username or demo sme_id) and create an active session."""
    uname = str(username or '').strip().lower()
    pw = str(password or '')
    if not uname or not pw:
        raise ValueError('Vui lòng nhập tên đăng nhập và mật khẩu.')

    ensure_ready_db(db_path=db_path)
    now = _now_iso()

    with connect(db_path) as conn:
        acc = conn.execute(
            'SELECT * FROM sme_accounts WHERE lower(username) = ? OR lower(sme_id) = ?',
            (uname, uname),
        ).fetchone()
        if not acc or not verify_password(pw, acc['password_hash']):
            raise PermissionError('Sai tên đăng nhập hoặc mật khẩu.')

        sme_id = acc['sme_id']
        prof = conn.execute('SELECT ten_doanh_nghiep FROM sme_profiles WHERE sme_id = ?', (sme_id,)).fetchone()
        token = secrets.token_urlsafe(32)
        expires = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()

        with conn:
            conn.execute('UPDATE sme_accounts SET last_login_at = ? WHERE account_id = ?', (now, acc['account_id']))
            conn.execute(
                """
                INSERT INTO sme_sessions (session_token, sme_id, username, created_at, expires_at, is_active)
                VALUES (?, ?, ?, ?, ?, 1)
                """,
                (token, sme_id, acc['username'], now, expires),
            )

    return {
        'sme_id': sme_id,
        'username': acc['username'],
        'ten_doanh_nghiep': prof['ten_doanh_nghiep'] if prof else sme_id,
        'is_demo': int(acc['is_demo']),
        'session_token': token,
        'expires_at': expires,
    }


def verify_session(
    session_token: str,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Validate an active session token and return the authenticated SME identity."""
    tok = str(session_token or '').strip()
    if not tok:
        raise PermissionError('Chưa đăng nhập (thiếu session token).')
    now = _now_iso()
    with connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT s.session_token, s.sme_id, s.username, s.created_at, s.expires_at, p.ten_doanh_nghiep
            FROM sme_sessions s
            JOIN sme_profiles p ON p.sme_id = s.sme_id
            WHERE s.session_token = ? AND s.is_active = 1 AND s.expires_at > ?
            """,
            (tok, now),
        ).fetchone()
    if not row:
        raise PermissionError('Phiên đăng nhập không hợp lệ hoặc đã hết hạn. Vui lòng đăng nhập lại.')
    return dict(row)


def get_active_sessions(
    sme_id: str | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    """Return currently active login sessions (optionally filtered by sme_id) for conversational Agent verification."""
    ensure_ready_db(db_path=db_path)
    now = _now_iso()
    sql = """
        SELECT s.session_token, s.sme_id, s.username, s.created_at, s.expires_at, p.ten_doanh_nghiep
        FROM sme_sessions s
        JOIN sme_profiles p ON p.sme_id = s.sme_id
        WHERE s.is_active = 1 AND s.expires_at > ?
    """
    params: list[Any] = [now]
    if sme_id:
        sql += ' AND s.sme_id = ?'
        params.append(str(sme_id).strip())
    sql += ' ORDER BY s.created_at DESC'
    with connect(db_path) as conn:
        return [dict(r) for r in conn.execute(sql, tuple(params)).fetchall()]


def logout_session(
    session_token: str | None = None,
    sme_id: str | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> int:
    """Deactivate a specific session token or all sessions of an sme_id."""
    with connect(db_path) as conn:
        with conn:
            if session_token:
                cur = conn.execute(
                    'UPDATE sme_sessions SET is_active = 0 WHERE session_token = ?',
                    (session_token,),
                )
                return cur.rowcount
            if sme_id:
                cur = conn.execute(
                    'UPDATE sme_sessions SET is_active = 0 WHERE sme_id = ?',
                    (sme_id,),
                )
                return cur.rowcount
    return 0


def login_rm_account(
    username: str,
    password: str,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Đăng nhập tài khoản RM và tạo phiên. Raise PermissionError nếu sai thông tin."""
    uname = str(username or '').strip().lower()
    pw = str(password or '')
    if not uname or not pw:
        raise ValueError('Vui lòng nhập tên đăng nhập và mật khẩu.')
    now = _now_iso()
    with connect(db_path) as conn:
        acc = conn.execute('SELECT * FROM rm_accounts WHERE lower(username) = ?', (uname,)).fetchone()
        if not acc or not verify_password(pw, acc['password_hash']):
            raise PermissionError('Sai tên đăng nhập hoặc mật khẩu.')
        token = secrets.token_urlsafe(32)
        expires = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        with conn:
            conn.execute(
                'INSERT INTO rm_sessions (session_token, rm_id, username, created_at, expires_at, is_active) '
                'VALUES (?, ?, ?, ?, ?, 1)',
                (token, acc['rm_id'], acc['username'], now, expires),
            )
    return {
        'role': 'rm',
        'rm_id': acc['rm_id'],
        'username': acc['username'],
        'ho_ten': acc['ho_ten'],
        'session_token': token,
        'expires_at': expires,
    }


def verify_rm_session(session_token: str, db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any]:
    tok = str(session_token or '').strip()
    if not tok:
        raise PermissionError('Chưa đăng nhập (thiếu session token).')
    with connect(db_path) as conn:
        row = conn.execute(
            'SELECT s.session_token, s.rm_id, s.username, s.expires_at, a.ho_ten '
            'FROM rm_sessions s JOIN rm_accounts a ON a.rm_id = s.rm_id '
            'WHERE s.session_token = ? AND s.is_active = 1 AND s.expires_at > ?',
            (tok, _now_iso()),
        ).fetchone()
    if not row:
        raise PermissionError('Phiên đăng nhập RM không hợp lệ hoặc đã hết hạn. Vui lòng đăng nhập lại.')
    return dict(row)


def logout_rm_session(session_token: str, db_path: Path | str = DEFAULT_DB_PATH) -> int:
    with connect(db_path) as conn:
        with conn:
            return conn.execute(
                'UPDATE rm_sessions SET is_active = 0 WHERE session_token = ?', (session_token,)
            ).rowcount


REVIEW_PENDING = 'cho_rm_duyet'
REVIEW_DECISIONS = {
    'duyet': 'rm_da_duyet',
    'tu_choi': 'rm_tu_choi',
    'bo_sung': 'can_bo_sung_ho_so',
}


def _review_to_dict(row: sqlite3.Row, with_snapshot: bool = True) -> dict[str, Any]:
    out = dict(row)
    snap = json.loads(out.pop('snapshot_json'))
    edits_raw = out.pop('rm_edits_json', '') or ''
    out['rm_edits'] = json.loads(edits_raw) if edits_raw else None
    if out.get('requested_amount_vnd') is not None:
        out['requested'] = {
            'amount': int(out['requested_amount_vnd']),
            'note': out.get('requested_note') or '',
            'at': out.get('requested_at') or '',
        }
    else:
        out['requested'] = None
    if with_snapshot:
        out['snapshot'] = snap
    return out


def submit_review(
    sme_id: str,
    snapshot: dict[str, Any],
    db_path: Path | str = DEFAULT_DB_PATH,
    purpose: str = '',
) -> dict[str, Any]:
    """Gửi phương án cho RM. Nếu hồ sơ đang chờ duyệt thì cập nhật bản chụp mới, không tạo bản trùng."""
    sid = str(sme_id).strip()
    now = _now_iso()
    eff_purpose = purpose if purpose in PURPOSE_LABELS else get_purpose(sid, db_path=db_path)
    snapshot = {**snapshot, 'purpose': eff_purpose, 'purpose_label': PURPOSE_LABELS.get(eff_purpose, '')}
    payload = json.dumps(snapshot, ensure_ascii=False)
    with connect(db_path) as conn:
        with conn:
            last = conn.execute(
                'SELECT review_id, status FROM rm_reviews WHERE sme_id = ? ORDER BY review_id DESC LIMIT 1',
                (sid,),
            ).fetchone()
            if last and last['status'] == REVIEW_PENDING:
                rid = last['review_id']
                conn.execute(
                    'UPDATE rm_reviews SET snapshot_json = ?, submitted_at = ?, muc_dich_von = ?, '
                    "requested_amount_vnd = NULL, requested_note = '', requested_at = '' WHERE review_id = ?",
                    (payload, now, eff_purpose, rid),
                )
            else:
                rid = conn.execute(
                    'INSERT INTO rm_reviews (sme_id, status, snapshot_json, submitted_at, muc_dich_von) '
                    'VALUES (?, ?, ?, ?, ?)',
                    (sid, REVIEW_PENDING, payload, now, eff_purpose),
                ).lastrowid
        return _review_to_dict(conn.execute('SELECT * FROM rm_reviews WHERE review_id = ?', (rid,)).fetchone())


def request_review_amount(
    sme_id: str,
    amount_vnd: int,
    note: str,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Doanh nghiệp đề nghị số tiền vay thấp hơn nhu cầu tính từ dự báo trong lúc chờ RM duyệt."""
    sid = str(sme_id).strip()
    clean_note = str(note or '').strip()
    if not clean_note:
        raise ValueError('Vui lòng nhập lý do điều chỉnh số tiền đề nghị.')
    if len(clean_note) > 300:
        raise ValueError('Lý do điều chỉnh tối đa 300 ký tự.')
    amt = int(amount_vnd)
    now = _now_iso()
    with connect(db_path) as conn:
        row = conn.execute(
            'SELECT * FROM rm_reviews WHERE sme_id = ? ORDER BY review_id DESC LIMIT 1',
            (sid,),
        ).fetchone()
        if not row or row['status'] != REVIEW_PENDING:
            raise ValueError('Chỉ điều chỉnh được số tiền đề nghị khi hồ sơ đang chờ chuyên viên duyệt.')
        snap = json.loads(row['snapshot_json'])
        need = int(snap.get('nhu_cau_von_vnd') or 0)
        if need <= 0 or not (0 < amt <= need):
            raise ValueError(f'Số tiền đề nghị phải lớn hơn 0 và không vượt nhu cầu {need:,} đồng.'.replace(',', '.'))
        with conn:
            conn.execute(
                'UPDATE rm_reviews SET requested_amount_vnd = ?, requested_note = ?, requested_at = ? '
                'WHERE review_id = ?',
                (amt, clean_note, now, row['review_id']),
            )
        updated = _review_to_dict(
            conn.execute('SELECT * FROM rm_reviews WHERE review_id = ?', (row['review_id'],)).fetchone()
        )
    append_session_event(
        sid,
        f'Doanh nghiệp đề nghị số tiền {amt:,} ₫. Lý do: {clean_note}'.replace(',', '.'),
        bump_version=False,
        db_path=db_path,
    )
    return updated


def get_latest_review(sme_id: str, db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any] | None:
    with connect(db_path) as conn:
        row = conn.execute(
            'SELECT * FROM rm_reviews WHERE sme_id = ? ORDER BY review_id DESC LIMIT 1', (str(sme_id).strip(),)
        ).fetchone()
        return _review_to_dict(row) if row else None


def list_reviews(status: str | None = None, db_path: Path | str = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """Danh sách hồ sơ cho RM (chỉ bản mới nhất của mỗi doanh nghiệp), mới gửi xếp trước."""
    sql = (
        'SELECT r.*, p.ten_doanh_nghiep FROM rm_reviews r '
        'JOIN sme_profiles p ON p.sme_id = r.sme_id '
        'WHERE r.review_id = (SELECT MAX(review_id) FROM rm_reviews WHERE sme_id = r.sme_id)'
    )
    params: list[Any] = []
    if status:
        sql += ' AND r.status = ?'
        params.append(status)
    sql += ' ORDER BY (r.status = ?) DESC, r.submitted_at DESC'
    params.append(REVIEW_PENDING)
    with connect(db_path) as conn:
        out = []
        for row in conn.execute(sql, params).fetchall():
            d = _review_to_dict(row)
            snap = d.pop('snapshot')
            top = (snap.get('ranking') or [{}])[0]
            d['tom_tat'] = {
                'ket_luan_an_toan': snap.get('ket_luan_an_toan'),
                'goi_hang_1': top.get('ma_san_pham', ''),
                'nhu_cau_von_vnd': snap.get('nhu_cau_von_vnd'),
            }
            out.append(d)
        return out


def decide_review(
    review_id: int,
    rm_username: str,
    rm_ho_ten: str,
    decision: str,
    ghi_chu_gui_sme: str = '',
    ghi_chu_noi_bo: str = '',
    db_path: Path | str = DEFAULT_DB_PATH,
    expected_submitted_at: str | None = None,
    return_reason_code: str = '',
    reject_reason_code: str = '',
    rm_edits: dict[str, Any] | None = None,
    updated_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """RM duyệt / từ chối / yêu cầu bổ sung. Từ chối và yêu cầu bổ sung bắt buộc có lý do gửi doanh nghiệp."""
    if decision not in REVIEW_DECISIONS:
        raise ValueError('Quyết định không hợp lệ.')
    note_sme = str(ghi_chu_gui_sme or '').strip()
    note_internal = str(ghi_chu_noi_bo or '').strip()
    ret_code = str(return_reason_code or '').strip()
    rej_code = str(reject_reason_code or '').strip()
    if decision == 'bo_sung' and ret_code and not note_sme:
        note_sme = RETURN_REASONS.get(ret_code, '')
    if len(note_sme) > 2000 or len(note_internal) > 2000:
        raise ValueError('Ghi chú tối đa 2000 ký tự.')
    if decision in ('tu_choi', 'bo_sung') and len(note_sme) < 5:
        raise ValueError('Vui lòng nhập lý do gửi doanh nghiệp (tối thiểu 5 ký tự).')
    edits_json = json.dumps(rm_edits, ensure_ascii=False) if rm_edits else ''
    with connect(db_path) as conn:
        row = conn.execute('SELECT * FROM rm_reviews WHERE review_id = ?', (review_id,)).fetchone()
        if not row:
            raise KeyError('Không tìm thấy hồ sơ cần duyệt.')
        if row['status'] != REVIEW_PENDING:
            raise ValueError('Hồ sơ này đã được xử lý hoặc đã được doanh nghiệp gửi lại bản mới.')
        if expected_submitted_at and row['submitted_at'] != expected_submitted_at:
            raise ValueError('Doanh nghiệp vừa cập nhật phương án. Vui lòng tải lại hồ sơ trước khi quyết định.')
        snap_str = json.dumps(updated_snapshot, ensure_ascii=False) if updated_snapshot else row['snapshot_json']
        with conn:
            conn.execute(
                'UPDATE rm_reviews SET status = ?, decided_at = ?, rm_username = ?, rm_ho_ten = ?, '
                'ghi_chu_gui_sme = ?, ghi_chu_noi_bo = ?, return_reason_code = ?, reject_reason_code = ?, '
                'rm_edits_json = ?, snapshot_json = ? WHERE review_id = ?',
                (
                    REVIEW_DECISIONS[decision],
                    _now_iso(),
                    rm_username,
                    rm_ho_ten,
                    note_sme,
                    note_internal,
                    ret_code,
                    rej_code,
                    edits_json,
                    snap_str,
                    review_id,
                ),
            )
        out = _review_to_dict(conn.execute('SELECT * FROM rm_reviews WHERE review_id = ?', (review_id,)).fetchone())
    sid = out['sme_id']
    if decision == 'duyet':
        msg = (
            f"RM ({rm_ho_ten or rm_username}) duyệt bản đã chỉnh: {'; '.join(rm_edits['changes'])}"
            if rm_edits and rm_edits.get('changes')
            else f'RM ({rm_ho_ten or rm_username}) duyệt nguyên bản hệ thống đề xuất'
        )
    elif decision == 'bo_sung':
        msg = f'RM ({rm_ho_ten or rm_username}) trả lại hồ sơ để bổ sung thông tin'
    else:
        msg = f'RM ({rm_ho_ten or rm_username}) từ chối hồ sơ'
    append_session_event(sid, msg, bump_version=True, db_path=db_path)
    return out


def update_sme_profile_section(
    sme_id: str,
    data: dict[str, Any],
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Update basic & legal info in sme_profiles for an existing SME (merging provided fields)."""
    sid = str(sme_id).strip()
    now = _now_iso()
    with connect(db_path) as conn:
        cur = conn.execute('SELECT * FROM sme_profiles WHERE sme_id = ?', (sid,)).fetchone()
        if not cur:
            raise KeyError(f'Không tìm thấy doanh nghiệp "{sid}".')
        merged = dict(cur)
        for k in PROFILE_COLS:
            if k != 'sme_id' and k in data:
                merged[k] = data[k]
        if merged.get('ma_nganh') and not merged.get('nganh'):
            merged['nganh'] = SECTOR_LABELS.get(str(merged['ma_nganh']), '')
        with conn:
            conn.execute(
                _upsert_sql('sme_profiles', (*PROFILE_COLS, 'updated_at'), 'sme_id'),
                (*_coerce_tuple(merged, PROFILE_COLS), now),
            )
        updated = conn.execute('SELECT * FROM sme_profiles WHERE sme_id = ?', (sid,)).fetchone()
        return dict(updated)


def update_financial_assessment_section(
    sme_id: str,
    data: dict[str, Any],
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Create or update sme_financial_assessments for an existing SME."""
    sid = str(sme_id).strip()
    now = _now_iso()
    with connect(db_path) as conn:
        if not conn.execute('SELECT 1 FROM sme_profiles WHERE sme_id = ?', (sid,)).fetchone():
            raise KeyError(f'Không tìm thấy doanh nghiệp "{sid}".')
        cur = conn.execute('SELECT * FROM sme_financial_assessments WHERE case_id = ?', (sid,)).fetchone()
        merged = dict(cur) if cur else {'case_id': sid, 'sme_id': sid}
        for k in ASSESSMENT_COLS:
            if k not in ('case_id', 'sme_id') and k in data:
                merged[k] = data[k]
        if merged.get('tien_kha_dung_vnd') is not None and merged.get('so_du_so_sach_vnd') in (None, ''):
            merged['so_du_so_sach_vnd'] = merged['tien_kha_dung_vnd']
        with conn:
            conn.execute(
                _upsert_sql('sme_financial_assessments', (*ASSESSMENT_COLS, 'updated_at'), 'case_id'),
                (*_coerce_tuple(merged, ASSESSMENT_COLS), now),
            )
        updated = conn.execute('SELECT * FROM sme_financial_assessments WHERE case_id = ?', (sid,)).fetchone()
        return dict(updated)


def update_credit_collateral_section(
    sme_id: str,
    data: dict[str, Any],
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Create or update sme_credit_collateral for an existing SME."""
    sid = str(sme_id).strip()
    now = _now_iso()
    with connect(db_path) as conn:
        if not conn.execute('SELECT 1 FROM sme_profiles WHERE sme_id = ?', (sid,)).fetchone():
            raise KeyError(f'Không tìm thấy doanh nghiệp "{sid}".')
        fin = conn.execute('SELECT 1 FROM sme_financial_assessments WHERE case_id = ?', (sid,)).fetchone()
        cur = conn.execute('SELECT * FROM sme_credit_collateral WHERE case_id = ?', (sid,)).fetchone()
        merged = dict(cur) if cur else {'case_id': sid, 'sme_id': sid}
        for k in CREDIT_COLLATERAL_COLS:
            if k not in ('case_id', 'sme_id') and k in data:
                merged[k] = data[k]
        if str(merged.get('loai_tsbd') or '').strip() == 'khong' and merged.get('gia_tri_tsbd_vnd') in (None, ''):
            merged['gia_tri_tsbd_vnd'] = 0
        with conn:
            if not fin:
                conn.execute(
                    'INSERT INTO sme_financial_assessments (case_id, sme_id, updated_at) VALUES (?, ?, ?)',
                    (sid, sid, now),
                )
            conn.execute(
                _insert_sql('sme_credit_collateral', (*CREDIT_COLLATERAL_COLS, 'updated_at')),
                (*_coerce_tuple(merged, CREDIT_COLLATERAL_COLS), now),
            )
        updated = conn.execute('SELECT * FROM sme_credit_collateral WHERE case_id = ?', (sid,)).fetchone()
        return dict(updated)


def build_weekly_cashflow_rows(
    sme_id: str,
    raw_rows: list[dict[str, Any]],
    ngay_danh_gia: str = '',
    opening_balance_vnd: int = 0,
) -> list[dict[str, Any]]:
    """Normalize weekly cashflow rows, computing week dates, windows, and running balances if omitted."""
    start_anchor = date.fromisoformat(ngay_danh_gia) if ngay_danh_gia else None
    sorted_rows = sorted(raw_rows, key=lambda r: int(r['tuan']))
    bal = int(opening_balance_vnd or 0)
    normalized: list[dict[str, Any]] = []
    for r in sorted_rows:
        wk = int(r['tuan'])
        inflow = int(r.get('thu_ky_vong_vnd') or 0)
        outflow = int(r.get('chi_ky_vong_vnd') or 0)
        if start_anchor:
            w_start = str(start_anchor + timedelta(days=7 * (wk - 1)))
            w_end = str(start_anchor + timedelta(days=7 * (wk - 1) + 6))
        else:
            w_start = str(r.get('ngay_bat_dau') or '')
            w_end = str(r.get('ngay_ket_thuc') or '')
        cua_so = str(r.get('cua_so') or ('13_tuan_dau' if wk <= 13 else 'tuan_14_den_26'))
        end_bal = bal + inflow - outflow
        normalized.append(
            {
                'sme_id': sme_id,
                'tuan': wk,
                'cua_so': cua_so,
                'ngay_bat_dau': w_start,
                'ngay_ket_thuc': w_end,
                'so_du_dau_vnd': bal,
                'thu_ky_vong_vnd': inflow,
                'chi_ky_vong_vnd': outflow,
                'so_du_cuoi_vnd': end_bal,
            }
        )
        bal = end_bal
    return normalized


def update_weekly_cashflow_section(
    sme_id: str,
    rows: list[dict[str, Any]],
    recompute_dates_and_balances: bool = True,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    """Replace weekly cashflow forecast rows for an SME."""
    sid = str(sme_id).strip()
    with connect(db_path) as conn:
        if not conn.execute('SELECT 1 FROM sme_profiles WHERE sme_id = ?', (sid,)).fetchone():
            raise KeyError(f'Không tìm thấy doanh nghiệp "{sid}".')
        fin = conn.execute('SELECT ngay_danh_gia, tien_kha_dung_vnd FROM sme_financial_assessments WHERE case_id = ?', (sid,)).fetchone()
        prepared = rows
        if recompute_dates_and_balances and rows:
            anchor = fin['ngay_danh_gia'] if fin and fin['ngay_danh_gia'] else ''
            opening = int(fin['tien_kha_dung_vnd']) if fin and fin['tien_kha_dung_vnd'] is not None else 0
            needs_dates = any(not r.get('ngay_bat_dau') or not r.get('ngay_ket_thuc') for r in rows)
            prepared = build_weekly_cashflow_rows(
                sid,
                rows,
                ngay_danh_gia=anchor if (anchor and (needs_dates or anchor)) else '',
                opening_balance_vnd=opening,
            )
        else:
            for item in prepared:
                item['sme_id'] = sid

        with conn:
            conn.execute('DELETE FROM weekly_cashflow_forecasts WHERE sme_id = ?', (sid,))
            if prepared:
                conn.executemany(
                    _insert_sql('weekly_cashflow_forecasts', WEEKLY_COLS),
                    [_coerce_tuple(r, WEEKLY_COLS) for r in prepared],
                )
        saved = conn.execute(
            'SELECT * FROM weekly_cashflow_forecasts WHERE sme_id = ? ORDER BY tuan ASC', (sid,)
        ).fetchall()
        return [dict(r) for r in saved]


def update_accounts_receivable_section(
    sme_id: str,
    rows: list[dict[str, Any]],
    replace: bool = True,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    """Replace or upsert accounts receivable invoices for an SME."""
    sid = str(sme_id).strip()
    prepared = []
    for idx, r in enumerate(rows, start=1):
        item = dict(r)
        item['sme_id'] = sid
        if not item.get('invoice_id'):
            item['invoice_id'] = f'AR-{sid}-{idx:04d}'
        prepared.append(item)

    with connect(db_path) as conn:
        if not conn.execute('SELECT 1 FROM sme_profiles WHERE sme_id = ?', (sid,)).fetchone():
            raise KeyError(f'Không tìm thấy doanh nghiệp "{sid}".')
        with conn:
            if replace:
                conn.execute('DELETE FROM accounts_receivable WHERE sme_id = ?', (sid,))
            if prepared:
                conn.executemany(
                    _insert_sql('accounts_receivable', AR_COLS),
                    [_coerce_tuple(r, AR_COLS) for r in prepared],
                )
        saved = conn.execute(
            'SELECT * FROM accounts_receivable WHERE sme_id = ? ORDER BY invoice_id ASC', (sid,)
        ).fetchall()
        return [dict(r) for r in saved]


def update_accounts_payable_section(
    sme_id: str,
    rows: list[dict[str, Any]],
    replace: bool = True,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    """Replace or upsert accounts payable bills for an SME."""
    sid = str(sme_id).strip()
    prepared = []
    for idx, r in enumerate(rows, start=1):
        item = dict(r)
        item['sme_id'] = sid
        if not item.get('bill_id'):
            item['bill_id'] = f'AP-{sid}-{idx:04d}'
        prepared.append(item)

    with connect(db_path) as conn:
        if not conn.execute('SELECT 1 FROM sme_profiles WHERE sme_id = ?', (sid,)).fetchone():
            raise KeyError(f'Không tìm thấy doanh nghiệp "{sid}".')
        with conn:
            if replace:
                conn.execute('DELETE FROM accounts_payable WHERE sme_id = ?', (sid,))
            if prepared:
                conn.executemany(
                    _insert_sql('accounts_payable', AP_COLS),
                    [_coerce_tuple(r, AP_COLS) for r in prepared],
                )
        saved = conn.execute(
            'SELECT * FROM accounts_payable WHERE sme_id = ? ORDER BY bill_id ASC', (sid,)
        ).fetchall()
        return [dict(r) for r in saved]


def update_sales_orders_section(
    sme_id: str,
    rows: list[dict[str, Any]],
    replace: bool = True,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    """Replace or upsert sales orders for an SME."""
    sid = str(sme_id).strip()
    prepared = []
    for idx, r in enumerate(rows, start=1):
        item = dict(r)
        item['sme_id'] = sid
        if not item.get('order_id'):
            item['order_id'] = f'DH-{sid}-{idx:02d}'
        if not item.get('trang_thai'):
            item['trang_thai'] = 'da_ky_chua_giao'
        prepared.append(item)

    with connect(db_path) as conn:
        if not conn.execute('SELECT 1 FROM sme_profiles WHERE sme_id = ?', (sid,)).fetchone():
            raise KeyError(f'Không tìm thấy doanh nghiệp "{sid}".')
        with conn:
            if replace:
                conn.execute('DELETE FROM sales_orders WHERE sme_id = ?', (sid,))
            if prepared:
                conn.executemany(
                    _insert_sql('sales_orders', ORDER_COLS),
                    [_coerce_tuple(r, ORDER_COLS) for r in prepared],
                )
        saved = conn.execute(
            'SELECT * FROM sales_orders WHERE sme_id = ? ORDER BY order_id ASC', (sid,)
        ).fetchall()
        return [dict(r) for r in saved]


def update_credit_files_section(
    sme_id: str,
    items: list[dict[str, Any]],
    db_path: Path | str = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    """Update credit/legal document availability statuses for an SME."""
    sid = str(sme_id).strip()
    label_map = dict(STANDARD_CREDIT_DOCS)
    prepared = []
    for r in items:
        code = str(r['ma_ho_so']).strip()
        prepared.append(
            {
                'sme_id': sid,
                'ma_ho_so': code,
                'ten_ho_so': str(r.get('ten_ho_so') or label_map.get(code, code)),
                'trang_thai': 'co_san' if str(r.get('trang_thai')).strip() == 'co_san' else 'thieu',
            }
        )

    with connect(db_path) as conn:
        if not conn.execute('SELECT 1 FROM sme_profiles WHERE sme_id = ?', (sid,)).fetchone():
            raise KeyError(f'Không tìm thấy doanh nghiệp "{sid}".')
        with conn:
            if prepared:
                conn.executemany(
                    _insert_sql('credit_file_items', DOC_COLS),
                    [_coerce_tuple(r, DOC_COLS) for r in prepared],
                )
        saved = conn.execute(
            'SELECT * FROM credit_file_items WHERE sme_id = ? ORDER BY rowid ASC', (sid,)
        ).fetchall()
        return [dict(r) for r in saved]


def upsert_sme_bundle(
    payload: dict[str, Any],
    db_path: Path | str = DEFAULT_DB_PATH,
) -> str:
    """Insert or update all evaluation records of a single SME across the 7 SME tables."""
    init_db(db_path)
    now = _now_iso()
    if 'case' in payload:
        merged_case = dict(payload['case'])
        has_fin = True
        has_cred = True
    else:
        merged_case = {}
        for section in ('sme_profile', 'financial_assessment', 'credit_collateral'):
            merged_case.update(payload.get(section) or {})
        has_fin = bool(payload.get('financial_assessment'))
        has_cred = bool(payload.get('credit_collateral'))

    sme_id = str(merged_case.get('sme_id') or '').strip()
    if not sme_id:
        raise ValueError('Missing sme_id in SME bundle payload')
    merged_case.setdefault('case_id', sme_id)

    weekly = payload.get('weekly_cashflow') or payload.get('weekly_cashflow_forecasts') or []
    ar = payload.get('accounts_receivable') or []
    ap = payload.get('accounts_payable') or []
    orders = payload.get('sales_orders') or []
    docs = payload.get('credit_file_items') or []

    for child_list in (weekly, ar, ap, orders, docs):
        for item in child_list:
            item.setdefault('sme_id', sme_id)

    with connect(db_path) as conn:
        with conn:
            conn.execute(
                _insert_sql('sme_profiles', (*PROFILE_COLS, 'updated_at')),
                (*_coerce_tuple(merged_case, PROFILE_COLS), now),
            )
            if has_fin or has_cred:
                conn.execute(
                    _insert_sql('sme_financial_assessments', (*ASSESSMENT_COLS, 'updated_at')),
                    (*_coerce_tuple(merged_case, ASSESSMENT_COLS), now),
                )
            if has_cred:
                conn.execute(
                    _insert_sql('sme_credit_collateral', (*CREDIT_COLLATERAL_COLS, 'updated_at')),
                    (*_coerce_tuple(merged_case, CREDIT_COLLATERAL_COLS), now),
                )

            conn.execute('DELETE FROM weekly_cashflow_forecasts WHERE sme_id = ?', (sme_id,))
            conn.execute('DELETE FROM accounts_receivable WHERE sme_id = ?', (sme_id,))
            conn.execute('DELETE FROM accounts_payable WHERE sme_id = ?', (sme_id,))
            conn.execute('DELETE FROM sales_orders WHERE sme_id = ?', (sme_id,))
            conn.execute('DELETE FROM credit_file_items WHERE sme_id = ?', (sme_id,))

            if weekly:
                conn.executemany(
                    _insert_sql('weekly_cashflow_forecasts', WEEKLY_COLS),
                    [_coerce_tuple(r, WEEKLY_COLS) for r in weekly],
                )
            if ar:
                conn.executemany(
                    _insert_sql('accounts_receivable', AR_COLS),
                    [_coerce_tuple(r, AR_COLS) for r in ar],
                )
            if ap:
                conn.executemany(
                    _insert_sql('accounts_payable', AP_COLS),
                    [_coerce_tuple(r, AP_COLS) for r in ap],
                )
            if orders:
                conn.executemany(
                    _insert_sql('sales_orders', ORDER_COLS),
                    [_coerce_tuple(r, ORDER_COLS) for r in orders],
                )
            if docs:
                conn.executemany(
                    _insert_sql('credit_file_items', DOC_COLS),
                    [_coerce_tuple(r, DOC_COLS) for r in docs],
                )

    return sme_id


def load_sme_bundle(
    sme_id: str,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Load all stored records of a single SME by sme_id (supports incomplete/partial profiles)."""
    key = str(sme_id).strip()
    if not key:
        raise ValueError('sme_id must not be empty')

    with connect(db_path) as conn:
        profile_row = conn.execute(
            'SELECT * FROM sme_profiles WHERE sme_id = ?', (key,)
        ).fetchone()
        if not profile_row:
            raise KeyError(f'Không tìm thấy hồ sơ doanh nghiệp "{key}" trong kho lưu trữ ({db_path}).')

        actual_sme_id = profile_row['sme_id']
        assess_row = conn.execute(
            'SELECT * FROM sme_financial_assessments WHERE sme_id = ? OR case_id = ? ORDER BY ngay_danh_gia DESC LIMIT 1',
            (actual_sme_id, actual_sme_id),
        ).fetchone()
        case_id = assess_row['case_id'] if assess_row else actual_sme_id
        credit_row = conn.execute(
            'SELECT * FROM sme_credit_collateral WHERE case_id = ? OR sme_id = ? LIMIT 1',
            (case_id, actual_sme_id),
        ).fetchone()

        weekly_rows = conn.execute(
            'SELECT * FROM weekly_cashflow_forecasts WHERE sme_id = ? ORDER BY tuan ASC',
            (actual_sme_id,),
        ).fetchall()
        ar_rows = conn.execute(
            'SELECT * FROM accounts_receivable WHERE sme_id = ? ORDER BY invoice_id ASC',
            (actual_sme_id,),
        ).fetchall()
        ap_rows = conn.execute(
            'SELECT * FROM accounts_payable WHERE sme_id = ? ORDER BY bill_id ASC',
            (actual_sme_id,),
        ).fetchall()
        order_rows = conn.execute(
            'SELECT * FROM sales_orders WHERE sme_id = ? ORDER BY order_id ASC',
            (actual_sme_id,),
        ).fetchall()
        doc_rows = conn.execute(
            'SELECT * FROM credit_file_items WHERE sme_id = ? ORDER BY rowid ASC',
            (actual_sme_id,),
        ).fetchall()
        product_rows = conn.execute(
            'SELECT * FROM financing_products ORDER BY rowid ASC'
        ).fetchall()

    if not product_rows:
        raise RuntimeError('Bảng financing_products đang trống; cần nạp danh mục sản phẩm trước khi đánh giá.')

    prof_dict = dict(profile_row)
    assess_dict = dict(assess_row) if assess_row else {}
    credit_dict = dict(credit_row) if credit_row else {}

    merged_case: dict[str, Any] = {'case_id': case_id, 'sme_id': actual_sme_id}
    for col in PROFILE_COLS:
        merged_case[col] = prof_dict.get(col)
    for col in ASSESSMENT_COLS:
        if col not in ('case_id', 'sme_id'):
            merged_case[col] = assess_dict.get(col)
    for col in CREDIT_COLLATERAL_COLS:
        if col not in ('case_id', 'sme_id'):
            merged_case[col] = credit_dict.get(col)

    return {
        'sme_id': actual_sme_id,
        'case_id': case_id,
        'tables': {
            'sme_profile': prof_dict,
            'financial_assessment': assess_dict,
            'credit_collateral': credit_dict,
            'weekly_cashflow_forecasts': [dict(r) for r in weekly_rows],
            'accounts_receivable': [dict(r) for r in ar_rows],
            'accounts_payable': [dict(r) for r in ap_rows],
            'sales_orders': [dict(r) for r in order_rows],
            'credit_file_items': [dict(r) for r in doc_rows],
        },
        'raw_merged_case': merged_case,
        'engine_inputs': {
            'case': _to_engine_dict(merged_case),
            'weekly': [_to_engine_dict(r) for r in weekly_rows],
            'accounts_receivable': [_to_engine_dict(r) for r in ar_rows],
            'accounts_payable': [_to_engine_dict(r) for r in ap_rows],
            'sales_orders': [_to_engine_dict(r) for r in order_rows],
            'credit_file_items': [_to_engine_dict(r) for r in doc_rows],
            'products': [_to_engine_dict(r) for r in product_rows],
        },
    }


def load_product(
    ma_san_pham: str,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, str]:
    """Load a single financing product from financing_products by ma_san_pham."""
    pid = str(ma_san_pham).strip()
    if not pid:
        raise ValueError('ma_san_pham must not be empty')
    with connect(db_path) as conn:
        row = conn.execute(
            'SELECT * FROM financing_products WHERE ma_san_pham = ?', (pid,)
        ).fetchone()
    if not row:
        raise KeyError(f'Không tìm thấy sản phẩm "{pid}" trong bảng financing_products.')
    return _to_engine_dict(row)


def load_all_products(db_path: Path | str = DEFAULT_DB_PATH) -> list[dict[str, str]]:
    """Load all financing products from financing_products ordered by catalog order."""
    with connect(db_path) as conn:
        rows = conn.execute('SELECT * FROM financing_products ORDER BY rowid ASC').fetchall()
    if not rows:
        raise RuntimeError('Bảng financing_products đang trống; cần nạp danh mục sản phẩm trước khi đánh giá.')
    return [_to_engine_dict(r) for r in rows]


def list_sme_ids(db_path: Path | str = DEFAULT_DB_PATH, limit: int | None = None) -> list[str]:
    sql = 'SELECT sme_id FROM sme_profiles ORDER BY sme_id ASC'
    params: tuple[Any, ...] = ()
    if limit is not None:
        sql += ' LIMIT ?'
        params = (int(limit),)
    with connect(db_path) as conn:
        return [r['sme_id'] for r in conn.execute(sql, params).fetchall()]


def save_analysis_run(result: dict[str, Any], db_path: Path | str = DEFAULT_DB_PATH) -> int:
    """Persist a single-SME evaluation snapshot into case_analysis_runs and return run_id."""
    rec = result['recommendation_draft']
    analyzed_at = result.get('analyzed_at') or _now_iso()
    payload_json = json.dumps(result, ensure_ascii=False)
    with connect(db_path) as conn:
        with conn:
            cur = conn.execute(
                """
                INSERT INTO case_analysis_runs (
                    case_id, sme_id, analyzed_at, quyet_dinh_so_bo,
                    san_pham_de_xuat, nhu_cau_von_btc_vnd, result_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec['case_id'],
                    result['sme_id'],
                    analyzed_at,
                    rec['quyet_dinh_so_bo'],
                    rec.get('san_pham_de_xuat') or '',
                    int(rec.get('nhu_cau_von_btc_vnd') or 0),
                    payload_json,
                ),
            )
            return int(cur.lastrowid)


def get_analysis_runs(sme_id: str, db_path: Path | str = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    with connect(db_path) as conn:
        rows = conn.execute(
            'SELECT run_id, case_id, sme_id, analyzed_at, quyet_dinh_so_bo, san_pham_de_xuat, nhu_cau_von_btc_vnd FROM case_analysis_runs WHERE sme_id = ? ORDER BY run_id DESC',
            (sme_id,),
        ).fetchall()
        return [dict(r) for r in rows]


VIEW_KINDS = ('xac_nhan_nhu_cau', 'so_tien_mong_muon', 'ngay_can_von', 'uu_tien', 'san_sang_the_chap', 'ghi_chu')


def save_sme_view(
    sme_id: str,
    kind: str,
    value: str,
    source_text: str = '',
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Lưu một quan điểm của doanh nghiệp. Bản hiện hành cùng loại chuyển thành lịch sử (superseded = 1)."""
    if kind not in VIEW_KINDS:
        raise ValueError(f'Loại quan điểm không hợp lệ: {kind}')
    val = str(value).strip()
    if not val:
        raise ValueError('Nội dung quan điểm trống')
    sid = str(sme_id).strip()
    with connect(db_path) as conn:
        with conn:
            conn.execute(
                'UPDATE sme_borrowing_views SET superseded = 1 WHERE sme_id = ? AND kind = ? AND superseded = 0',
                (sid, kind),
            )
            cur = conn.execute(
                'INSERT INTO sme_borrowing_views (sme_id, kind, value, source_text, created_at) VALUES (?, ?, ?, ?, ?)',
                (sid, kind, val[:1000], str(source_text)[:1000], _now_iso()),
            )
        return dict(conn.execute('SELECT * FROM sme_borrowing_views WHERE view_id = ?', (cur.lastrowid,)).fetchone())


def list_sme_views(
    sme_id: str,
    include_history: bool = False,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    sql = 'SELECT * FROM sme_borrowing_views WHERE sme_id = ?'
    if not include_history:
        sql += ' AND superseded = 0'
    with connect(db_path) as conn:
        return [dict(r) for r in conn.execute(sql + ' ORDER BY view_id', (str(sme_id).strip(),)).fetchall()]


def add_sme_chat_message(sme_id: str, role: str, text: str, db_path: Path | str = DEFAULT_DB_PATH) -> None:
    if role not in ('user', 'bot'):
        raise ValueError('role phải là user hoặc bot')
    with connect(db_path) as conn:
        with conn:
            conn.execute(
                'INSERT INTO sme_chat_messages (sme_id, role, text, created_at) VALUES (?, ?, ?, ?)',
                (str(sme_id).strip(), role, str(text)[:4000], _now_iso()),
            )


def list_sme_chat_messages(sme_id: str, limit: int = 40, db_path: Path | str = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    with connect(db_path) as conn:
        rows = conn.execute(
            'SELECT role, text, created_at FROM sme_chat_messages WHERE sme_id = ? ORDER BY message_id DESC LIMIT ?',
            (str(sme_id).strip(), int(limit)),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


_AI_AUDIT_DDL = """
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
"""


def log_ai_audit(
    *,
    role: str,
    component: str,
    status: str,
    sme_id: str | None = None,
    model: str | None = None,
    prompt_version: str | None = None,
    prompt_hash: str | None = None,
    attempts: int = 1,
    latency_ms: int = 0,
    error_summary: str | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> int:
    """Persist structured AI observability record (no raw PII or full user prompts)."""
    with connect(db_path) as conn:
        conn.execute(_AI_AUDIT_DDL)
        with conn:
            cur = conn.execute(
                '''
                INSERT INTO ai_audit_logs
                    (created_at, role, component, sme_id, model, prompt_version, prompt_hash,
                     attempts, status, latency_ms, error_summary)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''',
                (
                    _now_iso(),
                    str(role)[:32],
                    str(component)[:64],
                    str(sme_id).strip()[:64] if sme_id else None,
                    str(model)[:128] if model else None,
                    str(prompt_version)[:32] if prompt_version else None,
                    str(prompt_hash)[:64] if prompt_hash else None,
                    int(attempts),
                    str(status)[:32],
                    max(0, int(latency_ms)),
                    str(error_summary)[:500] if error_summary else None,
                ),
            )
            return int(cur.lastrowid)


def list_ai_audit_logs(
    limit: int = 100,
    component: str | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    with connect(db_path) as conn:
        conn.execute(_AI_AUDIT_DDL)
        if component:
            rows = conn.execute(
                'SELECT * FROM ai_audit_logs WHERE component = ? ORDER BY id DESC LIMIT ?',
                (str(component).strip(), int(limit)),
            ).fetchall()
        else:
            rows = conn.execute(
                'SELECT * FROM ai_audit_logs ORDER BY id DESC LIMIT ?',
                (int(limit),),
            ).fetchall()
    return [dict(r) for r in rows]


_SME_NOTIF_DDL = """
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
"""


def create_sme_notification(
    sme_id: str,
    kind: str,
    title: str,
    message: str = '',
    rm_ho_ten: str = '',
    review_id: int | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Create a persistent applicant-facing notification (never pass internal RM notes)."""
    with connect(db_path) as conn:
        conn.execute(_SME_NOTIF_DDL)
        with conn:
            cur = conn.execute(
                '''
                INSERT INTO sme_notifications
                    (sme_id, review_id, kind, title, message, rm_ho_ten, is_read, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 0, ?)
                ''',
                (
                    str(sme_id).strip(),
                    int(review_id) if review_id is not None else None,
                    str(kind).strip()[:40],
                    str(title).strip()[:200],
                    str(message or '').strip()[:2000],
                    str(rm_ho_ten or '').strip()[:120],
                    _now_iso(),
                ),
            )
            return dict(conn.execute('SELECT * FROM sme_notifications WHERE notification_id = ?', (cur.lastrowid,)).fetchone())


def list_sme_notifications(
    sme_id: str,
    limit: int = 50,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    with connect(db_path) as conn:
        conn.execute(_SME_NOTIF_DDL)
        rows = conn.execute(
            'SELECT * FROM sme_notifications WHERE sme_id = ? ORDER BY notification_id DESC LIMIT ?',
            (str(sme_id).strip(), int(limit)),
        ).fetchall()
    return [dict(r) for r in rows]


def mark_sme_notifications_read(
    sme_id: str,
    notification_id: int | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> int:
    with connect(db_path) as conn:
        conn.execute(_SME_NOTIF_DDL)
        with conn:
            if notification_id is not None:
                cur = conn.execute(
                    'UPDATE sme_notifications SET is_read = 1 WHERE sme_id = ? AND notification_id = ?',
                    (str(sme_id).strip(), int(notification_id)),
                )
            else:
                cur = conn.execute(
                    'UPDATE sme_notifications SET is_read = 1 WHERE sme_id = ? AND is_read = 0',
                    (str(sme_id).strip(),),
                )
            return int(cur.rowcount or 0)


def _cli() -> None:
    parser = argparse.ArgumentParser(description='Quản trị kho lưu trữ SQLite đánh giá vốn lưu động SME.')
    parser.add_argument('--db', default=str(DEFAULT_DB_PATH), help='Đường dẫn file SQLite DB.')
    parser.add_argument('--data-dir', default=str(DEFAULT_DATA_DIR), help='Thư mục chứa 6 file CSV nguồn.')
    parser.add_argument('--init', action='store_true', help='Khởi tạo bảng theo schema.sql.')
    parser.add_argument('--seed', action='store_true', help='Nạp dữ liệu từ thư mục CSV vào các bảng và tạo tài khoản demo.')
    parser.add_argument('--stats', action='store_true', help='Hiển thị số lượng bản ghi của từng bảng.')
    args = parser.parse_args()

    if args.init and not args.seed:
        init_db(args.db)
    if args.seed:
        counts = seed_from_csv(args.db, args.data_dir, reset=True)
        print(json.dumps({'status': 'seeded', 'db': str(args.db), 'table_counts': counts}, ensure_ascii=False, indent=2))
        return
    if args.stats or args.init:
        init_db(args.db)
        counts = get_table_counts(args.db)
        print(json.dumps({'db': str(args.db), 'table_counts': counts}, ensure_ascii=False, indent=2))
        return
    parser.print_help()


if __name__ == '__main__':
    _cli()
