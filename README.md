# Pháp Điển

Ứng dụng tra cứu và hỏi đáp pháp luật Việt Nam có trích dẫn nguồn, gồm giao diện Next.js, API FastAPI, kho văn bản và mô hình Qwen2.5-0.5B-Instruct với adapter LoRA.

## Yêu cầu

- Python 3.11 trở lên; khuyến nghị Python 3.12.
- Node.js 20.9 trở lên và pnpm.
- PostgreSQL với pgvector nếu dùng cơ sở dữ liệu máy chủ. Chạy cục bộ có thể dùng SQLite đi kèm.

## Cài đặt và chạy

Từ thư mục gốc, mở PowerShell để cài và chạy backend:

```powershell
cd legaltech-platform/backend
.\setup-chatbot.ps1
.\run-chatbot.ps1 -Mode sources
```

Mở terminal khác để chạy frontend:

```powershell
cd legaltech-platform/frontend
pnpm install --frozen-lockfile
pnpm dev
```

Website: http://127.0.0.1:3000. Tài liệu API: http://127.0.0.1:8000/docs. Để chạy frontend từ bản build, dùng `pnpm build` rồi `pnpm start` thay cho `pnpm dev`.

Script backend tạo môi trường ảo, cài thư viện, chuẩn bị cơ sở dữ liệu và giữ cấu hình `.env` đã có. Các biến cấu hình được mô tả trong hai tệp `.env.example`. Nếu cần PostgreSQL, chạy `docker compose up -d db` tại `legaltech-platform` trước khi khởi động API.

## Chế độ chatbot

- `sources`: trả trích đoạn nguyên văn và thông tin nguồn, không gọi mô hình sinh.
- `finetuned`: truy xuất nguồn, tạo bản nháp bằng Qwen và LoRA, sau đó kiểm tra cấu trúc và nhãn trích dẫn.

Chuẩn bị thư viện suy luận và tải mô hình nền:

```powershell
cd legaltech-platform/backend
.\setup-chatbot.ps1 -WithModel -DownloadModel
.\run-chatbot.ps1 -Mode finetuned
```

Chế độ `finetuned` cần adapter tại đường dẫn được cấu hình. Trọng số adapter và mô hình nền không nằm trong repository. Khi thiếu tài nguyên hoặc đầu ra không đạt kiểm tra, hệ thống thông báo lỗi và giữ các nguồn đã tìm được.

Chi tiết cấu hình và API: [backend/CHATBOT.md](legaltech-platform/backend/CHATBOT.md).

## Dữ liệu và phương pháp

Kho SQLite gồm 8 nguồn và 2.556 trích đoạn. Mỗi đoạn lưu nội dung, địa chỉ điều/khoản/điểm và metadata văn bản. Nguồn đầu vào và giới hạn trích xuất được ghi trong [data/sources/README.md](legaltech-platform/backend/data/sources/README.md).

SQLite dùng BM25; PostgreSQL dùng tìm kiếm toàn văn. Nhánh vectơ là tùy chọn khi cấu hình mô hình embedding thật. Kết quả được hợp nhất bằng RRF và xếp hạng lại theo độ bao phủ từ khóa cùng bộ lọc chủ đề. Embedding `mock` không tham gia tìm kiếm ngữ nghĩa.

Kiến trúc và thuật toán: [docs/ARCHITECTURE.md](legaltech-platform/docs/ARCHITECTURE.md).

## Huấn luyện và đánh giá

Chuẩn bị bộ SFT V5 gồm 6.081 mẫu huấn luyện và 626 mẫu kiểm định:

```powershell
cd legaltech-platform/backend
.\.venv\Scripts\python.exe -m training.prepare_sft --output-dir training/data/prepared-v5
```

Các cấu hình huấn luyện nằm trong `backend/training`. Notebook `colab_train_lora.ipynb` và lệnh `python -m training.make_colab_bundle` phục vụ môi trường Colab.

Kết quả sinh tại `training/evaluation/results/latest.json` thuộc thí nghiệm CPU với 80 mẫu huấn luyện, 20 mẫu kiểm định và một epoch, trước bộ V5. Kết quả này chưa đạt tiêu chí kết hợp nội dung và nhãn nguồn. Bộ truy xuất phát triển có 8 câu; nguồn đích nằm trong top 4 ở 7/7 câu có căn cứ, MRR@4 đạt 0,786. Đây là bộ nhỏ đã dùng để điều chỉnh thuật toán, chưa phải đánh giá độc lập hay thẩm định pháp lý.

## Kiểm thử

Backend:

```powershell
cd legaltech-platform/backend
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m app.diagnostics --mode sources
.\.venv\Scripts\python.exe -m training.evaluate_retrieval
```

Kiểm thử PostgreSQL cần biến `TEST_POSTGRES_URL` trỏ đến cơ sở dữ liệu kiểm thử riêng.

Frontend:

```powershell
cd legaltech-platform/frontend
pnpm typecheck
pnpm lint
pnpm build
```

## Cấu trúc

```text
legaltech-platform/
  backend/
    app/          API, truy xuất và suy luận
    data/         Thu thập, phân đoạn và lưu trữ văn bản
    training/     Tạo SFT, huấn luyện LoRA và đánh giá
    tests/        Kiểm thử thuật toán và API
  frontend/src/   Giao diện Next.js
  docs/           Tài liệu kiến trúc
  docker-compose.yml
```

## Phạm vi sử dụng

Dữ liệu có các phần trích và văn bản lịch sử, chưa bao quát đầy đủ pháp luật Việt Nam. Bộ lọc thời gian chưa mô hình hóa toàn bộ quan hệ sửa đổi, thay thế và chuyển tiếp. Kiểm tra trích dẫn xác nhận cấu trúc và nhãn nguồn, chưa xác nhận mọi nhận định pháp lý.

Mặc định không lưu lịch sử chat mới. `.env`, môi trường ảo, dữ liệu SFT sinh tự động, trọng số và bản sao lưu được loại khỏi Git. Lệnh `python -m data.backup` tạo bản sao SQLite tại `backend/artifacts/backups`.
