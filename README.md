# Hack4Biz Round 2 — Topic 1 | Working Capital Engine V3

Hệ thống đánh giá vốn lưu động tất định (**deterministic**) cho doanh nghiệp SME, chạy trên kho dữ liệu **SQLite** (`storage/working_capital.db`), kèm Web App nội bộ (FastAPI), phân tích kịch bản **what-if**, **stress test**, và chatbot hỗ trợ **SME / RM**.

> **Lưu ý:** Bộ dữ liệu là dữ liệu giả lập (mốc `03/12/2026`). Mọi đầu ra chỉ mang tính **dự thảo phục vụ RM rà soát (`DRAFT_RM_REVIEW_REQUIRED`, `loan_approved = 0`)**, không phải phê duyệt tín dụng, tư vấn tài chính thực tế hay giải ngân.

---

## 1. Cấu trúc thư mục

```text
H4B_WorkingCapital_V3/
├── run_app.py              # Khởi chạy Web App (FastAPI + Uvicorn, mặc định http://127.0.0.1:8000)
├── analyze_case.py         # CLI phân tích chỉ đọc 1 SME theo sme_id từ SQLite
├── manage_profile.py       # CLI đăng nhập / xem phiên / cập nhật hồ sơ SME (yêu cầu xác thực)
│
├── core/                   # Engine tài chính tất định & quy tắc nghiệp vụ
│   ├── engine.py           # Dự báo dòng tiền 26 tuần & sàng lọc Phụ lục A (R01–R10)
│   ├── baseline_evaluate.py# Hạn mức, lãi/phí và chấm điểm sơ bộ
│   ├── simulation.py       # Hàm mô phỏng dòng tiền thuần 26 tuần sau vay
│   ├── safety.py           # Cổng an toàn, đối chiếu nguồn trả nợ định danh, checklist chứng từ
│   ├── stress.py           # Stress test S01–S16 (dùng core/simulation.py)
│   ├── evaluate.py         # Đánh giá tổng hợp 1 SME & chẩn đoán mức độ hoàn thiện hồ sơ
│   ├── verify.py           # Kiểm chứng độc lập & cross-audit
│   ├── risk_appetite.py    # Điều chỉnh trọng số theo khẩu vị rủi ro (Δ ∈ [-12, +12])
│   ├── ranking.py          # Xếp hạng phương án tài trợ
│   ├── rank_gap.py         # Giải thích khoảng cách giữa các hạng
│   ├── money.py            # Tiện ích định dạng & tính toán Decimal/VND
│   └── cic_lookup.py       # Tra cứu CIC mô phỏng từ dataset
│
├── scenarios/              # Giả lập what-if, chỉnh sửa RM & luồng duyệt
│   ├── whatif.py           # Mô phỏng kịch bản giả định (không ghi đè DB)
│   ├── whatif_changes.py   # Phân giải thay đổi đầu vào cho what-if
│   ├── review.py           # Chỉnh sửa RM & tóm tắt vị thế / trigger
│   └── workflow_orchestrator.py # Điều phối trạng thái luồng SME ↔ RM
│
├── chat/                   # Trợ lý hội thoại SME / RM & kiểm soát số liệu
│   ├── rm_chatbot.py       # Chatbot RM (what-if, FAQ, module hóa theo analysis_skill/rm/)
│   ├── rm_faq.py           # Hỏi đáp nghiệp vụ soạn sẵn
│   ├── sme_chatbot.py      # Chatbot tư vấn SME
│   ├── sme_proactive.py    # Phát hiện tín hiệu cảnh báo chủ động
│   ├── advisor.py          # Lớp tích hợp diễn giải & guardrails
│   ├── number_guard.py     # Chống bịa số liệu (chỉ cho phép số lấy từ engine/người dùng)
│   └── semantic_router.py  # Định tuyến ý định bằng embedding local (tùy chọn)
│
├── storage/                # Tầng dữ liệu SQLite (schema.sql, db.py, working_capital.db)
├── app/                    # Web API (server.py) & giao diện tĩnh (static/)
├── analysis_skill/         # Định nghĩa skill, ý định (intents/*.json), tài liệu RM & mã lỗi
├── tests/                  # Kiểm thử tự động (unittest)
│   ├── unit/               # 12 file unit test (engine, safety, guard, router, chatbot, what-if)
│   ├── integration/        # 6 file integration test (SQLite, API, UI sync, workflow)
│   ├── conftest.py
│   └── semantic_eval.json
├── data/                   # 7 file CSV dữ liệu nguồn gốc
├── docs/                   # Đề bài, từ điển dữ liệu, báo cáo QA
├── outputs/                # Kết quả batch CSV/JSON tham chiếu
├── original_outputs/       # Kết quả gốc ban đầu để đối chiếu
└── practice_set/           # Bộ dữ liệu kiểm thử nội bộ (không công bố khi nộp bài)
```

