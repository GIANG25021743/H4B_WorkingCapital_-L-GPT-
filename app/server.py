"""FastAPI backend implementing SME login/registration, 4-step advisory flow, cross-audit, and RM review/chatbot."""
from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from analyze_case import analyze_sme
from core.baseline_evaluate import evaluate as baseline_eval
from core.cic_lookup import lookup_cic
from core.engine import eligibility, forecast
from core.evaluate import audit_profile_completeness
from scenarios.review import apply_rm_edits, build_review_snapshot, summarize_position_and_triggers
from core.risk_appetite import classify_preference, compute_weights, is_urgent_case
from storage.db import (
    DEFAULT_DB_PATH,
    DEMO_DEFAULT_PASSWORD,
    DEMO_RM_ACCOUNTS,
    DEMO_SME_IDS,
    PURPOSE_LABELS,
    REJECT_REASONS,
    RETURN_REASONS,
    SECTOR_LABELS,
    append_session_event,
    build_weekly_cashflow_rows,
    decide_review,
    ensure_ready_db,
    get_analysis_runs,
    get_consent,
    add_sme_chat_message,
    create_sme_notification,
    get_latest_review,
    list_sme_notifications,
    mark_sme_notifications_read,
    get_purpose,
    list_reviews,
    list_session_events,
    list_sme_chat_messages,
    load_sme_bundle,
    login_rm_account,
    login_sme_account,
    logout_rm_session,
    logout_session,
    register_sme_account,
    request_review_amount,
    revoke_consent,
    save_consent,
    submit_review,
    update_accounts_payable_section,
    update_accounts_receivable_section,
    update_credit_collateral_section,
    update_credit_files_section,
    update_financial_assessment_section,
    update_purpose,
    update_sales_orders_section,
    update_sme_profile_section,
    update_weekly_cashflow_section,
    verify_rm_session,
    verify_session,
)
from core.verify import build_cross_audit, verify_case

APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / 'static'

# Thông tin mô tả các tình huống mẫu trên màn hình mở hồ sơ (khớp Dòng vốn AI H4B)
SAMPLE_CASE_META: dict[str, dict[str, str]] = {
    'SME0009': {'label': 'Nhập hàng theo đơn', 'scope_tag': 'Thị trường', 'purpose': 'inventory', 'req': 'Đề bài · TH1'},
    'SME1091': {'label': 'Chờ thu công nợ', 'scope_tag': 'VPBank', 'purpose': 'ar', 'req': 'Đề bài · TH2'},
    'SME0007': {'label': 'Áp lực chi phí', 'scope_tag': 'Thị trường', 'purpose': 'payroll', 'req': 'Đề bài · TH3'},
    'SME0157': {'label': 'Nhu cầu theo vụ', 'scope_tag': 'Nông sản', 'purpose': 'inventory', 'req': ''},
    'SME0119': {'label': 'Thiếu mức đệm', 'scope_tag': 'Hồ sơ mẫu', 'purpose': 'other', 'req': ''},
    'SME0131': {'label': 'Không cần vốn', 'scope_tag': 'Hồ sơ mẫu', 'purpose': 'other', 'req': ''},
    'SME0193': {'label': 'Nợ quá hạn', 'scope_tag': 'Hồ sơ mẫu', 'purpose': 'supplier', 'req': ''},
    'SME1301': {'label': 'Hộ kinh doanh', 'scope_tag': 'Hồ sơ mẫu', 'purpose': 'inventory', 'req': ''},
    'SME0663': {'label': 'Hồ sơ demo SME0663', 'scope_tag': 'Demo', 'purpose': 'inventory', 'req': 'Demo'},
}


def get_db_path() -> Path:
    env_db = os.environ.get('WC_DB_PATH')
    return Path(env_db) if env_db else DEFAULT_DB_PATH


@asynccontextmanager
async def _lifespan(_: FastAPI):
    ensure_ready_db(db_path=get_db_path())
    import chat.semantic_router as semantic_router

    if semantic_router.enabled():  # nạp mô hình ở luồng nền để câu hỏi đầu tiên không phải chờ
        threading.Thread(target=semantic_router.warmup, name='semantic-warmup', daemon=True).start()
    yield


app = FastAPI(
    title='Dòng vốn AI · H4B Working Capital Portal & Analyzer',
    description='Hệ thống tư vấn vốn lưu động đa tác nhân cho SME và cổng rà soát chuyên viên RM.',
    version='3.2.0',
    lifespan=_lifespan,
)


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


class CashflowPreviewRequest(BaseModel):
    consent_data_sharing: bool = False
    consent_cic: bool = False
    purpose: str = 'inventory'


class PurposeRequest(BaseModel):
    purpose: str


