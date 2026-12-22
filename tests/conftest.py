import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# Bộ định tuyến ngữ nghĩa tải mô hình khoảng 1 GB, nên các test khác tắt nó. tests/test_semantic_router.py tự bật khi cần.
os.environ.setdefault('SEMANTIC_ROUTER', 'off')
