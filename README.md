# Pháp Điển — hệ thống tra cứu và hỏi đáp có dẫn nguồn

Ứng dụng local gồm Next.js/React, FastAPI, PostgreSQL/pgvector hoặc SQLite demo, truy xuất RAG, LoRA trên Qwen2.5-0.5B-Instruct và tạo bản nháp Word. Frontend sử dụng Next.js 16, React và TypeScript.

Xem [kịch bản demo](DEMO.md) để chuẩn bị và trình bày ứng dụng.

## Chạy trên Windows

Cần Python 3.11+ (môi trường kiểm tra: 3.12), Node.js 20.9+ và pnpm. Sau khi clone, mở thư mục `legaltech-platform`:

```powershell
cd legaltech-platform/backend
.\setup-chatbot.ps1
.\run-chatbot.ps1 -Mode sources
```

Để cài thư viện inference và tải model nền đúng revision:

```powershell
.\setup-chatbot.ps1 -WithModel -DownloadModel
.\run-chatbot.ps1 -Mode finetuned
```

Script cài đặt không ghi đè `.env` đã có. Nếu Python không có trong PATH, dùng `-Python` với đường dẫn executable hợp lệ. Nếu PowerShell chặn script, xem lệnh tương đương trong [CHATBOT.md](legaltech-platform/backend/CHATBOT.md).

Terminal khác:

```powershell
cd legaltech-platform/frontend
pnpm install --frozen-lockfile
pnpm dev
```

Web: http://127.0.0.1:3000. API: http://127.0.0.1:8000/docs. `GET /health` mô tả trạng thái; `GET /ready` kiểm tra tài nguyên DB/model và trả 503 nếu chưa đủ. Readiness không xác nhận chất lượng pháp lý.

PostgreSQL tùy chọn: chạy `docker compose up -d db` trước backend. Nếu chưa có PostgreSQL và cấu hình cho phép, backend dùng SQLite demo. Mặc định tự đối chiếu/nạp lại các JSON nguồn khi khởi động; upsert theo số hiệu và hash, không xóa tài liệu bổ sung của người dùng. Tắt bằng `AUTO_INGEST_ON_STARTUP=false` nếu quản lý ingest riêng.

## Chatbot

- `sources`: trích nguyên văn và nguồn, ghi rõ không sinh bằng AI.
- `finetuned`: dùng model nền và adapter LoRA local; kiểm tra đầu ra trước khi phát. Không tự chuyển sang model nền hoặc API AI ngoài khi lỗi.
- API hỗ trợ tối đa ba câu hỏi trước, ngày đối chiếu `as_of_date`, hỏi lại dữ kiện còn thiếu, hủy/timeout và kiểm tra citation.
- Giao diện web xử lý các lượt hỏi độc lập. Client dòng lệnh hỗ trợ ngữ cảnh nhiều lượt:

```powershell
cd legaltech-platform/backend
.\.venv\Scripts\python.exe -m app.chat_cli --mode sources
```

## Dữ liệu và thuật toán

Kho seed: **8 văn bản / 2.556 trích đoạn**. Chia đoạn legal-v3 giữ dòng dẫn Điều/Khoản nhiều dòng và phân biệt điểm d với đ. SQLite dùng BM25; PostgreSQL dùng full-text search. Vector thực chỉ được dùng khi người vận hành chọn embedding Ollama/OpenAI; nhánh cosine kiểm tra đúng model và chuẩn hóa vector. Vector hash không được coi là tìm kiếm ngữ nghĩa. RRF, grading và reranking dùng cùng một luồng trong runtime và evaluation.

Citation snapshot có nội dung, metadata, hash tài liệu, hash trích đoạn và thời điểm truy xuất. Bộ lọc ngày chỉ loại nguồn có ngày hiệu lực bắt đầu sau mốc vụ việc; chưa chứng minh văn bản chưa bị sửa đổi hoặc hết hiệu lực.

