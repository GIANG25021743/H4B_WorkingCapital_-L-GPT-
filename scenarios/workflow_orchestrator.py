"""Bộ điều phối trung tâm (Workflow Orchestrator) cho quy trình tư vấn vốn lưu động SME.

Quản lý trạng thái 14 bước từ tiếp nhận hồ sơ -> kiểm tra dữ liệu -> dòng tiền -> xác nhận/đối chiếu
cùng SME -> phát hiện & bổ sung thông tin thiếu/mâu thuẫn -> điều kiện sản phẩm -> xếp hạng & mô phỏng
-> kiểm tra rủi ro & nhất quán -> tóm tắt cho RM -> hỗ trợ RM -> RM quyết định -> thông báo.

Quyền quyết định phê duyệt/từ chối/yêu cầu bổ sung luôn thuộc về RM (role = 'rm').
Hoạt động hoàn toàn tất định dựa trên dữ liệu SQLite hiện có, không yêu cầu migrate schema.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import chat.sme_chatbot as sme_chatbot
import chat.sme_proactive as sme_proactive
from analyze_case import analyze_sme
from scenarios.review import build_review_snapshot
from storage.db import (
    DEFAULT_DB_PATH,
    append_session_event,
    get_consent,
    get_latest_review,
    list_sme_views,
    load_sme_bundle,
)

# (step_code, order, label, owner)
WORKFLOW_STEPS: tuple[tuple[str, int, str, str], ...] = (
    ('INTAKE', 1, 'Tiếp nhận hồ sơ SME', 'sme'),
    ('DATA_COMPLETENESS', 2, 'Kiểm tra mức độ đầy đủ của dữ liệu', 'system'),
    ('CASHFLOW_ANALYSIS', 3, 'Phân tích dòng tiền và nhu cầu vốn', 'system'),
    ('SME_NEED_CONFIRMATION', 4, 'SME Agent xác nhận nhu cầu thực tế', 'sme'),
    ('NEED_RECONCILIATION', 5, 'Đối chiếu với kết quả tính toán', 'system'),
    ('ISSUE_DETECTION', 6, 'Phát hiện thông tin thiếu hoặc mâu thuẫn', 'system'),
    ('SME_CLARIFICATION', 7, 'Yêu cầu SME bổ sung nếu cần', 'sme'),
    ('ELIGIBILITY_EVALUATION', 8, 'Đánh giá điều kiện sản phẩm', 'system'),
    ('RANKING_AND_SIMULATION', 9, 'Xếp hạng và mô phỏng phương án', 'system'),
    ('RISK_AND_CONSISTENCY', 10, 'Kiểm tra rủi ro và tính nhất quán', 'system'),
    ('RM_SUMMARY', 11, 'Tạo bản tóm tắt hồ sơ cho RM', 'system'),
    ('RM_REVIEW_SUPPORT', 12, 'RM Agent hỗ trợ chuyên viên đánh giá', 'rm'),
    ('RM_DECISION', 13, 'RM quyết định', 'rm'),
    ('FINAL_NOTIFICATION', 14, 'Thông báo kết quả hoặc yêu cầu bổ sung', 'system'),
)

ROLE_PERMISSIONS: dict[str, set[str]] = {
    'sme': {
        'update_profile', 'grant_consent', 'run_analysis',
        'confirm_need', 'submit_clarification', 'view_workflow',
    },
    'rm': {
        'view_workflow', 'view_summary', 'run_whatif', 'ask_rm_agent',
        'rm_decide_approve', 'rm_decide_return', 'rm_decide_reject',
    },
    'system': {
        'check_data', 'analyze_cashflow', 'detect_issues',
        'evaluate_products', 'rank_and_simulate', 'verify_consistency',
        'build_rm_summary', 'notify', 'view_workflow',
    },
}


def can_perform(role: str, action: str, workflow_state: dict[str, Any] | None = None) -> tuple[bool, str]:
    """Kiểm tra quyền hạn theo vai trò và cổng điều kiện (gate) của workflow."""
    allowed = ROLE_PERMISSIONS.get(role, set())
    if action not in allowed:
        if action.startswith('rm_decide_'):
            return False, 'Chỉ chuyên viên ngân hàng (RM) mới có quyền phê duyệt, từ chối hoặc yêu cầu bổ sung.'
        return False, f'Vai trò "{role}" không có quyền thực hiện hành động "{action}".'

    if workflow_state:
        gates = workflow_state.get('gates') or {}
        if action == 'rm_decide_approve':
            if not gates.get('rm_submitted'):
                return False, 'Hồ sơ chưa được gửi sang hàng chờ RM.'
            if not gates.get('risk_consistency_passed'):
                return False, 'Kiểm tra rủi ro và tính nhất quán phát hiện sai lệch; không thể duyệt hồ sơ.'
            if not gates.get('can_rm_approve'):
                return False, 'Hồ sơ hiện chưa đủ điều kiện phê duyệt.'
        if action in ('rm_decide_return', 'rm_decide_reject') and not gates.get('rm_submitted'):
            return False, 'Hồ sơ chưa được gửi sang hàng chờ RM.'
    return True, 'OK'


def _build_rm_summary(
    sme_id: str,
    snapshot: dict[str, Any] | None,
    views: dict[str, str],
    open_issues: list[dict[str, Any]],
    latest_review: dict[str, Any] | None,
) -> dict[str, Any]:
    if not snapshot:
        return {
            'sme_id': sme_id,
            'ready': False,
            'open_issue_count': len(open_issues),
            'open_issues': [
                {'id': s['id'], 'label': s['label'], 'priority': s['priority'], 'finding': s['finding']}
                for s in open_issues
            ],
        }
    cf = snapshot.get('cashflow') or {}
    ranking = snapshot.get('ranking') or []
    top = ranking[0] if ranking else None
    cross = snapshot.get('cross_audit') or {}
    return {
        'sme_id': sme_id,
        'ready': True,
        'ket_luan_an_toan': snapshot.get('ket_luan_an_toan'),
        'nhu_cau_von_vnd': int(cf.get('nhu_cau_von_btc_vnd') or 0),
        'so_du_thap_nhat_vnd': cf.get('so_du_thap_nhat_vnd'),
        'tuan_so_du_thap_nhat': cf.get('tuan_so_du_thap_nhat'),
        'top_product': top['ma_san_pham'] if top else '',
        'risk_consistency_passed': bool(cross.get('passed', True)) and not (snapshot.get('loi_nhat_quan') or []),
        'review_status': latest_review['status'] if latest_review else '',
        'sme_views': views,
        'open_issue_count': len(open_issues),
        'open_issues': [
            {'id': s['id'], 'label': s['label'], 'priority': s['priority'], 'finding': s['finding']}
            for s in open_issues
        ],
    }


def evaluate_workflow(
    sme_id: str,
    db_path: Path | str = DEFAULT_DB_PATH,
    snapshot: dict[str, Any] | None = None,
    delta_risk: int = 0,
    persist_event: bool = False,
) -> dict[str, Any]:
    """Đánh giá trạng thái toàn bộ quy trình 14 bước và xác định hành động tiếp theo."""
    bundle = load_sme_bundle(sme_id, db_path=db_path)
    consent = get_consent(sme_id, db_path=db_path)
    consent_granted = bool(consent and consent.get('consent_data_sharing') and consent.get('consent_cic'))

    analysis = analyze_sme(
        sme_id=sme_id,
        db_path=db_path,
        auto_seed=False,
        include_simulations=False,
        include_weekly_detail=False,
        save_run=False,
        delta_risk=delta_risk,
    )
    analysis_mode = analysis['analysis_mode']
    data_complete = analysis_mode == 'FULL_EVALUATION'

    if snapshot is None:
        if data_complete:
            try:
                snapshot = build_review_snapshot(sme_id, db_path=db_path, delta_risk=delta_risk)
            except (ValueError, KeyError):
                snapshot = sme_chatbot.fresh_snapshot(sme_id, db_path=db_path)
        else:
            snapshot = sme_chatbot.fresh_snapshot(sme_id, db_path=db_path)

    views_rows = list_sme_views(sme_id, db_path=db_path)
    views = {v['kind']: v['value'] for v in views_rows}
    latest_review = get_latest_review(sme_id, db_path=db_path)
    rev_status = latest_review['status'] if latest_review else ''
    rm_submitted = rev_status in ('cho_rm_duyet', 'rm_da_duyet', 'rm_tu_choi', 'can_bo_sung_ho_so')
    rm_returned = rev_status == 'can_bo_sung_ho_so'
    rm_finalized = rev_status in ('rm_da_duyet', 'rm_tu_choi')

    open_issues = sme_proactive.detect_signals(snapshot, views) if snapshot else []
    high_priority_issues = [s for s in open_issues if s['priority'] <= 4]

    need_confirmed = bool(views.get('xac_nhan_nhu_cau'))
    need_mismatch = False
    if snapshot and snapshot.get('cashflow'):
        need = int(snapshot['cashflow'].get('nhu_cau_von_btc_vnd') or 0)
        wish_raw = views.get('so_tien_mong_muon', '')
        if views.get('xac_nhan_nhu_cau') == 'khong_khop':
            need_mismatch = True
        elif need > 0 and wish_raw.isdigit():
            need_mismatch = abs(int(wish_raw) - need) >= max(50_000_000, int(need * 0.10))
    reconciliation_ok = need_confirmed and (
        not need_mismatch or '[Nguyên nhân chênh lệch]:' in views.get('ghi_chu', '')
    )

    cross_audit = (snapshot or {}).get('cross_audit') or {}
    ranking_errs = (snapshot or {}).get('loi_nhat_quan') or []
    risk_consistency_passed = bool(
        data_complete and snapshot and cross_audit.get('passed', True) and not ranking_errs
    )
    can_rm_approve = bool(
        rm_submitted and rev_status == 'cho_rm_duyet' and risk_consistency_passed
    )

    # Xác định trạng thái từng bước trong 14 bước
    missing_critical = (analysis.get('profile_audit') or {}).get('missing_critical_items') or []
    step_status: dict[str, tuple[str, str]] = {
        'INTAKE': ('completed', f'Đã tiếp nhận hồ sơ {sme_id}.'),
        'DATA_COMPLETENESS': (
            ('completed', 'Hồ sơ đủ dữ liệu chạy mô hình 26 tuần.')
            if data_complete
            else ('in_progress', f'Chế độ {analysis_mode}; còn thiếu {len(missing_critical)} mục quan trọng.')
        ),
        'CASHFLOW_ANALYSIS': (
            ('completed', f"Đã tính dòng tiền 26 tuần; nhu cầu vốn: {int((snapshot.get('cashflow') or {}).get('nhu_cau_von_btc_vnd') or 0):,} đ.".replace(',', '.'))
            if (snapshot and snapshot.get('cashflow'))
            else ('blocked', 'Chờ đủ dữ liệu dòng tiền 26 tuần.')
        ),
        'SME_NEED_CONFIRMATION': (
            ('completed', f"SME đã phản hồi ({views['xac_nhan_nhu_cau']}).")
            if need_confirmed
            else ('pending' if not data_complete else 'in_progress', 'Chờ SME xác nhận nhu cầu vốn qua SME Agent.')
        ),
        'NEED_RECONCILIATION': (
            ('completed', 'Đã đối chiếu khớp giữa nhu cầu SME và kết quả Engine.')
            if reconciliation_ok
            else ('in_progress' if need_confirmed else 'pending', 'Cần làm rõ chênh lệch giữa nhu cầu SME và Engine.' if need_mismatch else 'Chờ SME xác nhận nhu cầu.')
        ),
        'ISSUE_DETECTION': (
            ('completed', f'Đã phát hiện {len(open_issues)} tín hiệu cần lưu ý.' if open_issues else 'Không phát hiện tín hiệu bất thường chưa xử lý.')
            if (snapshot and snapshot.get('cashflow'))
            else ('pending', 'Chờ phân tích dòng tiền.')
        ),
        'SME_CLARIFICATION': (
            ('in_progress', 'RM yêu cầu bổ sung hồ sơ — quay lại vòng lặp thu thập/xác minh.')
            if rm_returned
            else (
                ('completed', 'Đã hoàn tất làm rõ các tín hiệu ưu tiên.')
                if (data_complete and not high_priority_issues)
                else ('in_progress' if (data_complete and high_priority_issues) else 'pending',
                      f'Còn {len(high_priority_issues)} tín hiệu ưu tiên cần SME làm rõ.' if high_priority_issues else 'Chờ kiểm tra dữ liệu.')
            )
        ),
        'ELIGIBILITY_EVALUATION': (
            ('completed', 'Đã sàng lọc điều kiện sản phẩm theo Phụ lục A (R01–R10).')
            if data_complete
            else ('blocked', 'Chờ đủ dữ liệu hồ sơ.')
        ),
        'RANKING_AND_SIMULATION': (
            ('completed', f"Đã xếp hạng {len((snapshot or {}).get('ranking') or [])} phương án và mô phỏng stress test.")
            if (data_complete and snapshot and 'ket_luan_an_toan' in snapshot)
            else ('blocked', 'Chờ đánh giá điều kiện sản phẩm.')
        ),
        'RISK_AND_CONSISTENCY': (
            ('completed', 'Đạt kiểm tra rủi ro và tính nhất quán (cross-audit).')
            if risk_consistency_passed
            else (('blocked', 'Phát hiện sai lệch tính nhất quán hoặc lỗi xếp hạng.') if data_complete else ('pending', 'Chờ kết quả xếp hạng.'))
        ),
        'RM_SUMMARY': (
            ('completed', 'Đã tạo bản tóm tắt hồ sơ gửi RM.')
            if rm_submitted
            else ('pending', 'Chờ gửi hồ sơ sang RM.')
        ),
        'RM_REVIEW_SUPPORT': (
            ('completed', 'RM đã hoàn tất xem xét.')
            if rm_finalized
            else (('in_progress', 'Đang chờ RM đánh giá với hỗ trợ từ RM Agent.') if rev_status == 'cho_rm_duyet' else ('pending', 'Chờ hồ sơ trong hàng chờ RM.'))
        ),
        'RM_DECISION': (
            ('completed', f'RM đã ra quyết định: {rev_status}.')
            if rm_finalized
            else (('blocked', 'Bị chặn duyệt do lỗi tính nhất quán.') if (rev_status == 'cho_rm_duyet' and not risk_consistency_passed)
                  else ('in_progress' if rev_status == 'cho_rm_duyet' else 'pending',
                        'Chờ RM phê duyệt / yêu cầu bổ sung / từ chối.' if rev_status == 'cho_rm_duyet' else 'Chưa tới bước RM quyết định.'))
        ),
        'FINAL_NOTIFICATION': (
            ('completed', f'Đã sẵn sàng thông báo kết quả ({rev_status}) cho SME.')
            if (rm_finalized or rm_returned)
            else ('pending', 'Chờ quyết định từ RM.')
        ),
    }

    steps = [
        {
            'step': code,
            'order': order,
            'label': label,
            'owner': owner,
            'status': step_status[code][0],
            'detail': step_status[code][1],
        }
        for code, order, label, owner in WORKFLOW_STEPS
    ]
    completed_count = sum(1 for s in steps if s['status'] == 'completed')
    progress_pct = round(completed_count * 100 / len(steps))

    # Xác định bước hiện tại, tổng trạng thái và hành động tiếp theo
    if not data_complete:
        overall_status = 'can_bo_sung_du_lieu'
        current_step = 'DATA_COMPLETENESS'
        next_action = {
            'action': 'update_profile',
            'owner': 'sme',
            'target_step': 'DATA_COMPLETENESS',
            'message': 'Hồ sơ chưa đủ dữ liệu 26 tuần. Vui lòng bổ sung các trường bắt buộc rồi chạy phân tích lại.',
            'endpoint': '/api/me/profile',
        }
    elif rm_finalized:
        overall_status = 'da_duyet' if rev_status == 'rm_da_duyet' else 'da_tu_choi'
        current_step = 'FINAL_NOTIFICATION'
        next_action = {
            'action': 'notify',
            'owner': 'system',
            'target_step': 'FINAL_NOTIFICATION',
            'message': f'Quy trình đã hoàn tất với quyết định của RM: {rev_status}.',
            'endpoint': '/api/me/review',
        }
    elif rm_returned:
        overall_status = 'can_bo_sung_ho_so'
        current_step = 'SME_CLARIFICATION'
        note = (latest_review or {}).get('ghi_chu_gui_sme') or 'RM yêu cầu bổ sung thông tin/chứng từ.'
        next_action = {
            'action': 'submit_clarification',
            'owner': 'sme',
            'target_step': 'SME_CLARIFICATION',
            'message': f'Vòng lặp bổ sung: {note} Hãy cập nhật hồ sơ hoặc trả lời SME Agent rồi gửi lại.',
            'endpoint': '/api/me/chat',
        }
    elif rev_status == 'cho_rm_duyet' and not risk_consistency_passed:
        overall_status = 'bi_chan_nhat_quan'
        current_step = 'RISK_AND_CONSISTENCY'
        next_action = {
            'action': 'rm_decide_return',
            'owner': 'rm',
            'target_step': 'RISK_AND_CONSISTENCY',
            'message': 'Phát hiện sai lệch tính nhất quán (cross-audit). RM chỉ có thể trả lại bổ sung hoặc từ chối.',
            'endpoint': f'/api/rm/cases/{sme_id}/decision',
        }
    elif rev_status == 'cho_rm_duyet':
        overall_status = 'cho_rm_duyet'
        current_step = 'RM_DECISION'
        extra = f' (lưu ý: còn {len(open_issues)} điểm SME chưa làm rõ)' if open_issues else ''
        next_action = {
            'action': 'rm_decide_approve',
            'owner': 'rm',
            'target_step': 'RM_DECISION',
            'message': f'Hồ sơ đang chờ RM đánh giá và quyết định{extra}.',
            'endpoint': f'/api/rm/cases/{sme_id}/decision',
        }
    elif not need_confirmed:
        overall_status = 'can_xac_nhan_sme'
        current_step = 'SME_NEED_CONFIRMATION'
        next_action = {
            'action': 'confirm_need',
            'owner': 'sme',
            'target_step': 'SME_NEED_CONFIRMATION',
            'message': 'SME Agent cần xác nhận nhu cầu vốn thực tế trước khi gửi RM.',
            'endpoint': '/api/me/chat',
        }
    elif not reconciliation_ok or high_priority_issues:
        overall_status = 'can_xac_nhan_sme'
        current_step = 'SME_CLARIFICATION'
        next_action = {
            'action': 'submit_clarification',
            'owner': 'sme',
            'target_step': 'SME_CLARIFICATION',
            'message': 'Còn chênh lệch nhu cầu hoặc tín hiệu rủi ro ưu tiên cần SME làm rõ qua SME Agent.',
            'endpoint': '/api/me/chat',
        }
    else:
        overall_status = 'san_sang_gui_rm'
        current_step = 'RM_SUMMARY'
        next_action = {
            'action': 'run_analysis',
            'owner': 'sme',
            'target_step': 'RM_SUMMARY',
            'message': 'Hồ sơ đã sẵn sàng gửi sang chuyên viên RM xem xét.',
            'endpoint': '/api/me/analyze',
        }

    state = {
        'sme_id': sme_id,
        'overall_status': overall_status,
        'current_step': current_step,
        'current_owner': next_action['owner'],
        'progress_pct': progress_pct,
        'analysis_mode': analysis_mode,
        'review_status': rev_status,
        'gates': {
            'data_complete': data_complete,
            'consent_granted': consent_granted,
            'need_confirmed': need_confirmed,
            'reconciliation_ok': reconciliation_ok,
            'risk_consistency_passed': risk_consistency_passed,
            'rm_submitted': rm_submitted,
            'can_rm_approve': can_rm_approve,
        },
        'next_action': next_action,
        'open_issues': open_issues,
        'steps': steps,
        'rm_summary': _build_rm_summary(sme_id, snapshot, views, open_issues, latest_review),
    }

    if persist_event:
        append_session_event(
            sme_id,
            f'Orchestrator: bước hiện tại {current_step} ({overall_status}, tiến độ {progress_pct}%)',
            bump_version=False,
            db_path=db_path,
        )
    return state
