# Chatbot: cấu hình và API

Các lệnh dưới đây chạy tại thư mục `legaltech-platform/backend`.

## Khởi động

```powershell
.\setup-chatbot.ps1
.\run-chatbot.ps1 -Mode sources
```

Nếu PowerShell chặn script, dùng Python trong môi trường ảo đã cài:

```powershell
$env:PYTHONUTF8 = '1'
$env:LLM_PROVIDER = 'demo'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

`LLM_PROVIDER=demo` tương ứng chế độ trích nguồn, không gọi mô hình sinh. Chế độ `finetuned` cần mô hình nền và adapter LoRA theo cấu hình `.env`.

```powershell
.\setup-chatbot.ps1 -WithModel -DownloadModel
.\run-chatbot.ps1 -Mode finetuned
```

Mô hình nền được tải vào cache của tài khoản chạy API. Trọng số không nằm trong repository; khi chuyển máy cần chuẩn bị lại tài nguyên. Backend không tự tải mô hình trong yêu cầu chat và không chuyển sang bộ sinh khác khi xảy ra lỗi.

## Client dòng lệnh

```powershell
.\.venv\Scripts\python.exe -m app.chat_cli --mode sources
```

Các lệnh: `/new` bắt đầu chủ đề mới, `/sources` chọn trích nguồn, `/lora` chọn LoRA, `/exit` thoát. Client giữ tối đa ba câu hỏi trước trong RAM để gửi làm ngữ cảnh. Giao diện web hiện gửi các lượt hỏi độc lập.

## API hỏi đáp

`POST /api/v1/chat/stream`:

```json
{
  "question": "Khoản 4 Điều 97 Bộ luật Lao động quy định gì?",
  "mode": "sources",
  "as_of_date": "2026-10-01",
  "previous_questions": []
}
```

Chỉ `question` là bắt buộc. Mỗi câu dài 3–2.000 ký tự; `previous_questions` nhận tối đa ba câu. `mode` nhận `sources` hoặc `finetuned`, mặc định theo cấu hình máy chủ. `as_of_date` lọc các văn bản bắt đầu hiệu lực không muộn hơn ngày đối chiếu; chưa kiểm chứng đầy đủ sửa đổi và hết hiệu lực.

Phản hồi dùng SSE:

| Sự kiện | Nội dung |
|---|---|
| `meta` | Chế độ, trạng thái truy xuất và cảnh báo |
| `node_progress` | Tiến trình từng bước |
| `sources` | Các trích đoạn tìm được |
| `citations` | Các nguồn gắn với câu trả lời được phát |
| `token` | Một phần nội dung phản hồi |
| `done` | Hoàn tất yêu cầu |
| `error` | Yêu cầu lỗi hoặc bản nháp bị chặn |

Mỗi nguồn chứa nội dung, metadata, hash văn bản, hash trích đoạn và thời điểm truy xuất. Trong chế độ sinh, backend kiểm tra toàn bộ bản nháp trước khi phát các phần nội dung qua SSE.

## Trạng thái và lưu trữ

- `GET /health`: trạng thái dữ liệu, tài nguyên mô hình và phiên bản đánh giá.
- `GET /ready`: trả 200 khi đủ tài nguyên phục vụ chế độ hiện tại, 503 khi thiếu. Trạng thái này không đo chất lượng câu trả lời.
- `AUTO_INGEST_ON_STARTUP=true`: cập nhật các JSON nguồn khi hash thay đổi.
- `CHAT_STORE_HISTORY=false`: không lưu lịch sử mới. Khi bật, chỉ lưu lượt hỏi/đáp thành công cùng snapshot nguồn.

Tệp Word từ biểu mẫu được tạo trong RAM. Lệnh sao lưu SQLite: `python -m data.backup`.

## Huấn luyện

```powershell
.\.venv\Scripts\python.exe -m training.prepare_sft --output-dir training/data/prepared-v5
.\.venv\Scripts\python.exe -m training.train_lora --config training/config.cpu.balanced.json --data-dir training/data/prepared-v5 --output-dir artifacts/legal-lora-v5 --device cpu --threads 4
```

Cấu hình CPU giới hạn số mẫu theo tệp cấu hình. Dùng cấu hình GPU và notebook trong `training` cho các lượt lớn hơn. Trainer kiểm tra hash, nhóm dữ liệu, prompt và định dạng đáp án trước khi nạp mô hình. Loss tính trên token đáp án; tích lũy gradient được lấy trọng số theo số token được giám sát.

Adapter đã tồn tại được bảo vệ khỏi ghi đè; tùy chọn `--overwrite-output` cho phép ghi đè khi cần. Chỉ thay `FINETUNED_ADAPTER_PATH` sau khi đánh giá adapter mới.

Kiến trúc và thuật toán được mô tả tại [ARCHITECTURE.md](../docs/ARCHITECTURE.md).
