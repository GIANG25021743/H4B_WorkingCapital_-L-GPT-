"""SQLite storage layer dividing SME evaluation data into normalized domain tables."""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STORAGE_DIR = Path(__file__).resolve().parent
ROOT_DIR = STORAGE_DIR.parent
SCHEMA_PATH = STORAGE_DIR / 'schema.sql'
DEFAULT_DB_PATH = STORAGE_DIR / 'working_capital.db'
DEFAULT_DATA_DIR = ROOT_DIR / 'data'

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

INT_COLS = {
    'nam_thanh_lap', 'so_nam_hoat_dong', 'so_thang_hoat_dong', 'so_nhan_su',
    'co_hoa_don_dien_tu', 'doanh_thu_12_thang_vnd', 'chi_phi_van_hanh_thang_vnd',
    'ngan_sach_doanh_thu_thang_vnd', 'tien_kha_dung_vnd', 'so_du_so_sach_vnd',
    'so_ngay_co_the_tu_xoay', 'nhom_no_cic', 'no_qua_han', 'du_no_hien_huu_vnd',
    'han_muc_tong_vnd', 'han_muc_chua_dung_vnd', 'gia_tri_tsbd_vnd',
    'cong_no_xac_nhan_vnd', 'doanh_thu_san_cho_ve_vnd', 'chi_phi_don_hang_vnd',
    'chung_tu_xuat_vnd', 'co_chuong_trinh_chuoi', 'co_bo_chung_tu_xuat',
    'tuan', 'so_du_dau_vnd', 'thu_ky_vong_vnd', 'chi_ky_vong_vnd', 'so_du_cuoi_vnd',
    'gia_tri_vnd', 'da_thu_vnd', 'con_lai_vnd', 'xac_nhan_cong_no', 'bo_chung_tu_xuat',
    'gia_tri_hop_dong_vnd', 'chi_phi_thuc_hien_vnd', 'da_tam_ung_vnd',
    'la_nguon_tai_tro_don_hang', 'so_ngay_giai_ngan', 'ky_han_toi_da_ngay',
    'han_muc_toi_da_vnd', 'cic_toi_da', 'so_nam_hoat_dong_toi_thieu',
    'doanh_thu_toi_thieu_vnd', 'yeu_cau_chuong_trinh_scf',
    'so_thang_hoat_dong_toi_thieu',
}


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
    values = []
    for col in cols:
        val = record.get(col, '')
        if col in INT_COLS:
            if val is None or val == '':
                values.append(0)
            else:
                values.append(int(val))
        else:
            values.append('' if val is None else str(val))
    return tuple(values)


def _insert_sql(table: str, cols: tuple[str, ...], replace: bool = True) -> str:
    verb = 'INSERT OR REPLACE' if replace else 'INSERT'
    placeholders = ', '.join('?' for _ in cols)
    col_list = ', '.join(cols)
    return f'{verb} INTO {table} ({col_list}) VALUES ({placeholders})'


def _to_engine_dict(row: sqlite3.Row | dict[str, Any]) -> dict[str, str]:
    return {k: ('' if v is None else str(v)) for k, v in dict(row).items()}


def init_db(db_path: Path | str = DEFAULT_DB_PATH, schema_path: Path | str = SCHEMA_PATH) -> Path:
    """Create all domain tables and indexes if they do not exist."""
    path = Path(db_path)
    schema_sql = Path(schema_path).read_text(encoding='utf-8')
    with connect(path) as conn:
        conn.executescript(schema_sql)
    return path


