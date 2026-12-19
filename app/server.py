"""FastAPI backend implementing SME login/registration, sectional profile updates, and sme_id analysis."""
from __future__ import annotations

import logging
import os
import sqlite3
import time
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from analyze_case import analyze_sme
from cic_lookup import lookup_cic
from evaluate import audit_profile_completeness
from ranking import build_ranking, check_ranking
from storage.db import (
    DEFAULT_DB_PATH,
    DEMO_DEFAULT_PASSWORD,
    DEMO_SME_IDS,
    SECTOR_LABELS,
    build_weekly_cashflow_rows,
    ensure_ready_db,
    get_analysis_runs,
    get_consent,
    load_sme_bundle,
    login_sme_account,
    logout_session,
    register_sme_account,
    save_consent,
    update_accounts_receivable_section,
    update_credit_collateral_section,
    update_credit_files_section,
    update_financial_assessment_section,
    update_sales_orders_section,
    update_sme_profile_section,
    update_weekly_cashflow_section,
    verify_session,
)
from verify import verify_case

APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / 'static'


def get_db_path() -> Path:
    env_db = os.environ.get('WC_DB_PATH')
    return Path(env_db) if env_db else DEFAULT_DB_PATH


app = FastAPI(
    title='SME Working Capital Portal & Analyzer',
    description='Hệ thống đăng nhập doanh nghiệp, cập nhật hồ sơ theo bảng và phân tích vốn lưu động qua sme_id.',
    version='3.1.0',
)


@app.on_event('startup')
def _on_startup() -> None:
    ensure_ready_db(db_path=get_db_path())


class RegisterRequest(BaseModel):
    username: str
    password: str
    ten_doanh_nghiep: str
    loai_hinh: str = ''
    ma_nganh: str = ''
    ma_so_thue_gia_lap: str = ''
    tinh_thanh: str = ''


class LoginRequest(BaseModel):
    username: str
    password: str


class RowsPayload(BaseModel):
    rows: list[dict[str, Any]] = Field(default_factory=list)
    replace: bool = True


class GenerateWeeklyRequest(BaseModel):
    ngay_danh_gia: str = '2026-12-03'
    tien_kha_dung_vnd: int = 500_000_000
    thu_hang_tuan_vnd: int = 800_000_000
    chi_hang_tuan_vnd: int = 750_000_000
    tuan_chi_dot_bien: list[int] = Field(default_factory=list)
    chi_dot_bien_cong_them_vnd: int = 0


class AnalyzeOptions(BaseModel):
    include_simulations: bool = False
    include_weekly_detail: bool = True
    save_run: bool = True
    consent_data_sharing: bool = False
    consent_cic: bool = False


def _extract_token(authorization: str | None) -> str:
    if not authorization:
        raise HTTPException(status_code=401, detail='Vui lòng đăng nhập để thực hiện thao tác này.')
    parts = authorization.strip().split(' ', 1)
    if len(parts) == 2 and parts[0].lower() == 'bearer':
        return parts[1].strip()
    return authorization.strip()


