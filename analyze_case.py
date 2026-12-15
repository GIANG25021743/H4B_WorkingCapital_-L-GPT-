"""Single-SME working capital assessment CLI & API backed by SQLite storage via sme_id."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from evaluate import evaluate_bundle, run as _evaluate_run
from storage.db import DEFAULT_DATA_DIR, DEFAULT_DB_PATH, ensure_ready_db, upsert_sme_bundle


def analyze_sme(
    sme_id: str,
    db_path: Path | str = DEFAULT_DB_PATH,
    data_dir: Path | str = DEFAULT_DATA_DIR,
    auto_seed: bool = True,
    include_simulations: bool = False,
    include_weekly_detail: bool = True,
    save_run: bool = False,
) -> dict[str, Any]:
    """Load 1 SME's records by sme_id from SQLite storage and evaluate financing options."""
    ready_db = ensure_ready_db(db_path=db_path, data_dir=data_dir, auto_seed=auto_seed)
    return _evaluate_run(
        sme_id=sme_id,
        db_path=ready_db,
        auto_seed=False,
        include_simulations=include_simulations,
        include_weekly_detail=include_weekly_detail,
        save_run=save_run,
    )


def _cli() -> None:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if hasattr(sys.stderr, 'reconfigure'):
        sys.stderr.reconfigure(encoding='utf-8')

    parser = argparse.ArgumentParser(
        description='Phân tích nhu cầu vốn lưu động & phương án tài trợ cho 1 doanh nghiệp qua sme_id từ kho lưu trữ SQLite.'
    )
    parser.add_argument(
        'sme_id',
        nargs='?',
        help='Mã doanh nghiệp cần đánh giá (ví dụ: SME1091, SME0009, SME0007, SME1350).',
    )
    parser.add_argument(
        '--db',
        default=str(DEFAULT_DB_PATH),
        help='Đường dẫn file SQLite lưu trữ hồ sơ (mặc định: storage/working_capital.db).',
    )
    parser.add_argument(
        '--upsert-json',
        help='Đường dẫn file JSON chứa hồ sơ của 1 doanh nghiệp để lưu/cập nhật vào DB trước khi phân tích.',
    )
    parser.add_argument(
        '--include-simulations',
        action='store_true',
        help='Bao gồm chi tiết dòng tiền 26 tuần sau vay (base + 2 kịch bản stress).',
    )
    parser.add_argument(
        '--summary-only',
        action='store_true',
        help='Lược bỏ mảng chi tiết 26 tuần dòng tiền gốc để JSON gọn hơn cho LLM.',
    )
    parser.add_argument(
        '--save-run',
        action='store_true',
        help='Lưu kết quả đánh giá vào bảng lịch sử case_analysis_runs.',
    )
    parser.add_argument(
        '--no-auto-seed',
        action='store_true',
        help='Không tự động nạp dữ liệu từ thư mục data/ nếu DB đang trống.',
    )
    parser.add_argument(
        '--out',
        help='Đường dẫn file JSON để ghi kết quả đầu ra.',
    )
    args = parser.parse_args()

    target_sme_id = args.sme_id
    if args.upsert_json:
        ensure_ready_db(db_path=args.db, auto_seed=not args.no_auto_seed)
        payload = json.loads(Path(args.upsert_json).read_text(encoding='utf-8-sig'))
        saved_id = upsert_sme_bundle(payload, db_path=args.db)
        if not target_sme_id:
            target_sme_id = saved_id

    if not target_sme_id:
        parser.error('Vui lòng truyền mã doanh nghiệp sme_id (ví dụ: python analyze_case.py SME1091) hoặc dùng --upsert-json.')

    result = analyze_sme(
        sme_id=target_sme_id,
        db_path=args.db,
        auto_seed=not args.no_auto_seed,
        include_simulations=args.include_simulations,
        include_weekly_detail=not args.summary_only,
        save_run=args.save_run,
    )

    formatted = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(formatted + '\n', encoding='utf-8')
    print(formatted)


if __name__ == '__main__':
    _cli()
