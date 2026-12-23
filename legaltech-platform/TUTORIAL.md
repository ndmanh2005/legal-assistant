# Kiến trúc và vận hành Pháp Điển

Tài liệu mô tả mã hiện tại: chunking legal-v3, SFT v5 và citation gate v2. Các artifact train/evaluation cũ được giữ làm lịch sử, không tự xem là kết quả của mã mới.

## Luồng ứng dụng

```text
Next.js hoặc chat_cli
  -> FastAPI /api/v1/chat/stream
  -> kiểm tra câu hỏi và ngữ cảnh tối đa ba lượt
  -> định tuyến chủ đề bằng từ khóa
  -> hỏi lại dữ kiện cần thiết hoặc lập kế hoạch truy xuất
  -> lọc số hiệu, Điều/Khoản/Điểm, ngày đối chiếu
  -> SQLite BM25 hoặc PostgreSQL FTS, vector thực tùy chọn
  -> RRF, chấm liên quan và rerank
  -> nguồn trích xuất hoặc model nền + LoRA local
  -> kiểm tra cấu trúc/citation
  -> SSE tới client
```

Các nhãn trợ lý giao thông/lao động/việc làm/khiếu nại là định tuyến xác định vào cùng một model; không phải nhiều mô hình hay các agent độc lập. `retrieval.py` là đường truy xuất dùng chung cho runtime và evaluation.

## Chia đoạn pháp luật

`data/chunking.py` nhận Chương, Điều, Khoản, Điểm và các Đoạn án lệ. Mỗi chunk giữ metadata vị trí, phần dẫn Điều và Khoản. Dòng dẫn nhiều dòng được lặp cùng các điểm con để không mất điều kiện/ngoại lệ khi truy xuất riêng một điểm.

`CHUNKING_VERSION` tham gia hash ingest và metadata dataset. Khi thay thuật toán, seed/runtime cần nạp lại và dữ liệu SFT cần chuẩn bị lại. Ingest mặc định upsert các JSON chuẩn khi API khởi động; mỗi văn bản được cập nhật trong transaction. Chỉ thay tài liệu sau khi tạo đủ vector của toàn bộ các chunk; batch thiếu hoặc sai kích thước sẽ bị chặn.

URL nguồn phải là HTTP(S) tuyệt đối. JSON vẫn có thể chứa giới hạn trích xuất hoặc nguồn lịch sử; hash không xác nhận nội dung đang có hiệu lực. Nguồn PDF có thể lẫn chú thích, cần người rà soát khi áp dụng pháp luật.

## Phân tích truy vấn và tìm kiếm

- Chuẩn hóa phục vụ tìm từ: viết thường, bỏ dấu, đ thành d và tách từ theo ký tự từ.
- Phân tích viện dẫn dùng chuỗi Unicode gốc đã chuẩn hóa NFC, giữ phân biệt d và đ. Nhận số hiệu thông thường và VBHN; nhiều Điều cần được ghi rõ tiền tố cho từng Điều.
- Với câu tiếp nối, một Điều mới không kế thừa Khoản/Điểm của Điều cũ. Chủ đề mới có thể tách khỏi ngữ cảnh cũ; client cũng có lệnh `/new`.
- `as_of_date` hoặc một ngày đầy đủ, không mơ hồ trong câu hỏi chỉ dùng để loại nguồn bắt đầu hiệu lực sau mốc đối chiếu. Không tự xác nhận hết hiệu lực, sửa đổi hay điều khoản chuyển tiếp.