def require_auth(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    token = _extract_token(authorization)
    try:
        return verify_session(token, db_path=get_db_path())
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


@app.get('/api/meta')
def get_metadata() -> dict[str, Any]:
    return {
        'loai_hinh_options': ['TNHH MTV', 'TNHH', 'DNTN', 'CP', 'Hộ kinh doanh'],
        'pham_vi_options': [
            {'value': 'thi_truong', 'label': 'Toàn thị trường (so sánh đa ngân hàng)'},
            {'value': 'chi_vpbank', 'label': 'Chỉ tư vấn sản phẩm VPBank'},
        ],
        'loai_tsbd_options': [
            {'value': 'khong', 'label': 'Không có tài sản bảo đảm (giá trị = 0)'},
            {'value': 'bat_dong_san', 'label': 'Bất động sản'},
            {'value': 'may_moc', 'label': 'Máy móc thiết bị'},
            {'value': 'so_tiet_kiem', 'label': 'Sổ tiết kiệm / Tiền gửi'},
            {'value': 'hang_ton', 'label': 'Hàng tồn kho luân chuyển'},
            {'value': 'dat_nong_nghiep', 'label': 'Đất nông nghiệp'},
            {'value': 'kho_nong_san', 'label': 'Kho nông sản'},
        ],
        'sectors': [{'value': k, 'label': v} for k, v in SECTOR_LABELS.items()],
        'demo_accounts': [
            {'username': sid.lower(), 'sme_id': sid, 'password': DEMO_DEFAULT_PASSWORD}
            for sid in DEMO_SME_IDS
        ],
    }


@app.post('/api/auth/register')
def api_register(req: RegisterRequest) -> dict[str, Any]:
    try:
        return register_sme_account(
            username=req.username,
            password=req.password,
            ten_doanh_nghiep=req.ten_doanh_nghiep,
            loai_hinh=req.loai_hinh,
            ma_nganh=req.ma_nganh,
            ma_so_thue_gia_lap=req.ma_so_thue_gia_lap,
            tinh_thanh=req.tinh_thanh,
            db_path=get_db_path(),
        )
    except (ValueError, sqlite3.IntegrityError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post('/api/auth/login')
def api_login(req: LoginRequest) -> dict[str, Any]:
    try:
        return login_sme_account(req.username, req.password, db_path=get_db_path())
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post('/api/auth/logout')
def api_logout(sess: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    logout_session(session_token=sess['session_token'], db_path=get_db_path())
    return {'status': 'logged_out'}


@app.get('/api/auth/me')
def api_me(sess: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    bundle = load_sme_bundle(sess['sme_id'], db_path=get_db_path())
    audit = audit_profile_completeness(bundle)
    return {
        'sme_id': sess['sme_id'],
        'username': sess['username'],
        'ten_doanh_nghiep': bundle['tables']['sme_profile']['ten_doanh_nghiep'],
        'expires_at': sess['expires_at'],
        'profile_audit': audit,
    }


@app.get('/api/me/bundle')
def api_get_bundle(sess: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    db_p = get_db_path()
    bundle = load_sme_bundle(sess['sme_id'], db_path=db_p)
    audit = audit_profile_completeness(bundle)
    runs = get_analysis_runs(sess['sme_id'], db_path=db_p)
    tables = bundle['tables']
    consent = get_consent(sess['sme_id'], db_path=db_p)
    if not (consent and consent['consent_cic']) and tables.get('credit_collateral'):
        # Chưa ủy quyền tra cứu CIC: không hiển thị CIC nhập tay/cũ trên UI
        tables['credit_collateral'] = {
            **tables['credit_collateral'], 'nhom_no_cic': None, 'no_qua_han': None,
        }
    return {
        'sme_id': sess['sme_id'],
        'tables': tables,
        'profile_audit': audit,
        'analysis_history': runs,
    }


@app.put('/api/me/profile')
def api_update_profile(
    payload: dict[str, Any],
    sess: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db_p = get_db_path()
    try:
        updated = update_sme_profile_section(sess['sme_id'], payload, db_path=db_p)
        audit = audit_profile_completeness(load_sme_bundle(sess['sme_id'], db_path=db_p))
        return {'status': 'updated', 'sme_profile': updated, 'profile_audit': audit}
    except (ValueError, sqlite3.IntegrityError) as exc:
        raise HTTPException(status_code=400, detail=f'Dữ liệu hồ sơ pháp lý không hợp lệ: {exc}') from exc


@app.put('/api/me/financial')
def api_update_financial(
    payload: dict[str, Any],
    sess: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db_p = get_db_path()
    try:
        if payload.get('ngay_danh_gia'):
            date.fromisoformat(str(payload['ngay_danh_gia']).strip())
        if payload.get('ngay_chi_trong_yeu'):
            date.fromisoformat(str(payload['ngay_chi_trong_yeu']).strip())
        if payload.get('ngay_thu_vu_du_kien'):
            date.fromisoformat(str(payload['ngay_thu_vu_du_kien']).strip())
        updated = update_financial_assessment_section(sess['sme_id'], payload, db_path=db_p)
        audit = audit_profile_completeness(load_sme_bundle(sess['sme_id'], db_path=db_p))
        return {'status': 'updated', 'financial_assessment': updated, 'profile_audit': audit}
    except (ValueError, sqlite3.IntegrityError) as exc:
        raise HTTPException(status_code=400, detail=f'Dữ liệu tài chính không hợp lệ: {exc}') from exc


@app.put('/api/me/credit')
def api_update_credit(
    payload: dict[str, Any],
    sess: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db_p = get_db_path()
    try:
        updated = update_credit_collateral_section(sess['sme_id'], payload, db_path=db_p)
        audit = audit_profile_completeness(load_sme_bundle(sess['sme_id'], db_path=db_p))
        return {'status': 'updated', 'credit_collateral': updated, 'profile_audit': audit}
    except (ValueError, sqlite3.IntegrityError) as exc:
        raise HTTPException(status_code=400, detail=f'Dữ liệu tín dụng/TSBĐ không hợp lệ: {exc}') from exc


@app.post('/api/me/weekly-cashflow/generate')
def api_generate_weekly(
    req: GenerateWeeklyRequest,
    sess: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    try:
        date.fromisoformat(req.ngay_danh_gia)
        spike_set = set(req.tuan_chi_dot_bien)
        raw = [
            {
                'tuan': wk,
                'thu_ky_vong_vnd': req.thu_hang_tuan_vnd,
                'chi_ky_vong_vnd': req.chi_hang_tuan_vnd + (req.chi_dot_bien_cong_them_vnd if wk in spike_set else 0),
            }
            for wk in range(1, 27)
        ]
        rows = build_weekly_cashflow_rows(
            sess['sme_id'],
            raw,
            ngay_danh_gia=req.ngay_danh_gia,
            opening_balance_vnd=req.tien_kha_dung_vnd,
        )
        return {'rows': rows}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.put('/api/me/weekly-cashflow')
def api_update_weekly(
    payload: RowsPayload,
    sess: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db_p = get_db_path()
    try:
        updated = update_weekly_cashflow_section(sess['sme_id'], payload.rows, db_path=db_p)
        audit = audit_profile_completeness(load_sme_bundle(sess['sme_id'], db_path=db_p))
        return {'status': 'updated', 'weekly_cashflow_forecasts': updated, 'profile_audit': audit}
    except (ValueError, sqlite3.IntegrityError) as exc:
        raise HTTPException(status_code=400, detail=f'Dữ liệu dòng tiền 26 tuần không hợp lệ: {exc}') from exc


@app.put('/api/me/accounts-receivable')
def api_update_ar(
    payload: RowsPayload,
    sess: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db_p = get_db_path()
    try:
        updated = update_accounts_receivable_section(
            sess['sme_id'], payload.rows, replace=payload.replace, db_path=db_p
        )
        audit = audit_profile_completeness(load_sme_bundle(sess['sme_id'], db_path=db_p))
        return {'status': 'updated', 'accounts_receivable': updated, 'profile_audit': audit}
    except (ValueError, sqlite3.IntegrityError) as exc:
        raise HTTPException(status_code=400, detail=f'Dữ liệu công nợ phải thu không hợp lệ: {exc}') from exc


@app.put('/api/me/sales-orders')
def api_update_orders(
    payload: RowsPayload,
    sess: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db_p = get_db_path()
    try:
        updated = update_sales_orders_section(
            sess['sme_id'], payload.rows, replace=payload.replace, db_path=db_p
        )
        audit = audit_profile_completeness(load_sme_bundle(sess['sme_id'], db_path=db_p))
        return {'status': 'updated', 'sales_orders': updated, 'profile_audit': audit}
    except (ValueError, sqlite3.IntegrityError) as exc:
        raise HTTPException(status_code=400, detail=f'Dữ liệu đơn hàng không hợp lệ: {exc}') from exc


@app.put('/api/me/credit-files')
def api_update_docs(
    payload: RowsPayload,
    sess: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db_p = get_db_path()
    try:
        updated = update_credit_files_section(sess['sme_id'], payload.rows, db_path=db_p)
        audit = audit_profile_completeness(load_sme_bundle(sess['sme_id'], db_path=db_p))
        return {'status': 'updated', 'credit_file_items': updated, 'profile_audit': audit}
    except (ValueError, sqlite3.IntegrityError) as exc:
        raise HTTPException(status_code=400, detail=f'Dữ liệu giấy tờ hồ sơ không hợp lệ: {exc}') from exc


@app.post('/api/me/analyze')
def api_analyze_me(
    opts: AnalyzeOptions | None = None,
    sess: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    """Call analyze_sme(sme_id) strictly using the logged-in SME's sme_id stored in SQLite."""
    options = opts or AnalyzeOptions()
    db_p = get_db_path()
    if not (options.consent_data_sharing and options.consent_cic):
        raise HTTPException(
            status_code=400,
            detail='Cần đồng ý chia sẻ dữ liệu cho ngân hàng và ủy quyền tra cứu CIC trước khi phân tích.',
        )
    save_consent(sess['sme_id'], True, True, db_path=db_p)
    cic = lookup_cic(sess['sme_id'])  # mock: lấy từ dữ liệu mẫu
    update_credit_collateral_section(
        sess['sme_id'],
        {'nhom_no_cic': cic['nhom_no_cic'], 'no_qua_han': cic['no_qua_han']},
        db_path=db_p,
    )
    result = analyze_sme(
        sme_id=sess['sme_id'],
        db_path=db_p,
        auto_seed=False,
        include_simulations=True,
        include_weekly_detail=True,
        save_run=options.save_run,
    )
    verified_ok, checks = verify_case(result)
    if not options.include_simulations:
        result.pop('post_financing_simulations', None)
    if not options.include_weekly_detail and result['cashflow_forecast'].get('summary') is not None:
        result['cashflow_forecast'] = {'summary': result['cashflow_forecast']['summary']}
    result['verification'] = {
        'all_passed': verified_ok,
        'passed': sum(c['passed'] for c in checks),
        'total': len(checks),
        'checks': checks,
    }
    return result


@app.get('/api/me/ranking')
def api_ranking(sess: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    """Bảng xếp hạng gói vay theo recommendation-logic.md (không dùng AI)."""
    data = build_ranking(sess['sme_id'], db_path=get_db_path(), auto_seed=False)
    data['loi_nhat_quan'] = check_ranking(data)
    return data


_ADVISE_COOLDOWN_SECONDS = 15
_last_advise_at: dict[str, float] = {}


@app.post('/api/me/advise')
def api_advise(sess: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    """AI giải thích bảng xếp hạng. Chỉ dùng sme_id của phiên đăng nhập; mỗi lần bấm mới gọi AI."""
    sme_id = sess['sme_id']
    now = time.monotonic()
    if now - _last_advise_at.get(sme_id, -1e9) < _ADVISE_COOLDOWN_SECONDS:
        raise HTTPException(status_code=429, detail='Vui lòng chờ vài giây trước khi nhờ AI phân tích lại.')
    _last_advise_at[sme_id] = now
    try:
        from advisor import MissingApiKey, advise  # nạp muộn để app vẫn chạy nếu chưa cài thư viện AI

        return advise(sme_id, db_path=get_db_path(), auto_seed=False)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except MissingApiKey as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:  # lỗi mạng/nhà cung cấp AI; không đưa chi tiết nội bộ ra ngoài
        logging.getLogger(__name__).exception('AI advisor failed')
        raise HTTPException(status_code=502, detail='Không gọi được dịch vụ AI. Vui lòng thử lại sau.') from exc


@app.get('/api/me/history')
def api_history(sess: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    return {'sme_id': sess['sme_id'], 'runs': get_analysis_runs(sess['sme_id'], db_path=get_db_path())}


STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount('/static', StaticFiles(directory=STATIC_DIR), name='static')


@app.get('/')
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / 'index.html')
