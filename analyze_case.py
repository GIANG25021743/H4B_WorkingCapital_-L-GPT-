"""Read-only single-SME working capital analyzer: fetches stored records by sme_id from SQLite.

Usage flow:
1. Business registers / logs in on the App (or via manage_profile.py) and updates their profile tables.
2. analyze_case.py receives ONLY sme_id, loads stored tables from SQLite, diagnoses any missing/weak
   profile items, and executes the deterministic V3 cashflow, Appendix A, and safety evaluation.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from core.evaluate import audit_profile_completeness, evaluate_bundle, run as _evaluate_run
from storage.db import DEFAULT_DATA_DIR, DEFAULT_DB_PATH, ensure_ready_db


def analyze_sme(
    sme_id: str,
    db_path: Path | str = DEFAULT_DB_PATH,
    data_dir: Path | str = DEFAULT_DATA_DIR,
    auto_seed: bool = True,
    include_simulations: bool = False,
    include_weekly_detail: bool = True,
    save_run: bool = False,
    delta_risk: int = 0,
) -> dict[str, Any]:
    """Retrieve stored records of sme_id from SQLite and run evaluation + completeness diagnostics."""
    ready_db = ensure_ready_db(db_path=db_path, data_dir=data_dir, auto_seed=auto_seed)
    return _evaluate_run(
        sme_id=sme_id,
        db_path=ready_db,
        auto_seed=False,
        include_simulations=include_simulations,
        include_weekly_detail=include_weekly_detail,
        save_run=save_run,
        delta_risk=delta_risk,
    )


def _cli() -> None:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8')

    parser = argparse.ArgumentParser(
        description='Phân tích hồ sơ vốn lưu động của 1 doanh nghiệp bằng cách truy vấn sme_id từ kho lưu trữ SQLite.'
    )
    parser.add_argument(
        'sme_id',
        help='Mã doanh nghiệp cần đánh giá đã lưu trong DB (ví dụ: SME1091, SME1351...).',
    )
    parser.add_argument(
        '--db',
        default=str(DEFAULT_DB_PATH),
        help='Đường dẫn file SQLite lưu trữ hồ sơ (mặc định: storage/working_capital.db).',
    )
    parser.add_argument(
        '--include-simulations',
        action='store_true',
        help='Bao gồm chi tiết dòng tiền 26 tuần sau vay (base + 2 kịch bản stress).',
    )
    parser.add_argument(
        '--summary-only',
        action='store_true',
        help='Lược bỏ mảng chi tiết 26 tuần dòng tiền gốc để JSON gọn hơn cho AI Agent.',
    )
    parser.add_argument(
        '--save-run',
        action='store_true',
        help='Lưu kết quả đánh giá vào bảng lịch sử case_analysis_runs.',
    )
    parser.add_argument(
        '--no-auto-seed',
        action='store_true',
        help='Không tự động nạp dữ liệu mẫu từ thư mục data/ nếu DB đang trống.',
    )
    parser.add_argument(
        '--delta-risk',
        type=int,
        default=0,
        help='Độ dịch chuyển khẩu vị rủi ro Δ ∈ [-12, +12].',
    )
    parser.add_argument(
        '--out',
        help='Đường dẫn file JSON để ghi kết quả đầu ra.',
    )
    args = parser.parse_args()

    try:
        result = analyze_sme(
            sme_id=args.sme_id,
            db_path=args.db,
            auto_seed=not args.no_auto_seed,
            include_simulations=args.include_simulations,
            include_weekly_detail=not args.summary_only,
            save_run=args.save_run,
            delta_risk=args.delta_risk,
        )
    except KeyError as exc:
        print(
            json.dumps(
                {
                    'status': 'error',
                    'error_type': 'SME_NOT_FOUND',
                    'sme_id': args.sme_id,
                    'message': str(exc),
                    'hint': 'Doanh nghiệp cần đăng ký/đăng nhập trên App và lưu hồ sơ trước khi gọi phân tích.',
                },
                ensure_ascii=False,
                indent=2,
            ),
            file=sys.stderr,
        )
        raise SystemExit(1)

    formatted = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(formatted + '\n', encoding='utf-8')
    print(formatted)


if __name__ == '__main__':
    _cli()
