import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# Bộ định tuyến ngữ nghĩa tải mô hình khoảng 1 GB, nên các test khác tắt nó. tests/test_semantic_router.py tự bật khi cần.
os.environ.setdefault('SEMANTIC_ROUTER', 'off')


def install_ci_dataset_skip_guard() -> None:
    """Skip DB-seeding / CSV-reading tests cleanly on CI when external raw data/*.csv files are absent."""
    import core.engine as engine
    import storage.db as db

    if getattr(db, '_ci_skip_guard_installed', False):
        return
    db._ci_skip_guard_installed = True  # type: ignore[attr-defined]

    orig_ensure = db.ensure_ready_db
    orig_seed = db.seed_from_csv
    orig_read = engine.read

    def _has_csvs(data_dir: Path | str | None) -> bool:
        d = Path(data_dir) if data_dir is not None else db.DEFAULT_DATA_DIR
        return (d / 'working_capital_cases.csv').exists()

    def _guarded_ensure(*args, **kwargs):
        db_p = Path(kwargs.get('db_path') or (args[0] if args else db.DEFAULT_DB_PATH))
        data_d = kwargs.get('data_dir') or (args[1] if len(args) > 1 else db.DEFAULT_DATA_DIR)
        if not db_p.exists() and not _has_csvs(data_d):
            raise unittest.SkipTest('Skipped in CI: external raw dataset data/*.csv is excluded from repository.')
        return orig_ensure(*args, **kwargs)

    def _guarded_seed(*args, **kwargs):
        data_d = kwargs.get('data_dir') or (args[1] if len(args) > 1 else db.DEFAULT_DATA_DIR)
        if not _has_csvs(data_d):
            raise unittest.SkipTest('Skipped in CI: external raw dataset data/*.csv is excluded from repository.')
        return orig_seed(*args, **kwargs)

    def _guarded_read(path, *args, **kwargs):
        p = Path(path)
        if not p.exists() and p.parent.name == 'data':
            raise unittest.SkipTest('Skipped in CI: external raw dataset data/*.csv is excluded from repository.')
        return orig_read(path, *args, **kwargs)

    db.ensure_ready_db = _guarded_ensure  # type: ignore[assignment]
    db.seed_from_csv = _guarded_seed  # type: ignore[assignment]
    engine.read = _guarded_read  # type: ignore[assignment]


install_ci_dataset_skip_guard()