class SessionEventRequest(BaseModel):
    event: str = Field(min_length=1, max_length=300)
    bump_version: bool = False


class RequestAmountPayload(BaseModel):
    amount_vnd: int
    note: str = Field(min_length=1, max_length=300)


class AnalyzeOptions(BaseModel):
    include_simulations: bool = False
    include_weekly_detail: bool = True
    save_run: bool = True
    consent_data_sharing: bool = False
    consent_cic: bool = False
    delta_risk: int = Field(default=0, ge=-12, le=12)
    purpose: str | None = None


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
    return_reason_code: str = ''
    reject_reason_code: str = ''
    edit: dict[str, Any] | None = None


class NotificationReadRequest(BaseModel):
    notification_id: int | None = None


class AuditReplayRequest(BaseModel):
    error: str


class ChatMessage(BaseModel):
    role: str = 'user'
    text: str = ''


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    history: list[ChatMessage] = Field(default_factory=list)


class SmeChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    pending: str = Field(default='', max_length=20)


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


def _public_rm_edits(rm_edits: dict[str, Any] | None) -> dict[str, Any] | None:
    """Ẩn lý do chỉnh sửa nội bộ (`why`) khi gửi về phía doanh nghiệp."""
    if not rm_edits:
        return None
    return {k: v for k, v in rm_edits.items() if k != 'why'}


def _sme_review_view(review: dict[str, Any] | None) -> dict[str, Any]:
    """Phần doanh nghiệp được thấy. Ghi chú nội bộ và lý do chỉnh sửa nội bộ của RM không bao giờ gửi về SME."""
    if not review:
        return {'status': 'chua_gui'}
    return {
        'review_id': review.get('review_id'),
        'status': review['status'],
        'submitted_at': review['submitted_at'],
        'decided_at': review['decided_at'],
        'rm_ho_ten': review['rm_ho_ten'],
        'ghi_chu_gui_sme': review['ghi_chu_gui_sme'],
        'muc_dich_von': review.get('muc_dich_von') or '',
        'requested': review.get('requested'),
        'return_reason_code': review.get('return_reason_code') or '',
        'reject_reason_code': review.get('reject_reason_code') or '',
        'reject_reason_label': REJECT_REASONS.get(review.get('reject_reason_code') or '', ''),
        'return_reason_label': RETURN_REASONS.get(review.get('return_reason_code') or '', ''),
        'rm_edits': _public_rm_edits(review.get('rm_edits')),
    }


def _build_anonymous_choice_preview(
    bundle: dict[str, Any],
    summary: dict[str, Any] | None,
    delta_risk: int,
) -> dict[str, Any] | None:
    """Thống kê ẩn danh cho Bước 2 (Trọng số): không lộ mã sản phẩm hay tên ngân hàng trước khi xác nhận."""
    if not summary:
        return None
    inp = bundle['engine_inputs']
    c = dict(inp['case'])
    if not str(c.get('nhom_no_cic') or '').strip():
        c['nhom_no_cic'] = '1'
    if not str(c.get('no_qua_han') or '').strip():
        c['no_qua_han'] = '0'
    w = inp['weekly']
    docs = inp['credit_file_items']
    missing_docs = sum(1 for d in docs if d.get('trang_thai') == 'thieu')
    total_docs = len(docs)

    as_of = str(c.get('ngay_danh_gia') or '2026-12-03')
    deadline = str(c.get('ngay_chi_trong_yeu') or '').strip()
    bridge = int(c.get('so_ngay_co_the_tu_xoay') or 0)
    try:
        days_left = max(0, (date.fromisoformat(deadline) - date.fromisoformat(as_of)).days) if deadline else None
    except ValueError:
        days_left = None
    eff_left = (min(days_left, 4) if summary.get('tuan_am_dau_tien') == 1 else days_left) if days_left is not None else 999
    window_days = eff_left + bridge

    need = int(summary.get('nhu_cau_von_btc_vnd') or 0)
    offers: list[dict[str, Any]] = []
    if need > 0:
        for p in inp['products']:
            if not eligibility(c, p):
                ev = baseline_eval(c, p, summary, w, inp['accounts_receivable'], inp['sales_orders'], delta_risk=delta_risk)
                if ev['dat_danh_gia_so_bo']:
                    offers.append(ev)

    if not offers:
        return {
            'eligible_count': 0,
            'tier_a_count': 0,
            'pool_count': 0,
            'on_time_count': 0,
            'has_deadline': bool(deadline),
            'deadline': deadline,
            'days_left': days_left,
            'bridge_days': bridge,
            'window_days': window_days,
            'missing_docs_count': missing_docs,
            'total_docs_count': total_docs,
        }

    tier_a = [o for o in offers if float(o['ty_le_dap_ung']) >= 0.70]
    pool = tier_a if tier_a else offers
    leads = [int(o['so_ngay_giai_ngan']) for o in pool]
    costs = [int(o['chi_phi_uoc_tinh_vnd']) for o in pool]
    fast = min(pool, key=lambda o: (int(o['so_ngay_giai_ngan']), int(o['chi_phi_uoc_tinh_vnd'])))
    cheap = min(pool, key=lambda o: (int(o['chi_phi_uoc_tinh_vnd']), int(o['so_ngay_giai_ngan'])))

    return {
        'eligible_count': len(offers),
        'tier_a_count': len(tier_a),
        'pool_count': len(pool),
        'on_time_count': sum(1 for o in pool if int(o['kip_tien_do']) == 1),
        'lead_min_days': min(leads),
        'lead_max_days': max(leads),
        'cost_min_vnd': min(costs),
        'cost_max_vnd': max(costs),
        'fast_lead_days': int(fast['so_ngay_giai_ngan']),
        'cheap_lead_days': int(cheap['so_ngay_giai_ngan']),
        'same_fast_and_cheap': fast['ma_san_pham'] == cheap['ma_san_pham'],
        'tight': bool(deadline and int(cheap['so_ngay_giai_ngan']) > window_days),
        'late_by_days': max(0, int(cheap['so_ngay_giai_ngan']) - window_days) if deadline else 0,
        'has_deadline': bool(deadline),
        'deadline': deadline,
        'days_left': days_left,
        'bridge_days': bridge,
        'window_days': window_days,
        'missing_docs_count': missing_docs,
        'total_docs_count': total_docs,
    }