SQLite dùng BM25 với k1=1,5; b=0,75; IDF dương `log(1 + (N-df+0.5)/(df+0.5))`. Tần suất từ bão hòa và chuẩn hóa độ dài giúp hạn chế văn bản dài lặp từ lấn át đoạn ngắn phù hợp. Không thêm thư viện mô hình để chạy thuật toán này. Tham khảo cách tổ chức BM25 của [rank_bm25](https://github.com/dorianbrown/rank_bm25); bản trong dự án dùng IDF làm trơn dương.

PostgreSQL dùng TSVECTOR simple và GIN trên nội dung bỏ dấu, chưa phải tokenizer tiếng Việt chuyên dụng. Nhánh vector thực dùng pgvector cosine/HNSW. Ollama/OpenAI embedding là tùy chọn riêng của người vận hành; không phải model sinh câu trả lời. Vector được kiểm tra số lượng, kích thước, số hữu hạn và chuẩn hóa đơn vị; vector dưới 1.536 chiều được đệm 0. SQLite tính cosine có chuẩn hóa cả vector lưu cũ.

Vector `mock-hash-v1` được giữ để tương thích dữ liệu demo nhưng **không dùng làm nhánh semantic hoặc phiếu RRF thứ hai**. Truy xuất mock không tải cột vector lớn từ SQLite. SQLite giới hạn 10.000 ứng viên kho và có cảnh báo nếu vượt; dùng PostgreSQL khi mở rộng.

Mỗi nhánh lấy tối đa 50 ứng viên. RRF cộng `1/(60+rank)` và chuẩn hóa theo điểm tối đa của số nhánh hoạt động. Điểm này là điểm xếp hạng, không phải xác suất trả lời đúng. Reranker kết hợp thứ hạng và độ phủ từ khóa, kèm điều kiện về cụm chủ đề; vẫn có thể bỏ sót cách diễn đạt khác nghĩa tương tự.

Câu hỏi gốc được tìm trước. Nếu không còn hit qua grading, mới thử từ khóa mở rộng và luôn chấm lại theo câu hỏi gốc. Snapshot hit lưu nguyên văn, metadata, hash tài liệu, hash chunk và thời điểm truy xuất. ID chunk thay khi nội dung/vị trí thay; snapshot giữ căn cứ đã dùng nhưng không thay cho kho quản lý mọi phiên bản luật.

## Sinh câu trả lời và SSE

Backend chỉ nạp đúng model nền/revision trong manifest và adapter đã cấu hình. Inference dùng file local, không âm thầm tải model trong yêu cầu chat. `training.prepare_runtime` tải trước model vào cache của tài khoản chạy API. Artifact ready, base cached và model loaded là ba trạng thái riêng.

Mỗi process chỉ sinh một yêu cầu tại một thời điểm. Yêu cầu thứ hai bị từ chối thay vì xếp hàng chờ không giới hạn. Timeout và hủy request bật stopping criterion cho thread sinh. Nếu context vượt token budget, backend yêu cầu thu hẹp câu hỏi, không tự cắt mất điều kiện trong nguồn.

Output được giữ lại đến khi kiểm tra xong, rồi mới phát sự kiện token. SSE cung cấp tiến trình trong khi chờ; đây không phải giải mã token trực tiếp ra màn hình. Gate yêu cầu ba mục đúng thứ tự và citation hợp lệ trong từng đoạn. Câu từ chối không citation chỉ được chấp nhận theo mẫu cố định. Nhãn chỉ được bổ sung khi đoạn khớp toàn bộ nguồn, có thể bỏ tiêu đề Điều; không suy diễn citation cho câu diễn giải.

Gate chưa kiểm chứng mọi kết luận pháp lý. Adapter CPU cũ có thể không đạt gate; cơ chế chặn vẫn giữ nguyên. Chế độ `sources` phải được chọn rõ và hiển thị rằng không dùng AI để sinh câu trả lời.

## Huấn luyện và đánh giá

`prepare_sft.py` chia nhóm theo số hiệu và Điều, giữ các nhóm nguồn evaluation ngoài train. Distractor chỉ lấy từ cùng split; pool nhỏ không tạo vòng lặp vô hạn. Câu hỏi benchmark ngoài corpus bị loại khỏi train. QA curated phải có source_text thuộc đúng Điều/Khoản/Điểm và URL/trạng thái nguồn khớp JSON.

Trước khi tải model, trainer kiểm tra hash file, phiên bản chunking/gate, hash prompt, trùng ID, chồng nhóm train/validation và định dạng/citation của target. Dữ liệu chủ yếu là QA sinh theo khuôn; không ghi nhận người rà soát giả.

Loss chỉ tính trên token đáp án, prompt bị mask -100. Tích lũy gradient dùng tỷ lệ số token được giám sát của mỗi microbatch trên tổng token trong cửa sổ cập nhật; cửa sổ cuối ngắn vẫn có tổng trọng số 1. Validation loss cũng lấy trung bình theo token. Với AMP, bước optimizer bị bỏ qua do overflow không làm scheduler tiến lên. Loss không hữu hạn hoặc không có optimizer update thành công sẽ không được phát hành như một lượt train hợp lệ.

Trainer không ghi đè adapter sẵn có nếu chưa có `--overwrite-output`. Nên luôn dùng output-dir mới để giữ thực nghiệm cũ. Notebook GPU và bundle chứa các thành phần cần thiết để huấn luyện và đánh giá.

`evaluate_retrieval` dùng đúng hàm runtime, không đưa nguồn đáp án vào truy vấn. Bộ hiện tại có 8 câu đã dùng để phát triển bộ lọc, vì vậy kết quả không phải đánh giá độc lập. `evaluate.py` so sánh generation với cùng gold context giữa base và LoRA, đo riêng khả năng sinh; không thay cho đánh giá end-to-end. Artifact mới ghi hash prompt/manifest và phiên bản chunking/gate để tránh hiển thị nhầm kết quả cũ như kết quả runtime hiện tại.

## Vận hành local

- `setup-chatbot.ps1`: tạo/sửa venv, giữ `.env` riêng, cài thư viện khóa phiên bản, migrate và ingest.
- `run-chatbot.ps1`: chạy nguồn hoặc LoRA; khi dừng trả lại thư mục/biến môi trường đã có.
- `python -m app.diagnostics`: kiểm tra nguồn đã nạp, tài nguyên model và dữ liệu huấn luyện; không sinh câu trả lời.
- `/health`: trạng thái; `/ready`: DB, dữ liệu và tài nguyên model đủ để phục vụ hay chưa, không phải xác nhận chất lượng đầu ra.
- `python -m data.backup`: snapshot SQLite bằng API backup, đóng handle trước khi đổi tên trên Windows; không ghi đè nguồn/backup đã có.

SQLite bật khóa ngoại ngay từ kết nối đầu tiên và có busy timeout. Kết nối DB có timeout, có thể cấm fallback bằng cấu hình. PostgreSQL integration chỉ dùng DB test riêng qua `TEST_POSTGRES_URL`. Dockerfile API khóa thư viện nhưng không tự cài/tải model LoRA; setup model local được hướng dẫn trong CHATBOT.md. Docker Compose hiện quản lý PostgreSQL, không tuyên bố đã triển khai toàn ứng dụng production.

Mặc định không lưu lịch sử chat mới. Khi bật, chỉ lưu cặp hỏi/đáp thành công và snapshot citation; dữ liệu từ biểu mẫu Word được xuất trong RAM. Chưa triển khai đăng nhập/phân quyền, quản lý tenant và xác minh pháp lý bởi chuyên gia; những phần đó nằm ngoài phạm vi bản đồ án chạy trên máy.
