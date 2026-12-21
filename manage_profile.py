"""Authenticated SME account & profile management CLI (used by AI Agent when assisting logged-in SMEs)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from storage.db import (
    DEFAULT_DB_PATH,
    ensure_ready_db,
    get_active_sessions,
    load_sme_bundle,
    login_sme_account,
    logout_session,
    register_sme_account,
    update_accounts_payable_section,
    update_accounts_receivable_section,
    update_credit_collateral_section,
    update_credit_files_section,
    update_financial_assessment_section,
    update_sales_orders_section,
    update_sme_profile_section,
    update_weekly_cashflow_section,
    verify_session,
)


def _require_logged_in_sme(sme_id: str | None, token: str | None, db_path: Path | str) -> str:
    """Verify the target SME currently has an active authenticated session on the App/DB."""
    if token:
        sess = verify_session(token, db_path=db_path)
        if sme_id and sess['sme_id'] != sme_id:
            raise PermissionError(
                f'Phiên đăng nhập hiện tại thuộc về {sess["sme_id"]}, không có quyền sửa hồ sơ của {sme_id}.'
            )
        return sess['sme_id']

    active = get_active_sessions(sme_id=sme_id, db_path=db_path)
    if not active:
        target = f' cho mã "{sme_id}"' if sme_id else ''
        raise PermissionError(
            f'Doanh nghiệp{target} chưa đăng nhập vào App. Vui lòng đăng nhập trước khi cập nhật hồ sơ.'
        )
    if not sme_id and len({s['sme_id'] for s in active}) > 1:
        ids = sorted({s['sme_id'] for s in active})
        raise ValueError(f'Có nhiều doanh nghiệp đang đăng nhập ({", ".join(ids)}); vui lòng chỉ định rõ --sme-id.')
    return active[0]['sme_id']


def _parse_json_input(raw_or_path: str) -> Any:
    p = Path(raw_or_path)
    if p.exists() and p.is_file():
        return json.loads(p.read_text(encoding='utf-8-sig'))
    return json.loads(raw_or_path)


def main() -> int:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8')

    parser = argparse.ArgumentParser(
        description='Quản lý đăng nhập & cập nhật từng mục hồ sơ doanh nghiệp đã đăng nhập.'
    )
    parser.add_argument('--db', default=str(DEFAULT_DB_PATH), help='Đường dẫn file SQLite DB.')
    sub = parser.add_subparsers(dest='cmd', required=True)

    p_reg = sub.add_parser('register', help='Đăng ký tài khoản doanh nghiệp mới với hồ sơ cơ bản.')
    p_reg.add_argument('--username', required=True)
    p_reg.add_argument('--password', required=True)
    p_reg.add_argument('--name', required=True, help='Tên doanh nghiệp.')
    p_reg.add_argument('--loai-hinh', default='')
    p_reg.add_argument('--ma-nganh', default='')
    p_reg.add_argument('--mst', default='')
    p_reg.add_argument('--tinh-thanh', default='')

    p_login = sub.add_parser('login', help='Đăng nhập tài khoản doanh nghiệp.')
    p_login.add_argument('--username', required=True)
    p_login.add_argument('--password', required=True)

    p_logout = sub.add_parser('logout', help='Đăng xuất phiên làm việc.')
    p_logout.add_argument('--sme-id')
    p_logout.add_argument('--token')

    p_who = sub.add_parser('whoami', help='Kiểm tra doanh nghiệp nào đang có phiên đăng nhập hoạt động.')
    p_who.add_argument('--sme-id', help='Kiểm tra riêng cho 1 sme_id cụ thể.')

    p_show = sub.add_parser('show', help='Xem các mục hồ sơ hiện có của doanh nghiệp đã đăng nhập.')
    p_show.add_argument('--sme-id')
    p_show.add_argument('--token')

    p_upd = sub.add_parser('update', help='Cập nhật 1 mục hồ sơ cho doanh nghiệp đang đăng nhập.')
    p_upd.add_argument('--sme-id', help='Mã doanh nghiệp (bắt buộc đang có phiên đăng nhập).')
    p_upd.add_argument('--token', help='Session token (tùy chọn nếu đã có phiên active trong DB).')
    p_upd.add_argument(
        '--section',
        required=True,
        choices=('profile', 'financial', 'credit', 'weekly', 'ar', 'ap', 'orders', 'docs'),
        help='Bảng thông tin cần cập nhật.',
    )
    p_upd.add_argument('--data', required=True, help='Chuỗi JSON hoặc đường dẫn file JSON chứa dữ liệu cập nhật.')
    p_upd.add_argument('--append', action='store_true', help='Thêm mới vào công nợ/đơn hàng thay vì ghi đè.')

    args = parser.parse_args()
    ensure_ready_db(db_path=args.db)

    try:
        if args.cmd == 'register':
            res = register_sme_account(
                username=args.username,
                password=args.password,
                ten_doanh_nghiep=args.name,
                loai_hinh=args.loai_hinh,
                ma_nganh=args.ma_nganh,
                ma_so_thue_gia_lap=args.mst,
                tinh_thanh=args.tinh_thanh,
                db_path=args.db,
            )
            print(json.dumps({'status': 'registered_and_logged_in', **res}, ensure_ascii=False, indent=2))
            return 0

        if args.cmd == 'login':
            res = login_sme_account(args.username, args.password, db_path=args.db)
            print(json.dumps({'status': 'logged_in', **res}, ensure_ascii=False, indent=2))
            return 0

        if args.cmd == 'logout':
            count = logout_session(session_token=args.token, sme_id=args.sme_id, db_path=args.db)
            print(json.dumps({'status': 'logged_out', 'deactivated_sessions': count}, ensure_ascii=False, indent=2))
            return 0

        if args.cmd == 'whoami':
            sessions = get_active_sessions(sme_id=args.sme_id, db_path=args.db)
            print(
                json.dumps(
                    {
                        'is_logged_in': bool(sessions),
                        'active_sessions_count': len(sessions),
                        'active_smes': [
                            {
                                'sme_id': s['sme_id'],
                                'username': s['username'],
                                'ten_doanh_nghiep': s['ten_doanh_nghiep'],
                                'expires_at': s['expires_at'],
                            }
                            for s in sessions
                        ],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0

        if args.cmd == 'show':
            sid = _require_logged_in_sme(args.sme_id, args.token, args.db)
            bundle = load_sme_bundle(sid, db_path=args.db)
            print(json.dumps({'sme_id': sid, 'tables': bundle['tables']}, ensure_ascii=False, indent=2))
            return 0

        if args.cmd == 'update':
            sid = _require_logged_in_sme(args.sme_id, args.token, args.db)
            payload = _parse_json_input(args.data)
            sec = args.section
            if sec == 'profile':
                updated = update_sme_profile_section(sid, payload, db_path=args.db)
            elif sec == 'financial':
                updated = update_financial_assessment_section(sid, payload, db_path=args.db)
            elif sec == 'credit':
                updated = update_credit_collateral_section(sid, payload, db_path=args.db)
            elif sec == 'weekly':
                updated = update_weekly_cashflow_section(sid, payload, db_path=args.db)
            elif sec == 'ar':
                updated = update_accounts_receivable_section(
                    sid, payload, replace=not args.append, db_path=args.db
                )
            elif sec == 'ap':
                updated = update_accounts_payable_section(
                    sid, payload, replace=not args.append, db_path=args.db
                )
            elif sec == 'orders':
                updated = update_sales_orders_section(
                    sid, payload, replace=not args.append, db_path=args.db
                )
            elif sec == 'docs':
                updated = update_credit_files_section(sid, payload, db_path=args.db)
            else:
                raise ValueError(f'Unknown section: {sec}')

            print(
                json.dumps(
                    {
                        'status': 'updated',
                        'sme_id': sid,
                        'section': sec,
                        'updated_records': len(updated) if isinstance(updated, list) else 1,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
    except (PermissionError, ValueError, KeyError) as exc:
        print(
            json.dumps({'status': 'error', 'error_type': type(exc).__name__, 'message': str(exc)}, ensure_ascii=False, indent=2),
            file=sys.stderr,
        )
        return 1

    return 0


if __name__ == '__main__':
    raise SystemExit(main())