@app.get('/api/meta')
def get_metadata() -> dict[str, Any]:
    demo_list = []
    for sid in DEMO_SME_IDS:
        meta = SAMPLE_CASE_META.get(sid, {})
        demo_list.append({
            'username': sid.lower(),
            'sme_id': sid,
            'password': DEMO_DEFAULT_PASSWORD,
            'label': meta.get('label', 'Hồ sơ mẫu'),
            'scope_tag': meta.get('scope_tag', 'Hồ sơ mẫu'),
            'default_purpose': meta.get('purpose', 'inventory'),
            'req': meta.get('req', ''),
            'featured': sid in SAMPLE_CASE_META,
        })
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
        'purposes': PURPOSE_LABELS,
        'return_reasons': RETURN_REASONS,
        'reject_reasons': REJECT_REASONS,
        'demo_accounts': demo_list,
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
    sid = sess['sme_id']
    bundle = load_sme_bundle(sid, db_path=db_p)
    audit = audit_profile_completeness(bundle)
    runs = get_analysis_runs(sid, db_path=db_p)
    tables = bundle['tables']
    consent = get_consent(sid, db_path=db_p)
    has_consent = bool(consent and consent.get('consent_data_sharing') and consent.get('consent_cic'))
    if not has_consent and tables.get('credit_collateral'):
        # Chưa ủy quyền tra cứu CIC: không hiển thị CIC nhập tay/cũ trên UI
        tables['credit_collateral'] = {
            **tables['credit_collateral'], 'nhom_no_cic': None, 'no_qua_han': None,
        }
    purpose = get_purpose(sid, db_path=db_p)
    summary = None
    weekly_26: list[dict[str, Any]] = []
    urgent = False
    if has_consent and audit['can_run_full_cashflow_analysis']:
        case_for_cf = dict(bundle['engine_inputs']['case'])
        if not str(case_for_cf.get('nhom_no_cic') or '').strip():
            case_for_cf['nhom_no_cic'] = '1'
        if not str(case_for_cf.get('no_qua_han') or '').strip():
            case_for_cf['no_qua_han'] = '0'
        summary, weekly_26 = forecast(case_for_cf, bundle['engine_inputs']['weekly'])
        urgent = is_urgent_case(case_for_cf, summary)
    position, triggers, intervals = summarize_position_and_triggers(bundle, summary)
    notifs = list_sme_notifications(sid, db_path=db_p)
    return {
        'sme_id': sid,
        'purpose': purpose,
        'purpose_label': PURPOSE_LABELS.get(purpose, ''),
        'consent': consent,
        'tables': tables,
        'profile_audit': audit,
        'position': position,
        'cashflow_preview': (
            {
                'summary': summary,
                'weekly_26': weekly_26,
                'triggers': triggers,
                'intervals': intervals,
                'urgent': urgent,
            }
            if summary
            else None
        ),
        'latest_review': _sme_review_view(get_latest_review(sid, db_path=db_p)),
        'notifications': notifs,
        'unread_notifications': sum(1 for n in notifs if not n.get('is_read')),
        'events': list_session_events(sid, db_path=db_p),
        'analysis_history': runs,
    }