---

## 2. Cách chạy nhanh

Yêu cầu **Python 3.10+**. Lõi tính toán và kiểm thử dùng thư viện chuẩn (không cần API key).

### Đánh giá 1 doanh nghiệp qua CLI
```bash
# Phân tích chỉ đọc 1 SME từ SQLite
python analyze_case.py SME1091 --summary-only

# Lưu kết quả vào bảng lịch sử case_analysis_runs và xuất file JSON
python analyze_case.py SME1091 --summary-only --save-run --out outputs/sme1091_result.json

# Điều chỉnh khẩu vị rủi ro Δ ∈ [-12, +12]
python analyze_case.py SME1091 --summary-only --delta-risk 4
```

### Khởi chạy Web App (SME & RM)
```bash
python run_app.py
# Tùy chọn: python run_app.py --host 127.0.0.1 --port 8000 --reload
```
Mở trình duyệt tại `http://127.0.0.1:8000`.

### Quản lý phiên & cập nhật hồ sơ SME (qua CLI)
```bash
python manage_profile.py whoami
python manage_profile.py update --sme-id <SME_ID> --section <profile|financial|credit|weekly|ar|ap|orders|docs> --data <json_path_or_string>
```

### Chạy kiểm thử tự động
```bash
# Chạy toàn bộ test (unit + integration)
python -m unittest discover -s tests -v
```
Trên CI ([.github/workflows/qa.yml](.github/workflows/qa.yml)), workflow chạy `python -m unittest discover -s tests -v` với `SEMANTIC_ROUTER=off`.

---

## 3. Phương pháp tính toán chính

- **Dòng tiền 26 tuần:** `Số dư cuối tuần = Số dư đầu tuần + Thu kỳ vọng − Chi kỳ vọng`. Tuần 1 bắt đầu từ `03/12/2026`.
- **Đệm an toàn BTC:** `max(14/30 × OPEX tháng, 30.000.000 VND)`, làm tròn nghìn (`ROUND_HALF_EVEN`).
- **Nhu cầu vốn BTC:** `max(0, Đệm an toàn − Số dư thấp nhất)`, làm tròn lên triệu.
- **Thiếu hụt cơ cấu:** Biên lợi nhuận gộp < `OPEX/doanh thu − 0.005` và nhu cầu vốn > OPEX tháng → không khuyến nghị vay để bù lỗ vận hành.
- **Sàng lọc Phụ lục A (R01–R10):** Kiểm tra độc lập với nhu cầu vốn; dữ liệu không hợp lệ (CIC ngoài 1–5, dòng tiền âm, mâu thuẫn loại/giá trị TSBĐ...) sẽ báo lỗi fail-closed.
- **Cổng an toàn & Stress Test:** Mô phỏng giải ngân 1 lần, trả gốc cuối kỳ; kiểm tra đủ hạn mức, kịp ngày chi trọng yếu, kỳ hạn, nguồn trả nợ định danh và các kịch bản bất lợi (giảm thu, tăng chi, trả chậm) trong `core/stress.py`.
- **Kiểm soát số liệu chatbot:** Mọi con số trả lời đều đi qua nhánh tính toán tất định và `chat/number_guard.py`.

