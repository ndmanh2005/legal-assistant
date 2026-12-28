# Demo Pháp Điển

Kịch bản khoảng 5–7 phút, chạy trên máy cá nhân. Nên dùng chế độ trích nguồn cho phần trình diễn chính; chỉ chuyển sang LoRA khi cần giới thiệu mô hình thử nghiệm.

## Mở nhanh trên Windows

Sau khi đã cài môi trường, bấm đúp `DEMO-BACKEND.cmd`, rồi `DEMO-WEB.cmd` trong thư mục dự án. Giữ hai cửa sổ đang chạy và mở http://127.0.0.1:3000 trong Chrome. Để dừng, nhấn Ctrl+C ở từng cửa sổ. Backend mặc định chạy chế độ trích nguồn; dùng các lệnh bên dưới nếu muốn đổi chế độ.

## Chuẩn bị trước buổi demo

Mở PowerShell tại thư mục dự án. Nếu đã cài môi trường trên máy này thì không cần chạy lại setup.

```powershell
cd D:\Project\legal_assistant\legaltech-platform\backend
.\setup-chatbot.ps1
.\.venv\Scripts\python.exe -m app.diagnostics --mode sources
```

Diagnostics cần trả `status: ok`, `errors: []`, 8 văn bản và 2.556 trích đoạn. Cảnh báo adapter được train với prompt/chunking cũ liên quan đến mô hình thử nghiệm, không có nghĩa là kho tra cứu bị lỗi.

Chuẩn bị frontend khi còn có Internet:

```powershell
cd D:\Project\legal_assistant\legaltech-platform\frontend
pnpm install --frozen-lockfile
pnpm build
```

Chạy thử toàn bộ kịch bản ít nhất một lần trước buổi trình bày. Không cài thư viện, tải model hoặc train trong lúc demo. Máy hiện tại đã có môi trường; nếu chuyển máy, cần cài lại venv và chuẩn bị model/adapter riêng khi muốn dùng LoRA.

## Khởi động khi lên trình bày

**Terminal 1 — API:**

```powershell
cd D:\Project\legal_assistant\legaltech-platform\backend
.\run-chatbot.ps1 -Mode sources
```

Nếu PowerShell chặn chạy script, dùng trực tiếp:

```powershell
$env:PYTHONUTF8 = '1'
$env:LLM_PROVIDER = 'demo'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Terminal 2 — web:**

```powershell
cd D:\Project\legal_assistant\legaltech-platform\frontend
pnpm start
```

Giữ cả hai terminal đang chạy. Mở các tab:

- Website: http://127.0.0.1:3000
- Kiểm tra sẵn sàng: http://127.0.0.1:8000/ready
- API docs, nếu cần giải thích: http://127.0.0.1:8000/docs

`/ready` cần báo `ready`. PostgreSQL chưa chạy vẫn dùng được SQLite nếu cấu hình cho phép fallback. Không cần Docker cho kịch bản này.

## Trình tự trình bày

| Thời gian | Thao tác | Điểm cần giải thích |
|---|---|---|
| 30–45 giây | Mở trang chủ và thư viện | Hệ thống tra cứu văn bản, dẫn nguồn và hỗ trợ chuẩn bị hồ sơ. Kho demo có phạm vi giới hạn. |
| 1 phút | Tìm `Điều 97 Bộ luật Lao động` | Truy vấn có thể nhận viện dẫn Điều/Khoản. Mở kết quả, xem nguyên văn và liên kết nguồn. |
| 1 phút | Mở Trợ lý, hỏi `Theo khoản 4 Điều 97 Bộ luật Lao động, nội dung trả lương chậm được nêu thế nào?` | Đang chạy chế độ trích nguồn. Chỉ rõ nhãn này, tiến trình truy xuất và thẻ nguồn; không giới thiệu đây là câu trả lời do LoRA sinh. |
| 30–45 giây | Bấm một thẻ nguồn | Kiểm chứng được văn bản, vị trí và nguyên văn của trích đoạn. |
| 30 giây | Hỏi `Thủ tục ly hôn đơn phương gồm những bước nào?` | Minh họa thiếu nguồn trong kho: hệ thống không dùng văn bản chỉ trùng vài từ chung để trả lời. |
| 30 giây | Hỏi `Chạy quá tốc độ 15km/h bị phạt bao nhiêu?` | Chatbot hỏi bổ sung loại phương tiện và thời điểm trước khi đối chiếu. |
| 1 phút | Điền biểu mẫu khiếu nại bằng dữ liệu giả, tải và mở file Word | Đây là bản nháp có thể chỉnh sửa, chưa phải đơn đã được thẩm định. |

Không nhập thông tin thật của người khác để trình diễn biểu mẫu. Có thể dùng tên “Nguyễn Văn An”, địa chỉ “Địa chỉ minh họa”, nội dung “Đề nghị xem xét lại quyết định số 123”.

## Nếu muốn trình diễn hội thoại nhiều lượt

Web hiện xử lý các lượt hỏi độc lập. Để nối câu hỏi bổ sung vào chủ đề trước, mở terminal thứ ba:

```powershell
cd D:\Project\legal_assistant\legaltech-platform\backend
$env:PYTHONUTF8 = '1'
.\.venv\Scripts\python.exe -m app.chat_cli --mode sources
```

Hỏi câu tốc độ ở trên, rồi trả lời `Xe máy, ngày 01/10/2026`. Client gửi lại ngữ cảnh để tìm nguồn. Dùng `/new` khi đổi chủ đề và `/exit` để thoát. Việc tìm được trích đoạn chưa đủ để kết luận mức phạt áp dụng cho vụ việc.

## Nếu thầy hỏi về LoRA

Giới thiệu đúng trạng thái hiện có:

- Base model là Qwen2.5-0.5B-Instruct, adapter hiện tại được train thử trên CPU với 80 mẫu train, 20 mẫu validation, một epoch.
- Bộ dữ liệu chuẩn bị mới có 6.081 mẫu train và 626 validation; chưa phải bộ đã dùng để tạo adapter CPU đang có.
- RAG tìm nguồn; LoRA là thành phần sinh nội dung trong chế độ `finetuned`.
- Câu trả lời được giữ lại để kiểm tra cấu trúc và citation trước khi hiển thị. Nếu không đạt thì bị chặn.
- Kết quả retrieval top 4 đạt 7/7 câu có nguồn trên bộ phát triển nhỏ; không trình bày con số này như độ chính xác pháp lý của chatbot.

Muốn minh họa chế độ LoRA, dừng API bằng Ctrl+C trong terminal 1 rồi chạy:

```powershell
.\run-chatbot.ps1 -Mode finetuned
```

Kiểm tra `/ready`, tải lại trang Trợ lý và thử câu hỏi có nguồn. CPU có thể cần chờ đến giới hạn timeout cấu hình. Nếu câu trả lời bị chặn, giải thích đây là giới hạn hiện tại của adapter; không đổi nhãn phần trích nguồn thành kết quả LoRA. Sau đó có thể quay lại `-Mode sources` để tiếp tục trình bày.

## Lỗi thường gặp

| Hiện tượng | Cách xử lý |
|---|---|
| Website không kết nối được thư viện | Kiểm tra terminal API có dòng đang lắng nghe ở cổng 8000. Nếu có `.env.local` ở frontend, kiểm tra `NEXT_PUBLIC_API_URL=http://127.0.0.1:8000/api/v1`. |
| Cổng 8000 hoặc 3000 đang được dùng | Kiểm tra các terminal đã mở; dừng bản server cũ của mình bằng Ctrl+C rồi chạy lại. |
| `pnpm start` báo chưa có production build | Chạy `pnpm build` trước. Có thể dùng `pnpm dev` nếu cần chạy thử nhanh. |
| `/ready` trả 503 ở chế độ LoRA | Chạy diagnostics, kiểm tra thư viện, cache base model và trọng số adapter. Chế độ trích nguồn không cần các tài nguyên model này. |
| Model báo quá dài hoặc quá thời gian | Thu hẹp câu hỏi tới một Điều/Khoản; tiếp tục demo tra cứu bằng chế độ trích nguồn. |

Kết thúc buổi demo bằng Ctrl+C ở các terminal server. Các kiểm tra phần mềm không thay cho việc kiểm chứng pháp lý bởi người có chuyên môn.