@app.post('/api/me/cashflow-preview')
def api_cashflow_preview(
    req: CashflowPreviewRequest,
    sess: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    """Bước 0 → Bước 1: Lưu đồng ý dữ liệu & CIC, lưu mục đích vay, tra cứu CIC và trả dự báo dòng tiền 26 tuần (chưa gửi RM)."""
    db_p = get_db_path()
    sid = sess['sme_id']
    if not (req.consent_data_sharing and req.consent_cic):
        raise HTTPException(
            status_code=400,
            detail='Cần đồng ý chia sẻ dữ liệu cho ngân hàng và ủy quyền tra cứu CIC trước khi phân tích dòng tiền.',
        )
    try:
        purpose = update_purpose(sid, req.purpose, db_path=db_p)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    save_consent(sid, True, True, db_path=db_p)
    cic = lookup_cic(sid)
    update_credit_collateral_section(
        sid,
        {'nhom_no_cic': cic['nhom_no_cic'], 'no_qua_han': cic['no_qua_han']},
        db_path=db_p,
    )
    append_session_event(
        sid,
        f"Đồng ý dữ liệu & tra cứu CIC · Mục đích: {PURPOSE_LABELS.get(purpose, purpose)}",
        bump_version=True,
        db_path=db_p,
    )

    bundle = load_sme_bundle(sid, db_path=db_p)
    audit = audit_profile_completeness(bundle)
    summary = None
    weekly_26: list[dict[str, Any]] = []
    urgent = False
    if audit['can_run_full_cashflow_analysis']:
        summary, weekly_26 = forecast(bundle['engine_inputs']['case'], bundle['engine_inputs']['weekly'])
        urgent = is_urgent_case(bundle['engine_inputs']['case'], summary)
    position, triggers, intervals = summarize_position_and_triggers(bundle, summary)
    ra = compute_weights(urgent, 0)
    preview = _build_anonymous_choice_preview(bundle, summary, 0)
    return {
        'sme_id': sid,
        'purpose': purpose,
        'purpose_label': PURPOSE_LABELS.get(purpose, ''),
        'profile_audit': audit,
        'tables': bundle['tables'],
        'position': position,
        'cashflow_forecast': {
            'summary': summary,
            'weekly_26': weekly_26,
            'triggers': triggers,
            'intervals': intervals,
            'urgent': urgent,
        },
        'risk_appetite': ra,
        'choice_preview': preview,
        'events': list_session_events(sid, db_path=db_p),
    }


@app.put('/api/me/purpose')
def api_set_purpose(
    req: PurposeRequest,
    sess: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db_p = get_db_path()
    sid = sess['sme_id']
    try:
        p = update_purpose(sid, req.purpose, db_path=db_p)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    append_session_event(
        sid,
        f"Đổi mục đích sử dụng vốn sang: {PURPOSE_LABELS.get(p, p)}",
        bump_version=True,
        db_path=db_p,
    )
    return {'purpose': p, 'purpose_label': PURPOSE_LABELS.get(p, ''), 'events': list_session_events(sid, db_path=db_p)}


@app.post('/api/me/consent/revoke')
def api_revoke_consent(sess: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    db_p = get_db_path()
    revoke_consent(sess['sme_id'], db_path=db_p)
    return {'status': 'revoked', 'events': list_session_events(sess['sme_id'], db_path=db_p)}


@app.post('/api/me/session-event')
def api_add_session_event(
    req: SessionEventRequest,
    sess: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db_p = get_db_path()
    append_session_event(sess['sme_id'], req.event, bump_version=req.bump_version, db_path=db_p)
    return {'events': list_session_events(sess['sme_id'], db_path=db_p)}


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
    """Phân loại câu tiếng Việt 1-NN TF-IDF hoặc xem trước bộ trọng số + thống kê ẩn danh theo thanh trượt Δ ∈ [-12, +12]."""
    db_p = get_db_path()
    sid = sess['sme_id']
    bundle = load_sme_bundle(sid, db_path=db_p)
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
            if adv.delta is not None and not adv.clarify:
                append_session_event(
                    sid,
                    f"Chat ưu tiên · Δ {int(effective_delta):+d} (hiệu lực {alloc['delta_risk_effective']:+d})",
                    bump_version=False,
                    db_path=db_p,
                )
            return {
                'mode': 'chat',
                'advice': adv.to_dict(),
                'risk_appetite': alloc,
                'choice_preview': _build_anonymous_choice_preview(bundle, summary, int(effective_delta)),
                'can_run_full_cashflow_analysis': audit['can_run_full_cashflow_analysis'],
                'events': list_session_events(sid, db_path=db_p),
            }
        target_delta = int(req.delta_risk)  # type: ignore[arg-type]
        alloc = compute_weights(urgent, target_delta)
        return {
            'mode': 'manual',
            'advice': None,
            'risk_appetite': alloc,
            'choice_preview': _build_anonymous_choice_preview(bundle, summary, target_delta),
            'can_run_full_cashflow_analysis': audit['can_run_full_cashflow_analysis'],
            'events': list_session_events(sid, db_path=db_p),
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post('/api/me/analyze')
def api_analyze_me(
    opts: AnalyzeOptions | None = None,
    sess: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    """Xác nhận trọng số Δ, chạy engine + chấm chéo 4 vai trò và gửi phương án sang chuyên viên RM."""
    options = opts or AnalyzeOptions()
    db_p = get_db_path()
    sid = sess['sme_id']
    if not (options.consent_data_sharing and options.consent_cic):
        raise HTTPException(
            status_code=400,
            detail='Cần đồng ý chia sẻ dữ liệu cho ngân hàng và ủy quyền tra cứu CIC trước khi phân tích.',
        )
    if options.purpose:
        try:
            update_purpose(sid, options.purpose, db_path=db_p)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    save_consent(sid, True, True, db_path=db_p)
    cic = lookup_cic(sid)
    update_credit_collateral_section(
        sid,
        {'nhom_no_cic': cic['nhom_no_cic'], 'no_qua_han': cic['no_qua_han']},
        db_path=db_p,
    )
    result = analyze_sme(
        sme_id=sid,
        db_path=db_p,
        auto_seed=False,
        include_simulations=True,
        include_weekly_detail=True,
        save_run=options.save_run,
        delta_risk=options.delta_risk,
    )
    verified_ok, _ = verify_case(result)
    if not verified_ok:
        logging.getLogger(__name__).warning('verify_case failed for %s', sid)

    review = None
    snapshot = None
    if result['analysis_mode'] == 'FULL_EVALUATION':
        snapshot = build_review_snapshot(sid, db_path=db_p, delta_risk=options.delta_risk)
        if snapshot:
            eff_purpose = get_purpose(sid, db_path=db_p)
            review = submit_review(sid, snapshot, db_path=db_p, purpose=eff_purpose)
            ra_info = snapshot.get('risk_appetite') or {}
            append_session_event(
                sid,
                f"Doanh nghiệp xác nhận trọng số Δ {int(options.delta_risk):+d} (hiệu lực {int(ra_info.get('delta_risk_effective', 0)):+d}) · Đã chạy chấm chéo và gửi RM",
                bump_version=True,
                db_path=db_p,
            )
    else:
        review = get_latest_review(sid, db_path=db_p)
    import scenarios.workflow_orchestrator as workflow_orchestrator

    wf = workflow_orchestrator.evaluate_workflow(
        sid,
        db_path=db_p,
        snapshot=snapshot,
        delta_risk=options.delta_risk,
        persist_event=True,
    )
    cashflow = result.get('cashflow_forecast') or {}
    return {
        'analysis_mode': result['analysis_mode'],
        'risk_appetite': result.get('risk_appetite'),
        'profile_audit': result['profile_audit'],
        'cashflow_forecast': {
            'summary': cashflow.get('summary'),
            'weekly_26': cashflow.get('weekly_26'),
        },
        'cross_audit': snapshot.get('cross_audit') if snapshot else None,
        'review': _sme_review_view(review),
        'events': list_session_events(sid, db_path=db_p),
        'workflow': wf,
    }


@app.get('/api/me/workflow')
def api_me_workflow(sess: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    """Trạng thái điều phối 14 bước cho doanh nghiệp đang đăng nhập."""
    import scenarios.workflow_orchestrator as workflow_orchestrator

    return workflow_orchestrator.evaluate_workflow(sess['sme_id'], db_path=get_db_path())


@app.get('/api/me/review')
def api_my_review(sess: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    """Trạng thái duyệt của RM cho doanh nghiệp đang đăng nhập (dùng để cập nhật màn hình chờ)."""
    return _sme_review_view(get_latest_review(sess['sme_id'], db_path=get_db_path()))


@app.post('/api/me/review/request-amount')
def api_request_amount(
    req: RequestAmountPayload,
    sess: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    """Doanh nghiệp đề nghị điều chỉnh số tiền vay thấp hơn nhu cầu tính từ dự báo khi chờ RM duyệt."""
    db_p = get_db_path()
    try:
        updated = request_review_amount(sess['sme_id'], req.amount_vnd, req.note, db_path=db_p)
        return {
            'review': _sme_review_view(updated),
            'events': list_session_events(sess['sme_id'], db_path=db_p),
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _latest_snapshot(sme_id: str) -> dict[str, Any]:
    """Bản chụp phương án gần nhất đã gửi RM. Doanh nghiệp xem được ở mọi trạng thái (kèm nhãn trạng thái)."""
    review = get_latest_review(sme_id, db_path=get_db_path())
    if not review:
        raise HTTPException(status_code=404, detail='Chưa có đề xuất. Hãy bấm Phân tích hồ sơ trước.')
    snap = dict(review['snapshot'])
    if snap.get('rm_edits'):
        snap['rm_edits'] = _public_rm_edits(snap['rm_edits'])
    snap['review_meta'] = _sme_review_view(review)
    return snap


@app.get('/api/me/ranking')
def api_ranking(sess: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    """Các gói vay & kết quả tư vấn cho SME (gắn nhãn trạng thái duyệt của RM)."""
    return _latest_snapshot(sess['sme_id'])


_ADVISE_COOLDOWN_SECONDS = 15
_last_advise_at: dict[str, float] = {}


@app.post('/api/me/advise')
def api_advise(sess: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    """AI giải thích phương án đã gửi RM, chỉ để doanh nghiệp xem (không lưu, không gửi RM)."""
    sme_id = sess['sme_id']
    review = get_latest_review(sme_id, db_path=get_db_path())
    if not review:
        raise HTTPException(status_code=404, detail='Chưa có đề xuất. Hãy bấm Phân tích hồ sơ trước.')
    snapshot = review['snapshot']
    now = time.monotonic()
    if now - _last_advise_at.get(sme_id, -1e9) < _ADVISE_COOLDOWN_SECONDS:
        raise HTTPException(status_code=429, detail='Vui lòng chờ vài giây trước khi nhờ AI phân tích lại.')
    _last_advise_at[sme_id] = now
    try:
        from chat.advisor import MissingApiKey, advise

        return advise(sme_id, db_path=get_db_path(), auto_seed=False, data=snapshot)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except MissingApiKey as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logging.getLogger(__name__).exception('AI advisor failed')
        raise HTTPException(status_code=502, detail='Không gọi được dịch vụ AI. Vui lòng thử lại sau.') from exc


@app.get('/api/me/history')
def api_history(sess: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    return {'sme_id': sess['sme_id'], 'runs': get_analysis_runs(sess['sme_id'], db_path=get_db_path())}


@app.get('/api/me/notifications')
def api_get_notifications(sess: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    """Hộp thư thông báo kết quả RM gửi về cho doanh nghiệp."""
    items = list_sme_notifications(sess['sme_id'], db_path=get_db_path())
    return {
        'sme_id': sess['sme_id'],
        'items': items,
        'unread_count': sum(1 for n in items if not n.get('is_read')),
    }


@app.post('/api/me/notifications/read')
def api_mark_notifications_read(
    req: NotificationReadRequest | None = None,
    sess: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    db_p = get_db_path()
    nid = req.notification_id if req else None
    updated = mark_sme_notifications_read(sess['sme_id'], notification_id=nid, db_path=db_p)
    items = list_sme_notifications(sess['sme_id'], db_path=db_p)
    return {
        'updated': updated,
        'items': items,
        'unread_count': sum(1 for n in items if not n.get('is_read')),
    }


def _now_hhmm() -> str:
    return time.strftime('%H:%M %d/%m/%Y')


_CHAT_PENDING = {
    '', 'xac_nhan', 'so_tien', 'ngay', 'uu_tien', 'the_chap',
    'xac_minh_co_cau', 'nguyen_nhan_chenh_lech', 'xac_minh_doi_tac',
    'bo_sung_tsbd_nguon_von', 'bo_sung_chung_tu', 'xac_nhan_thoi_diem', 'mo_phong_rui_ro',
}


def _chat_snapshot(sme_id: str) -> dict[str, Any] | None:
    """Số liệu tính lại từ hồ sơ hiện tại, không dùng bản chụp đã gửi RM (bản đó đứng yên sau khi gửi)."""
    import chat.sme_chatbot as sme_chatbot

    return sme_chatbot.fresh_snapshot(sme_id, db_path=get_db_path())


@app.get('/api/me/chat')
def api_sme_chat_state(sess: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    """Lịch sử chat, quan điểm đã lưu và lời mở đầu của chatbot SME.

    Lời mở đầu được tính lại ở mỗi lần gọi từ hồ sơ hiện tại và không lưu vào lịch sử, để không giữ số cũ.
    """
    import chat.sme_chatbot as sme_chatbot

    sme_id, db_p = sess['sme_id'], get_db_path()
    messages = list_sme_chat_messages(sme_id, db_path=db_p)
    opening = sme_chatbot.start(_chat_snapshot(sme_id), sme_id=sme_id, db_path=db_p)
    has_user_msg = any(m['role'] == 'user' for m in messages)
    return {
        'opening': opening['tra_loi'],
        'messages': messages,
        'goi_y': sme_chatbot.DEFAULT_CHIPS if has_user_msg else opening['goi_y'],
        'pending': '' if has_user_msg else opening['pending'],
        'views': sme_chatbot.views_for_display(sme_id, db_path=db_p),
    }


@app.post('/api/me/chat')
def api_sme_chat(req: SmeChatRequest, sess: dict[str, Any] = Depends(require_auth)) -> dict[str, Any]:
    """Chatbot SME: tính số liệu bằng engine và lưu quan điểm về khoản vay sắp tới."""
    import chat.sme_chatbot as sme_chatbot

    if req.pending not in _CHAT_PENDING:
        raise HTTPException(status_code=400, detail='Trạng thái hội thoại không hợp lệ.')
    sme_id, db_p = sess['sme_id'], get_db_path()
    try:
        history = list_sme_chat_messages(sme_id, limit=12, db_path=db_p)  # lấy trước khi lưu câu hỏi mới
        res = sme_chatbot.answer(req.message, sme_id, _chat_snapshot(sme_id), req.pending, db_path=db_p, history=history)
    except (ValueError, KeyError, sqlite3.Error) as exc:
        logging.getLogger(__name__).exception('SME chatbot failed')
        raise HTTPException(status_code=400, detail='Không xử lý được câu hỏi này. Vui lòng thử diễn đạt lại.') from exc
    add_sme_chat_message(sme_id, 'user', req.message, db_path=db_p)
    add_sme_chat_message(sme_id, 'bot', res['tra_loi'], db_path=db_p)
    res['views'] = sme_chatbot.views_for_display(sme_id, db_path=db_p)
    res['tinh_luc'] = _now_hhmm()
    return res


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
    db_p = get_db_path()
    rev = _latest_review_or_404(sme_id)
    # Bổ sung đầy đủ các trường mới nếu bản chụp trong DB được tạo từ phiên bản cũ
    snap = rev['snapshot']
    if 'cross_audit' not in snap or 'all_offers' not in snap:
        delta = int((snap.get('risk_appetite') or {}).get('delta_risk', 0))
        fresh = build_review_snapshot(sme_id, db_path=db_p, delta_risk=delta)
        if fresh:
            rev['snapshot'] = {**fresh, **snap, 'all_offers': fresh['all_offers'], 'cross_audit': fresh['cross_audit'], 'sensitivity': fresh['sensitivity'], 'decision_view': snap.get('decision_view') or fresh['decision_view'], 'position': fresh['position'], 'weekly_26': fresh['weekly_26'], 'documents': fresh['documents'], 'sme_profile': fresh['sme_profile']}
    rev['events'] = list_session_events(sme_id, db_path=db_p)
    return rev


@app.post('/api/rm/cases/{sme_id}/audit-replay')
def api_rm_audit_replay(
    sme_id: str,
    req: AuditReplayRequest,
    rm: dict[str, Any] = Depends(require_rm),
) -> dict[str, Any]:
    """Thử lỗi giả lập trên bản sao bộ nhớ (Sai đáy 1 đồng / Tăng trọng số sai 1 điểm), không ghi DB."""
    if req.error not in ('balance', 'weight'):
        raise HTTPException(status_code=400, detail='Mẫu lỗi thử nghiệm không hợp lệ (chỉ hỗ trợ balance hoặc weight).')
    db_p = get_db_path()
    rev = _latest_review_or_404(sme_id)
    snap = rev['snapshot']
    delta = int((snap.get('risk_appetite') or {}).get('delta_risk', 0))
    res = analyze_sme(
        sme_id=sme_id,
        db_path=db_p,
        auto_seed=False,
        include_simulations=False,
        include_weekly_detail=True,
        save_run=False,
        delta_risk=delta,
    )
    audit = build_cross_audit(res, snap, fault_mode=req.error)
    return {'error': req.error, 'audit': audit}


@app.post('/api/rm/cases/{sme_id}/decision')
def api_rm_decide(
    sme_id: str,
    req: DecisionRequest,
    rm: dict[str, Any] = Depends(require_rm),
) -> dict[str, Any]:
    db_p = get_db_path()
    latest = _latest_review_or_404(sme_id)
    if latest['review_id'] != req.review_id:
        raise HTTPException(status_code=409, detail='Hồ sơ đã có phiên bản mới hơn. Vui lòng tải lại.')

    snap = latest['snapshot']
    cross = snap.get('cross_audit')
    if req.decision == 'duyet' and cross and not cross.get('passed', True):
        raise HTTPException(status_code=400, detail='Chấm chéo phát hiện sai lệch: chỉ có thể trả lại hoặc từ chối hồ sơ.')

    note_sme = str(req.ghi_chu_gui_sme or '').strip()
    note_internal = str(req.ghi_chu_noi_bo or '').strip()
    updated_snapshot = None
    rm_record = None

    try:
        if req.decision == 'duyet' and req.edit:
            updated_snapshot, rm_record = apply_rm_edits(snap, req.edit)
            if rm_record:
                if rm_record.get('note') and not note_sme:
                    note_sme = rm_record['note']
                if rm_record.get('why'):
                    why_line = f"Lý do chỉnh sửa: {rm_record['why']}"
                    note_internal = f"{note_internal}\n{why_line}".strip() if note_internal else why_line
        elif req.decision == 'bo_sung' and req.return_reason_code:
            reason_txt = RETURN_REASONS.get(req.return_reason_code, '')
            if reason_txt and not note_sme:
                note_sme = reason_txt
        elif req.decision == 'tu_choi' and req.reject_reason_code:
            why_txt = REJECT_REASONS.get(req.reject_reason_code, '')
            if why_txt and note_sme and not note_sme.startswith(why_txt):
                note_sme = f'{why_txt}. {note_sme}'

        decided = decide_review(
            req.review_id,
            rm['username'],
            rm['ho_ten'],
            req.decision,
            note_sme,
            note_internal,
            db_path=db_p,
            expected_submitted_at=req.submitted_at or None,
            return_reason_code=req.return_reason_code,
            reject_reason_code=req.reject_reason_code,
            rm_edits=rm_record,
            updated_snapshot=updated_snapshot,
        )
        decided['events'] = list_session_events(sme_id, db_path=db_p)
        notif_meta = {
            'duyet': ('rm_da_duyet', 'Chuyên viên RM đã duyệt kết quả tư vấn'),
            'bo_sung': ('can_bo_sung_ho_so', 'Chuyên viên RM yêu cầu bổ sung hồ sơ'),
            'tu_choi': ('rm_tu_choi', 'Chuyên viên RM đã từ chối phương án'),
        }
        n_kind, n_title = notif_meta.get(req.decision, ('info', 'Cập nhật hồ sơ từ chuyên viên RM'))
        create_sme_notification(
            sme_id=sme_id,
            kind=n_kind,
            title=n_title,
            message=note_sme,
            rm_ho_ten=rm['ho_ten'],
            review_id=req.review_id,
            db_path=db_p,
        )
        import scenarios.workflow_orchestrator as workflow_orchestrator

        decided['workflow'] = workflow_orchestrator.evaluate_workflow(
            sme_id,
            db_path=db_p,
            snapshot=updated_snapshot or snap,
            persist_event=True,
        )
        return decided
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get('/api/rm/cases/{sme_id}/workflow')
def api_rm_workflow(sme_id: str, rm: dict[str, Any] = Depends(require_rm)) -> dict[str, Any]:
    """Trạng thái điều phối 14 bước và bản tóm tắt rủi ro/làm rõ dành cho RM."""
    import scenarios.workflow_orchestrator as workflow_orchestrator

    return workflow_orchestrator.evaluate_workflow(sme_id, db_path=get_db_path())


@app.get('/api/rm/chat/suggestions')
def api_rm_chat_suggestions(rm: dict[str, Any] = Depends(require_rm)) -> dict[str, Any]:
    import chat.rm_faq as rm_faq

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
        import scenarios.whatif as whatif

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
        import chat.rm_chatbot as rm_chatbot

        return rm_chatbot.answer(
            req.message,
            review['snapshot'],
            [m.model_dump() for m in req.history],
            sme_id=sme_id,
            db_path=get_db_path(),
        )
    except Exception:
        logging.getLogger(__name__).exception('RM chatbot failed')
        raise HTTPException(status_code=502, detail='Không gọi được dịch vụ AI. Vui lòng thử lại sau.')


@app.middleware('http')
async def _revalidate_frontend(request, call_next):
    """Trang và file tĩnh luôn được trình duyệt hỏi lại máy chủ (ETag), để sửa giao diện không bị kẹt bản cũ trong cache."""
    response = await call_next(request)
    if request.url.path == '/' or request.url.path.startswith('/static/'):
        response.headers['Cache-Control'] = 'no-cache'
    return response


STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount('/static', StaticFiles(directory=STATIC_DIR), name='static')


@app.get('/')
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / 'index.html')