def seed_from_csv(
    db_path: Path | str = DEFAULT_DB_PATH,
    data_dir: Path | str = DEFAULT_DATA_DIR,
    reset: bool = True,
) -> dict[str, int]:
    """Populate the 8 input tables from the 6 standard CSV files in data/."""
    path = init_db(db_path)
    d = Path(data_dir)
    cases = _read_csv(d / 'working_capital_cases.csv')
    products = _read_csv(d / 'financing_products.csv')
    weekly = _read_csv(d / 'weekly_cashflow_forecast.csv')
    ar = _read_csv(d / 'accounts_receivable.csv')
    orders = _read_csv(d / 'sales_orders.csv')
    docs = _read_csv(d / 'credit_file_items.csv')

    with connect(path) as conn:
        with conn:
            if reset:
                for tbl in (
                    'case_analysis_runs',
                    'credit_file_items',
                    'sales_orders',
                    'accounts_receivable',
                    'weekly_cashflow_forecasts',
                    'sme_credit_collateral',
                    'sme_financial_assessments',
                    'sme_profiles',
                    'financing_products',
                ):
                    conn.execute(f'DELETE FROM {tbl}')

            conn.executemany(
                _insert_sql('financing_products', PRODUCT_COLS),
                [_coerce_tuple(r, PRODUCT_COLS) for r in products],
            )
            conn.executemany(
                _insert_sql('sme_profiles', PROFILE_COLS),
                [_coerce_tuple(r, PROFILE_COLS) for r in cases],
            )
            conn.executemany(
                _insert_sql('sme_financial_assessments', ASSESSMENT_COLS),
                [_coerce_tuple(r, ASSESSMENT_COLS) for r in cases],
            )
            conn.executemany(
                _insert_sql('sme_credit_collateral', CREDIT_COLLATERAL_COLS),
                [_coerce_tuple(r, CREDIT_COLLATERAL_COLS) for r in cases],
            )
            conn.executemany(
                _insert_sql('weekly_cashflow_forecasts', WEEKLY_COLS),
                [_coerce_tuple(r, WEEKLY_COLS) for r in weekly],
            )
            conn.executemany(
                _insert_sql('accounts_receivable', AR_COLS),
                [_coerce_tuple(r, AR_COLS) for r in ar],
            )
            conn.executemany(
                _insert_sql('sales_orders', ORDER_COLS),
                [_coerce_tuple(r, ORDER_COLS) for r in orders],
            )
            conn.executemany(
                _insert_sql('credit_file_items', DOC_COLS),
                [_coerce_tuple(r, DOC_COLS) for r in docs],
            )

    return get_table_counts(path)


