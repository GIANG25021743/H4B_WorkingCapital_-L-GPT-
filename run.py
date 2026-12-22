"""Run single-SME deterministic evaluation from SQLite via sme_id, independent verification, and optional unit tests."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from core.engine import DEFAULT_DB_PATH, ROOT
from core.evaluate import run as evaluate_sme
from core.verify import verify_case


def run_unit_tests() -> int:
    result = subprocess.run(
        [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-v'],
        cwd=ROOT,
        env={**os.environ, 'SEMANTIC_ROUTER': os.environ.get('SEMANTIC_ROUTER', 'off')},  # test không tải mô hình embedding
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding='utf-8',
    )
    print(result.stdout, file=sys.stderr)
    return result.returncode


def main() -> int:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8')

    parser = argparse.ArgumentParser(
        description='Chạy đánh giá và kiểm chứng độc lập cho 1 doanh nghiệp qua sme_id trong Database.'
    )
    parser.add_argument(
        'sme_id',
        nargs='?',
        help='Mã doanh nghiệp (sme_id) cần đánh giá từ kho lưu trữ SQLite.',
    )
    parser.add_argument('--db', default=str(DEFAULT_DB_PATH), help='Đường dẫn file SQLite DB.')
    parser.add_argument('--save-run', action='store_true', help='Lưu kết quả vào bảng case_analysis_runs.')
    parser.add_argument('--summary-only', action='store_true', help='Lược bỏ mảng chi tiết 26 tuần khi in kết quả.')
    parser.add_argument('--include-simulations', action='store_true', help='Giữ lại chi tiết mô phỏng 26 tuần sau vay trong JSON đầu ra.')
    parser.add_argument('--delta-risk', type=int, default=0, help='Độ dịch chuyển khẩu vị rủi ro Δ ∈ [-12, +12].')
    parser.add_argument('--test', action='store_true', help='Chạy bộ kiểm thử tự động (unit tests).')
    parser.add_argument('--out', help='Đường dẫn file JSON để ghi kết quả.')
    args = parser.parse_args()

    if not args.sme_id and not args.test:
        parser.error('Vui lòng truyền sme_id để đánh giá doanh nghiệp (ví dụ: python run.py SME1091) hoặc truyền --test để chạy kiểm thử.')

    ok = True
    if args.sme_id:
        full_result = evaluate_sme(
            sme_id=args.sme_id,
            db_path=args.db,
            include_simulations=True,
            include_weekly_detail=True,
            save_run=args.save_run,
            delta_risk=args.delta_risk,
        )
        verified_ok, checks = verify_case(full_result)
        ok = ok and verified_ok

        output_payload = dict(full_result)
        if not args.include_simulations:
            output_payload.pop('post_financing_simulations', None)
        if args.summary_only:
            output_payload['cashflow_forecast'] = {
                'summary': full_result['cashflow_forecast']['summary']
            }
        output_payload['verification'] = {
            'all_passed': verified_ok,
            'passed': sum(c['passed'] for c in checks),
            'total': len(checks),
            'checks': checks,
        }

        formatted = json.dumps(output_payload, ensure_ascii=False, indent=2)
        if args.out:
            out_p = Path(args.out)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(formatted + '\n', encoding='utf-8')
        print(formatted)

    if args.test:
        rc = run_unit_tests()
        ok = ok and (rc == 0)

    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
