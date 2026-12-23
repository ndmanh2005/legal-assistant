# Chạy chatbot Pháp Điển

Hướng dẫn cài đặt và vận hành trên máy cá nhân. Mã hiện tại: chunking legal-v3, SFT v5, citation gate v2. Giao diện web giữ nguyên; dependency bảo mật được vá và kiểm tra build riêng.

## Cài đặt và chạy

Tại `legaltech-platform/backend`:

```powershell
.\setup-chatbot.ps1
.\run-chatbot.ps1 -Mode sources
```

Để dùng LoRA local:

```powershell
.\setup-chatbot.ps1 -WithModel -DownloadModel
.\run-chatbot.ps1 -Mode finetuned
```

Script cài đặt giữ `.env` có sẵn. Tùy chọn `-Python` nhận đường dẫn Python hợp lệ; môi trường đã kiểm tra dùng Python 3.12. CPU inference khóa phiên bản trong `training/requirements.cpu.lock.txt`; PyTorch CPU được cài riêng từ index chính thức. Nếu không có quyền chạy PowerShell script:

```powershell
$env:PYTHONUTF8 = '1'
$env:LLM_PROVIDER = 'demo'       # finetuned để dùng LoRA
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

`demo` là tên cấu hình tương thích của chế độ trích nguồn, không sinh bằng AI. `finetuned` chỉ nạp base đúng revision và adapter đã cấu hình, dùng file local; không chuyển sang base model hoặc API AI ngoài khi lỗi. Cache model thuộc tài khoản chạy API, không nằm trong folder dự án. Chuẩn bị lại bằng `python -m training.prepare_runtime` khi chuyển máy/tài khoản.

`/health` hiển thị artifact, base cache, model loaded, phiên bản dữ liệu và evaluation lịch sử có khớp runtime hay không. `/ready` trả 200 khi DB/corpus và tài nguyên cần cho mode hiện tại sẵn có, hoặc 503 khi chưa đủ. Readiness không xác nhận câu trả lời đúng pháp lý.

## Demo nhiều lượt qua terminal

```powershell
.\.venv\Scripts\python.exe -m app.chat_cli --mode sources
```

`/new`: chủ đề mới; `/sources`: trích nguồn; `/lora`: LoRA; `/exit`: thoát. Ba câu hỏi trước được giữ trong RAM để gửi lại làm ngữ cảnh. Web hiện có vẫn gửi lượt hỏi độc lập; không sửa giao diện/kết nối frontend để thêm chức năng mới.

Kịch bản: hỏi `Chạy quá tốc độ 15km/h bị phạt bao nhiêu?`, bổ sung `Xe máy, ngày 01/10/2026`, rồi mở nguồn để đối chiếu. Dùng `/new` trước khi chuyển sang vấn đề khác. Một câu ngoài kho như thủ tục ly hôn phải được từ chối nếu không có nguồn qua grading. Khi chuyển sang `/lora`, đầu ra không đạt gate vẫn bị chặn.

## API

`POST /api/v1/chat/stream` vẫn nhận payload cũ chỉ có question. Ví dụ tùy chọn mới:

```json
{
  "question": "Còn khoản 4 thì sao?",
  "mode": "sources",
  "as_of_date": "2026-10-01",
  "previous_questions": ["Điều 97 Bộ luật Lao động quy định gì?"]
}
```

Mode `sources` hoặc `finetuned`; bỏ qua thì theo cấu hình máy chủ. Tối đa ba câu hỏi trước, mỗi câu 3–2.000 ký tự. Không nhận session ID, đáp án hoặc citation do client khai. Ngày đối chiếu cũng có thể là một ngày đầy đủ, không mơ hồ trong câu hỏi. Bộ lọc chỉ loại văn bản bắt đầu hiệu lực sau mốc này, chưa kiểm chứng hết hiệu lực/sửa đổi.

SSE: `meta`, `node_progress`, `sources`, `citations`, `token`, `error`, `done`. `sources` là hit đã truy xuất; chỉ `citations` sau kiểm tra mới gắn với câu trả lời đã phát. Kết thúc thành công bằng done, lỗi bằng error. Mỗi nguồn có nội dung, metadata, hash tài liệu, hash chunk và retrieved_at để giữ snapshot.

## Dữ liệu và model hiện có

- Kho seed và runtime đã nạp lại: 8 văn bản, 2.556 trích đoạn. Số lượng giảm vì các dòng dẫn được giữ cùng điểm con thay cho chunk dẫn rời; không bỏ văn bản nguồn. Có backup trước khi cập nhật.
- SFT mới: `training/data/prepared-v5`, 6.081 train và 626 validation. Đây là mẫu theo khuôn, chưa có QA được chuyên gia pháp lý duyệt.
- Adapter CPU cũ được giữ nguyên. Cảnh báo về prompt/chunking cũ là phần chất lượng model còn chưa xác nhận, cần được đánh giá lại khi thay prompt hoặc dữ liệu huấn luyện.
- Retrieval development có 8 câu, hit@4 = 7/7 câu có căn cứ, MRR@4 = 0,786 và 1/1 câu ngoài kho trả 0 nguồn. Bộ đã dùng khi phát triển, không phải benchmark độc lập.

## Chuẩn bị train tiếp

```powershell
.\.venv\Scripts\python.exe -m training.prepare_sft --output-dir training/data/prepared-v5
.\.venv\Scripts\python.exe -m training.make_colab_bundle
```

Upload `training/colab_bundle.zip` vào `training/colab_train_lora.ipynb` trên GPU. Notebook chuẩn bị dataset bằng mã mới, rồi train/evaluate. Thời gian phụ thuộc GPU và độ dài nguồn. Adapter hiện có là bản thử nghiệm CPU; cấu hình GPU được cung cấp riêng.

CPU thử nghiệm trong thư mục mới:

```powershell
.\.venv\Scripts\python.exe -m training.train_lora --config training/config.cpu.balanced.json --data-dir training/data/prepared-v5 --output-dir artifacts/legal-lora-v5 --device cpu --threads 4
```

Trainer kiểm tra hash, nhóm train/validation, prompt, chunking và gate trước khi nạp model. Tích lũy gradient/validation loss được tính theo token đáp án; không ghi đè adapter sẵn có nếu thiếu `--overwrite-output`. Chỉ đổi FINETUNED_ADAPTER_PATH sau khi đã kiểm tra adapter mới.

## Chẩn đoán và sao lưu

```powershell
.\.venv\Scripts\python.exe -m app.diagnostics --mode finetuned
.\.venv\Scripts\python.exe -m data.backup
.\.venv\Scripts\python.exe -m training.evaluate_retrieval
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

Diagnostics không sinh đáp án hoặc in secret. Backup SQLite nhất quán, không ghi đè nguồn/backup đã có; nằm ở `artifacts/backups`, bị loại khỏi Git/Docker context. PostgreSQL dùng công cụ backup riêng của PostgreSQL; integration test yêu cầu `TEST_POSTGRES_URL` là DB test riêng.

`AUTO_INGEST_ON_STARTUP=true` tự upsert các JSON chuẩn khi hash đổi; tắt nếu quản lý ingest riêng. `CHAT_STORE_HISTORY=false` mặc định không lưu lịch sử mới; không xóa lịch sử đã tồn tại. Khi bật lưu, chỉ ghi cặp hỏi/đáp thành công và snapshot citation. Nội dung biểu mẫu Word được tạo trong RAM.

Xem [TUTORIAL.md](../TUTORIAL.md) để biết chi tiết thuật toán. Phạm vi hoàn thiện là bản đồ án local; phần kiểm chứng chất lượng sinh câu trả lời và rà soát pháp lý vẫn cần tiếp tục độc lập với các kiểm tra phần mềm.