def get_table_counts(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, int]:
    tables = (
        'sme_profiles',
        'sme_financial_assessments',
        'sme_credit_collateral',
        'weekly_cashflow_forecasts',
        'accounts_receivable',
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
    """Ensure DB exists with schema; auto-seed from data/ CSVs if empty and auto_seed=True."""
    path = Path(db_path)
    init_db(path)
    with connect(path) as conn:
        prod_count = conn.execute('SELECT COUNT(*) FROM financing_products').fetchone()[0]
        sme_count = conn.execute('SELECT COUNT(*) FROM sme_profiles').fetchone()[0]
    if (prod_count == 0 or sme_count == 0) and auto_seed and Path(data_dir).exists():
        seed_from_csv(path, data_dir=data_dir, reset=False)
    return path


def upsert_sme_bundle(
    payload: dict[str, Any],
    db_path: Path | str = DEFAULT_DB_PATH,
) -> str:
    """Insert or update all evaluation records of a single SME across the 7 SME tables.

    Accepts either:
    - Grouped format: keys 'sme_profile', 'financial_assessment', 'credit_collateral',
      'weekly_cashflow', 'accounts_receivable', 'sales_orders', 'credit_file_items'
    - Or flat format: key 'case' (all 40 case fields) plus child lists.
    """
    init_db(db_path)
    if 'case' in payload:
        merged_case = dict(payload['case'])
    else:
        merged_case = {}
        for section in ('sme_profile', 'financial_assessment', 'credit_collateral'):
            merged_case.update(payload.get(section) or {})

    sme_id = str(merged_case.get('sme_id') or '').strip()
    if not sme_id:
        raise ValueError('Missing sme_id in SME bundle payload')
    merged_case.setdefault('case_id', sme_id)

    weekly = payload.get('weekly_cashflow') or payload.get('weekly_cashflow_forecasts') or []
    ar = payload.get('accounts_receivable') or []
    orders = payload.get('sales_orders') or []
    docs = payload.get('credit_file_items') or []

    for child_list in (weekly, ar, orders, docs):
        for item in child_list:
            item.setdefault('sme_id', sme_id)

    with connect(db_path) as conn:
        with conn:
            conn.execute(_insert_sql('sme_profiles', PROFILE_COLS), _coerce_tuple(merged_case, PROFILE_COLS))
            conn.execute(
                _insert_sql('sme_financial_assessments', ASSESSMENT_COLS),
                _coerce_tuple(merged_case, ASSESSMENT_COLS),
            )
            conn.execute(
                _insert_sql('sme_credit_collateral', CREDIT_COLLATERAL_COLS),
                _coerce_tuple(merged_case, CREDIT_COLLATERAL_COLS),
            )

            conn.execute('DELETE FROM weekly_cashflow_forecasts WHERE sme_id = ?', (sme_id,))
            conn.execute('DELETE FROM accounts_receivable WHERE sme_id = ?', (sme_id,))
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
    """Load all stored records of a single SME (by sme_id or case_id) and the product catalog."""
    key = str(sme_id).strip()
    if not key:
        raise ValueError('sme_id must not be empty')

    with connect(db_path) as conn:
        profile_row = conn.execute(
            'SELECT * FROM sme_profiles WHERE sme_id = ?', (key,)
        ).fetchone()
        assess_row = conn.execute(
            'SELECT * FROM sme_financial_assessments WHERE sme_id = ? OR case_id = ? ORDER BY ngay_danh_gia DESC LIMIT 1',
            (key, key),
        ).fetchone()
        if not profile_row or not assess_row:
            raise KeyError(f'Không tìm thấy hồ sơ doanh nghiệp "{key}" trong kho lưu trữ ({db_path}).')

        actual_sme_id = profile_row['sme_id']
        case_id = assess_row['case_id']
        credit_row = conn.execute(
            'SELECT * FROM sme_credit_collateral WHERE case_id = ?', (case_id,)
        ).fetchone()
        if not credit_row:
            raise KeyError(f'Thiếu dữ liệu tín dụng & tài sản bảo đảm cho hồ sơ "{case_id}".')

        weekly_rows = conn.execute(
            'SELECT * FROM weekly_cashflow_forecasts WHERE sme_id = ? ORDER BY tuan ASC',
            (actual_sme_id,),
        ).fetchall()
        ar_rows = conn.execute(
            'SELECT * FROM accounts_receivable WHERE sme_id = ? ORDER BY invoice_id ASC',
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

    merged_case: dict[str, Any] = {}
    merged_case.update(dict(profile_row))
    merged_case.update(dict(assess_row))
    merged_case.update(dict(credit_row))

    return {
        'sme_id': actual_sme_id,
        'case_id': case_id,
        'tables': {
            'sme_profile': dict(profile_row),
            'financial_assessment': dict(assess_row),
            'credit_collateral': dict(credit_row),
            'weekly_cashflow_forecasts': [dict(r) for r in weekly_rows],
            'accounts_receivable': [dict(r) for r in ar_rows],
            'sales_orders': [dict(r) for r in order_rows],
            'credit_file_items': [dict(r) for r in doc_rows],
        },
        'engine_inputs': {
            'case': _to_engine_dict(merged_case),
            'weekly': [_to_engine_dict(r) for r in weekly_rows],
            'accounts_receivable': [_to_engine_dict(r) for r in ar_rows],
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
    analyzed_at = result.get('analyzed_at') or datetime.now(timezone.utc).isoformat()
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
                    rec['san_pham_de_xuat'],
                    int(rec['nhu_cau_von_btc_vnd']),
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


def _cli() -> None:
    parser = argparse.ArgumentParser(description='Quản trị kho lưu trữ SQLite đánh giá vốn lưu động SME.')
    parser.add_argument('--db', default=str(DEFAULT_DB_PATH), help='Đường dẫn file SQLite DB.')
    parser.add_argument('--data-dir', default=str(DEFAULT_DATA_DIR), help='Thư mục chứa 6 file CSV nguồn.')
    parser.add_argument('--init', action='store_true', help='Khởi tạo bảng theo schema.sql.')
    parser.add_argument('--seed', action='store_true', help='Nạp dữ liệu từ thư mục CSV vào các bảng.')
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