## Huấn luyện LoRA

Bộ mới ở `backend/training/data/prepared-v5`: **6.081 train / 626 validation**. Split theo văn bản và Điều, giữ câu hỏi evaluation ngoài train, xác minh hash/prompt/chunking/gate trước khi train. Các mẫu chủ yếu sinh theo khuôn, chưa được luật gia rà soát.

```powershell
cd legaltech-platform/backend
.\.venv\Scripts\python.exe -m training.prepare_sft --output-dir training/data/prepared-v5
.\.venv\Scripts\python.exe -m training.make_colab_bundle
```

Dùng `training/colab_train_lora.ipynb` trên GPU; notebook chuẩn bị lại dataset bằng mã mới. Trainer đã sửa trọng số tích lũy gradient theo token được giám sát và xử lý cửa sổ cuối không đủ batch. Không ghi đè adapter cũ trừ khi có `--overwrite-output`; nên train vào thư mục artifact mới.

Adapter CPU cũ được giữ nguyên. Chưa train lại GPU, chưa xác nhận toàn bộ đầu ra LoRA. Các số liệu generation lịch sử ở `training/evaluation/results/latest.json` không phải kết quả của dataset v5.

## Kiểm tra kỹ thuật

```powershell
cd legaltech-platform/backend
.\.venv\Scripts\python.exe -m app.diagnostics --mode finetuned
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m training.evaluate_retrieval
```

Bộ retrieval phát triển hiện có 8 câu; top 4 tìm được nguồn gán nhãn cho 7/7 câu có căn cứ, MRR@4 = 0,786; một câu ngoài kho trả 0 nguồn. Đây là bộ nhỏ đã dùng để chỉnh thuật toán, không phải benchmark độc lập hoặc thẩm định pháp lý. PostgreSQL integration cần `TEST_POSTGRES_URL` trỏ tới DB test riêng; không dùng DB ứng dụng.

Frontend: `pnpm typecheck`, `pnpm lint`, `pnpm build`, `pnpm audit --prod`.

## Sao lưu và vận hành

```powershell
cd legaltech-platform/backend
.\.venv\Scripts\python.exe -m data.backup
```

Lệnh tạo snapshot SQLite nhất quán vào `artifacts/backups`, không ghi đè nguồn hoặc backup có sẵn. Thư mục backup bị loại khỏi Git và Docker build context. Mặc định `CHAT_STORE_HISTORY=false`; cấu hình lưu trữ và quyền truy cập trước khi bật lịch sử chat.

Xem [CHATBOT.md](legaltech-platform/backend/CHATBOT.md) và [TUTORIAL.md](legaltech-platform/TUTORIAL.md) để biết hợp đồng API, cấu hình và các giới hạn còn lại. Phạm vi hiện tại là đồ án/local demo; không tuyên bố sẵn sàng cung cấp dịch vụ tư vấn pháp lý công khai.

## Cấu trúc repository

```text
legaltech-platform/
  backend/
    app/          API, truy xuất, kiểm tra trích dẫn, inference
    data/         Nguồn văn bản, chia đoạn, ingest và seed SQLite
    training/     Chuẩn bị SFT, LoRA và đánh giá
    tests/        Kiểm thử thuật toán và API
  frontend/
    src/          Giao diện Next.js
  docker-compose.yml
```

## Phạm vi phiên bản mã nguồn

Repository không chứa `.env`, môi trường ảo, cache, database lịch sử người dùng, backup hoặc dữ liệu SFT sinh tự động. Kho seed chỉ chứa văn bản pháp luật, không chứa lịch sử chat. Dữ liệu SFT được tái tạo bằng `training.prepare_sft`; adapter LoRA và model nền cần được huấn luyện/tải riêng theo hướng dẫn. Thư viện pháp luật có phạm vi giới hạn; nguồn mẫu hoặc lịch sử được ghi rõ và cần đối chiếu trước khi áp dụng.