---

## 4. Semantic Intent Router (Tùy chọn)

`chat/semantic_router.py` hỗ trợ hiểu ý định câu hỏi ngoài regex bằng mô hình embedding chạy local (không gửi dữ liệu ra ngoài). File mẫu câu nằm tại `analysis_skill/intents/rm.json` và `analysis_skill/intents/sme.json`.

- **Cài đặt:** `pip install fastembed numpy` (lần đầu tải model `paraphrase-multilingual-mpnet-base-v2` ~1 GB vào `.semantic_cache/`).
- **Model nhẹ hơn:** đặt biến môi trường `SEMANTIC_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (~0.2 GB).
- **Tắt router:** đặt `SEMANTIC_ROUTER=off` (mặc định khi chạy test và CI). Nếu chưa cài thư viện, chatbot tự động quay về chế độ rule/regex.

---

## 5. Trạng thái kiểm thử hiện tại

| Hạng mục | Kết quả |
|---|---:|
| Tổng số test (`tests/unit/` + `tests/integration/`) | 250 |
| Pass | 250 |
| Skipped | 0 |
| Fail | 0 |

---

## 6. Lưu ý trước khi đóng gói / nộp bài

- Không công bố `practice_set/`, các kết quả đối chiếu nội bộ từ practice set, file `.env`, hoặc dữ liệu tạm trong `.semantic_cache/`.
- Mọi phương án vay vượt cổng an toàn vẫn giữ trạng thái chờ RM xác minh chứng từ, lịch trả nợ thực tế, và các rủi ro stress test.

### Cấu hình AI tùy chọn & Quyền riêng tư dữ liệu (External LLM Disclosure)
- Sao chép `.env.example` thành `.env` và cài gói tùy chọn qua `pip install -r requirements-ai.txt` nếu muốn bật LLM hoặc Semantic Router chạy local (`fastembed`).
- Hệ thống hỗ trợ 2 provider tùy chọn qua biến `LLM_PROVIDER`:
  - `gemini` (mặc định): gọi Google Gemini (`GEMINI_API_KEY`, `GEMINI_MODEL`). Chỉ gửi dữ liệu JSON **đã loại bỏ trường định danh** (`ten_doanh_nghiep`, `ma_so_thue_gia_lap`, `tinh_thanh`, `sme_id`, `case_id`, `username`...) và danh sách cột giới hạn (`AI_RANKING_COLS`).
  - `ollama`: chạy LLM **100% local offline** (`OLLAMA_URL`, `OLLAMA_MODEL=qwen3:8b`, `OLLAMA_TIMEOUT_SECONDS=120`), không gửi dữ liệu ra ngoài.
- Đặt `SME_CHATBOT_AI=0` hoặc để trống `GEMINI_API_KEY` để chạy hoàn toàn offline/tất định.
- Benchmark so sánh model/routing: `python scripts/benchmark_models.py --group all --ollama-models qwen3:8b`.
- Tài liệu chi tiết (trắng–đen): `docs/Prompt_Engineering_Document_V3_3_BW.docx` và `docs/API_SPECIFICATION_BW.docx`.

### Human review before any recommendation

The in-app assistant answers questions about the business's own profile, including estimated cost and coverage of financing options. These are reference figures only, not a recommendation, a bank quote or a loan approval, and the assistant says so in its replies. The advisory recommendation follows a separate path: the relationship manager (RM) reviews the case, ticks the review confirmation, then approves, edits, returns or rejects it. The business receives the advisory result only after the RM approves. RM approval covers the advisory content, not the loan itself.

Known limitation: the assistant can show product names and estimated costs before RM review.
