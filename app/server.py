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
from engine import forecast
from evaluate import audit_profile_completeness
from ranking import build_ranking, check_ranking
from review import build_review_snapshot
from risk_appetite import classify_preference, compute_weights, is_urgent_case
from storage.db import (
    DEFAULT_DB_PATH,
    DEMO_DEFAULT_PASSWORD,
    DEMO_RM_ACCOUNTS,
    DEMO_SME_IDS,
    SECTOR_LABELS,
    build_weekly_cashflow_rows,
    decide_review,
    ensure_ready_db,
    get_analysis_runs,
    get_consent,
    get_latest_review,
    list_reviews,
    load_sme_bundle,
    login_rm_account,
    login_sme_account,
    logout_rm_session,
    logout_session,
    register_sme_account,
    save_consent,
    submit_review,
    update_accounts_payable_section,
    update_accounts_receivable_section,
    update_credit_collateral_section,
    update_credit_files_section,
    update_financial_assessment_section,
    update_sales_orders_section,
    update_sme_profile_section,
    update_weekly_cashflow_section,
    verify_rm_session,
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
    delta_risk: int = Field(default=0, ge=-12, le=12)


class RiskAppetiteRequest(BaseModel):
    message: str | None = None
    delta_risk: int | None = Field(default=None, ge=-12, le=12)
    current_delta_risk: int = Field(default=0, ge=-12, le=12)


class DecisionRequest(BaseModel):
    review_id: int
    submitted_at: str = ''
    decision: str
    ghi_chu_gui_sme: str = ''
    ghi_chu_noi_bo: str = ''


class ChatMessage(BaseModel):
    role: str = 'user'
    text: str = ''


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    history: list[ChatMessage] = Field(default_factory=list)


class WhatIfRequest(BaseModel):
    overrides: dict[str, Any] = Field(default_factory=dict)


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


def require_rm(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    token = _extract_token(authorization)
    try:
        return verify_rm_session(token, db_path=get_db_path())
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


def _latest_review_or_404(sme_id: str) -> dict[str, Any]:
    review = get_latest_review(sme_id, db_path=get_db_path())
    if not review:
        raise HTTPException(status_code=404, detail='Doanh nghiệp này chưa gửi phương án để RM xem xét.')
    return review


def _sme_review_view(review: dict[str, Any] | None) -> dict[str, Any]:
    """Phần doanh nghiệp được thấy. Ghi chú nội bộ của RM không bao giờ gửi về SME."""
    if not review:
        return {'status': 'chua_gui'}
    view = {
        'status': review['status'],
        'submitted_at': review['submitted_at'],
        'decided_at': review['decided_at'],
        'rm_ho_ten': review['rm_ho_ten'],
        'ghi_chu_gui_sme': review['ghi_chu_gui_sme'],
    }
    return view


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
        'rm_demo_accounts': [
            {'username': u, 'ho_ten': name, 'password': DEMO_DEFAULT_PASSWORD}
            for u, name in DEMO_RM_ACCOUNTS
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
    """Một màn đăng nhập cho cả hai vai trò: thử tài khoản doanh nghiệp trước, rồi tài khoản RM."""
    db_p = get_db_path()
    try:
        try:
            return {**login_sme_account(req.username, req.password, db_path=db_p), 'role': 'sme'}
        except PermissionError:
            return login_rm_account(req.username, req.password, db_path=db_p)
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post('/api/auth/logout')
def api_logout(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    token = _extract_token(authorization)
    db_p = get_db_path()
    logout_session(session_token=token, db_path=db_p)
    logout_rm_session(token, db_path=db_p)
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


@app.put('/api/me/accounts-payable')
def api_update_ap(
    payload: RowsPayload,
    sess: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db_p = get_db_path()
    try:
        updated = update_accounts_payable_section(
            sess['sme_id'], payload.rows, replace=payload.replace, db_path=db_p
        )
        audit = audit_profile_completeness(load_sme_bundle(sess['sme_id'], db_path=db_p))
        return {'status': 'updated', 'accounts_payable': updated, 'profile_audit': audit}
    except (ValueError, sqlite3.IntegrityError) as exc:
        raise HTTPException(status_code=400, detail=f'Dữ liệu công nợ phải trả không hợp lệ: {exc}') from exc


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


@app.post('/api/me/risk-appetite')
def api_risk_appetite(
    req: RiskAppetiteRequest,
    sess: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    """Phân loại câu tiếng Việt 1-NN TF-IDF hoặc xem trước bộ trọng số theo thanh trượt Δ ∈ [-12, +12]."""
    db_p = get_db_path()
    bundle = load_sme_bundle(sess['sme_id'], db_path=db_p)
    audit = audit_profile_completeness(bundle)
    summary = None
    urgent = False
    if audit['can_run_full_cashflow_analysis']:
        case_for_cf = dict(bundle['engine_inputs']['case'])
        if not str(case_for_cf.get('nhom_no_cic') or '').strip():
            case_for_cf['nhom_no_cic'] = '1'
        if not str(case_for_cf.get('no_qua_han') or '').strip():
            case_for_cf['no_qua_han'] = '0'
        summary, _ = forecast(case_for_cf, bundle['engine_inputs']['weekly'])
        urgent = is_urgent_case(case_for_cf, summary)

    has_msg = bool(req.message and req.message.strip())
    if has_msg and req.delta_risk is not None:
        raise HTTPException(status_code=400, detail='Chỉ gửi một trong hai trường: message hoặc delta_risk.')
    if not has_msg and req.delta_risk is None:
        raise HTTPException(status_code=400, detail='Vui lòng nhập câu ưu tiên hoặc chọn mức Δ.')

    try:
        if has_msg:
            adv = classify_preference(req.message or '', bundle, summary)
            effective_delta = req.current_delta_risk if adv.delta is None else adv.delta
            alloc = compute_weights(urgent, int(effective_delta))
            return {
                'mode': 'chat',
                'advice': adv.to_dict(),
                'risk_appetite': alloc,
                'can_run_full_cashflow_analysis': audit['can_run_full_cashflow_analysis'],
            }
        alloc = compute_weights(urgent, int(req.delta_risk))  # type: ignore[arg-type]
        return {
            'mode': 'manual',
            'advice': None,
            'risk_appetite': alloc,
            'can_run_full_cashflow_analysis': audit['can_run_full_cashflow_analysis'],
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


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
        delta_risk=options.delta_risk,
    )
    verified_ok, checks = verify_case(result)
    if not verified_ok:
        logging.getLogger(__name__).warning('verify_case failed for %s', sess['sme_id'])

    # Chỉ hồ sơ đủ dữ liệu mới gửi RM. Bản gửi gồm các gói vay và thông tin doanh nghiệp, không kèm lời AI giải thích.
    # Doanh nghiệp xem đề xuất tạm thời qua /api/me/ranking, trạng thái duyệt qua /api/me/review.
    review = None
    if result['analysis_mode'] == 'FULL_EVALUATION':
        snapshot = build_review_snapshot(sess['sme_id'], db_path=db_p, delta_risk=options.delta_risk)
        if snapshot:
            review = submit_review(sess['sme_id'], snapshot, db_path=db_p)
    else:
        review = get_latest_review(sess['sme_id'], db_path=db_p)
    cashflow = result.get('cashflow_forecast') or {}
    return {
        'analysis_mode': result['analysis_mode'],
        'risk_appetite': result.get('risk_appetite'),
        'profile_audit': result['profile_audit'],
        'cashflow_forecast': {'summary': cashflow.get('summary')},
        'review': _sme_review_view(review),
    }


@app.get('/api/me/review')
def api_my_review(sess: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    """Trạng thái duyệt của RM cho doanh nghiệp đang đăng nhập (dùng để cập nhật màn hình chờ)."""
    return _sme_review_view(get_latest_review(sess['sme_id'], db_path=get_db_path()))


def _latest_snapshot(sme_id: str) -> dict[str, Any]:
    """Bản chụp phương án gần nhất đã gửi RM. Doanh nghiệp xem được ở mọi trạng thái; trạng thái duyệt đi kèm riêng."""
    review = get_latest_review(sme_id, db_path=get_db_path())
    if not review:
        raise HTTPException(status_code=404, detail='Chưa có đề xuất. Hãy bấm Phân tích hồ sơ trước.')
    return review['snapshot']


@app.get('/api/me/ranking')
def api_ranking(sess: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    """Top 3 phương án gửi RM (bản chụp lúc gửi). Trạng thái duyệt lấy ở /api/me/review."""
    return _latest_snapshot(sess['sme_id'])


_ADVISE_COOLDOWN_SECONDS = 15
_last_advise_at: dict[str, float] = {}


@app.post('/api/me/advise')
def api_advise(sess: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    """AI giải thích phương án đã gửi RM, chỉ để doanh nghiệp xem (không lưu, không gửi RM). Mỗi lần bấm mới gọi AI."""
    sme_id = sess['sme_id']
    snapshot = _latest_snapshot(sme_id)
    now = time.monotonic()
    if now - _last_advise_at.get(sme_id, -1e9) < _ADVISE_COOLDOWN_SECONDS:
        raise HTTPException(status_code=429, detail='Vui lòng chờ vài giây trước khi nhờ AI phân tích lại.')
    _last_advise_at[sme_id] = now
    try:
        from advisor import MissingApiKey, advise  # nạp muộn để app vẫn chạy nếu chưa cài thư viện AI

        return advise(sme_id, db_path=get_db_path(), auto_seed=False, data=snapshot)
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


# ---------------------------------------------------------------- RM

@app.get('/api/rm/me')
def api_rm_me(rm: dict[str, Any] = Depends(require_rm)) -> dict[str, Any]:
    return {'role': 'rm', 'username': rm['username'], 'ho_ten': rm['ho_ten'], 'expires_at': rm['expires_at']}


@app.get('/api/rm/queue')
def api_rm_queue(status: str | None = None, rm: dict[str, Any] = Depends(require_rm)) -> dict[str, Any]:
    valid = {'cho_rm_duyet', 'rm_da_duyet', 'rm_tu_choi', 'can_bo_sung_ho_so'}
    if status and status not in valid:
        raise HTTPException(status_code=400, detail='Trạng thái lọc không hợp lệ.')
    return {'items': list_reviews(status or None, db_path=get_db_path())}


@app.get('/api/rm/cases/{sme_id}')
def api_rm_case(sme_id: str, rm: dict[str, Any] = Depends(require_rm)) -> dict[str, Any]:
    return _latest_review_or_404(sme_id)


@app.post('/api/rm/cases/{sme_id}/decision')
def api_rm_decide(
    sme_id: str,
    req: DecisionRequest,
    rm: dict[str, Any] = Depends(require_rm),
) -> dict[str, Any]:
    latest = _latest_review_or_404(sme_id)
    if latest['review_id'] != req.review_id:
        raise HTTPException(status_code=409, detail='Hồ sơ đã có phiên bản mới hơn. Vui lòng tải lại.')
    try:
        return decide_review(
            req.review_id,
            rm['username'],
            rm['ho_ten'],
            req.decision,
            req.ghi_chu_gui_sme,
            req.ghi_chu_noi_bo,
            db_path=get_db_path(),
            expected_submitted_at=req.submitted_at or None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get('/api/rm/chat/suggestions')
def api_rm_chat_suggestions(rm: dict[str, Any] = Depends(require_rm)) -> dict[str, Any]:
    import rm_faq

    return {'items': rm_faq.suggestions()}


@app.post('/api/rm/cases/{sme_id}/whatif')
def api_rm_whatif(
    sme_id: str,
    req: WhatIfRequest,
    rm: dict[str, Any] = Depends(require_rm),
) -> dict[str, Any]:
    """Tính thử giả định (what-if) bằng engine tất định trên bản sao bộ nhớ, không ghi đè DB."""
    review = _latest_review_or_404(sme_id)
    try:
        import whatif

        return whatif.simulate_whatif(
            sme_id,
            req.overrides,
            base_snapshot=review['snapshot'],
            db_path=get_db_path(),
        )
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post('/api/rm/cases/{sme_id}/chat')
def api_rm_chat(
    sme_id: str,
    req: ChatRequest,
    rm: dict[str, Any] = Depends(require_rm),
) -> dict[str, Any]:
    """Chatbot nghiệp vụ cho RM, hỗ trợ diễn giải bản chụp và tính thử giả định bằng engine tất định."""
    review = _latest_review_or_404(sme_id)
    try:
        import rm_chatbot  # nạp muộn để app vẫn chạy nếu chưa cài thư viện AI

        return rm_chatbot.answer(
            req.message,
            review['snapshot'],
            [m.model_dump() for m in req.history],
            sme_id=sme_id,
            db_path=get_db_path(),
        )
    except Exception:  # lỗi mạng/nhà cung cấp AI; không đưa chi tiết nội bộ ra ngoài
        logging.getLogger(__name__).exception('RM chatbot failed')
        raise HTTPException(status_code=502, detail='Không gọi được dịch vụ AI. Vui lòng thử lại sau.')

STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount('/static', StaticFiles(directory=STATIC_DIR), name='static')


@app.get('/')
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / 'index.html')
