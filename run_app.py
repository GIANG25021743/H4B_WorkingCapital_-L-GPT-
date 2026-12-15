"""Launch the SME Working Capital Onboarding & Analysis Web App (FastAPI + Uvicorn)."""
from __future__ import annotations

import argparse
import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description='Khởi chạy Web App Đăng nhập, Cập nhật Hồ sơ & Phân tích Vốn lưu động SME.')
    parser.add_argument('--host', default='127.0.0.1', help='Host lắng nghe (mặc định: 127.0.0.1).')
    parser.add_argument('--port', type=int, default=8000, help='Cổng HTTP (mặc định: 8000).')
    parser.add_argument('--reload', action='store_true', help='Tự động reload khi sửa code.')
    args = parser.parse_args()
    print(f'Khởi chạy SME Working Capital App tại: http://{args.host}:{args.port}')
    uvicorn.run('app.server:app', host=args.host, port=args.port, reload=args.reload)


if __name__ == '__main__':
    main()
