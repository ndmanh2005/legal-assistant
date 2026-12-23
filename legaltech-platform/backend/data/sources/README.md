# Nguồn và trạng thái dữ liệu pháp luật

## Văn bản lấy từ nguồn chính thức

- `../raw/nghi_dinh_168_2024.json`: Nghị định 168/2024/NĐ-CP, toàn văn từ [Cổng Chính sách Chính phủ](https://xaydungchinhsach.chinhphu.vn/toan-van-nghi-dinh-168-2024-nd-cp-quy-dinh-xu-phat-vi-pham-hanh-chinh-ve-trat-tu-atgt-duong-bo-119241231164556785.htm). Metadata và ngày hiệu lực 01/01/2025 đối chiếu [Cổng văn bản Chính phủ](https://vanban.chinhphu.vn/?docid=212167&pageid=27160).
- `../raw/luat_viec_lam_74_2025.json`: Luật Việc làm 74/2025/QH15, toàn văn từ [Cổng Chính sách Chính phủ](https://xaydungchinhsach.chinhphu.vn/toan-van-luat-viec-lam-119250711173403835.htm); hiệu lực 01/01/2026 theo [metadata chính thức](https://vanban.chinhphu.vn/?classid=1&docid=214560&pageid=27160).
- `../raw/luat_trat_tu_an_toan_giao_thong_36_2024.json`: Luật Trật tự, an toàn giao thông đường bộ 36/2024/QH15, toàn văn từ [Cổng Chính sách Chính phủ](https://xaydungchinhsach.chinhphu.vn/toan-van-luat-trat-tu-an-toan-giao-thong-duong-bo-119240909105718285.htm); hiệu lực chung 01/01/2025 theo [metadata chính thức](https://vanban.chinhphu.vn/?docid=211194&pageid=27160). Điều 10 khoản 3 có mốc hiệu lực riêng nêu trong luật.
- `../raw/nghi_dinh_293_2025_luong_toi_thieu.json`: Nghị định 293/2025/NĐ-CP về lương tối thiểu, toàn văn từ [Cổng Chính sách Chính phủ](https://xaydungchinhsach.chinhphu.vn/nghi-dinh-so-293-2025-nd-cp-quy-dinh-muc-luong-toi-thieu-doi-voi-nguoi-lao-dong-lam-viec-theo-hop-dong-lao-dong-119251110172808433.htm); hiệu lực 01/01/2026 theo [metadata chính thức](https://vanban.chinhphu.vn/?docid=215832&pageid=27160).
- `../raw/luat_khieu_nai_28_vbhn_vpqh_2026.json`: Văn bản hợp nhất 28/VBHN-VPQH, trích từ PDF chính thức do [Cổng văn bản Chính phủ phát hành](https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/3/28-vbhn-vpqh.pdf), metadata [tại đây](https://vanban.chinhphu.vn/?classid=0&docid=217201&pageid=27160). PDF 33 trang được giữ tại thư mục này; bản hợp nhất bao gồm chú thích sửa đổi theo Luật 136/2025/QH15 có hiệu lực 01/07/2026 và đánh dấu một số nội dung lịch sử đã hết hiệu lực.

`python -m data.fetch_official_sources` tải lại các trang HTML đã khai báo trong mã, kiểm tra heading bắt buộc, giữ URL, ngày tải và SHA-256 HTML trong JSON. `python -m data.fetch_official_pdf` tải PDF chính thức, trích text bằng pypdf và lưu SHA-256, số trang cùng bản PDF gốc. Những lệnh này chỉ tải nguồn đã khai báo; bộ crawl tổng quát riêng yêu cầu manifest, selector, HTTPS và robots.txt.

## Dữ liệu mẫu có giới hạn

- `traffic.pdf` và `traffic.txt`: Công báo Chính phủ, Nghị định 100/2019/NĐ-CP bản gốc. JSON chỉ giữ trích đoạn mẫu lịch sử; không dùng làm mức phạt hiện hành.
- `case.pdf` và `case.txt`: Án lệ 38/2020/AL từ TANDTC. PDF nguồn có lỗi nhận dạng ở một số chữ; cần đối chiếu bản gốc.
- `../raw/bo_luat_lao_dong_2019.json`: trích Điều 94, 97 để demo, không phải toàn văn Bộ luật.

Mỗi file JSON lưu URL, metadata, ngày tải và hash của dữ liệu nguồn khi có thể lấy được. Hash kiểm chứng tính nhất quán của byte/HTML nguồn; nó không chứng minh nội dung hiện hành. Trước khi áp dụng cho vụ việc thực tế cần đối chiếu văn bản sửa đổi, hiệu lực theo điều khoản và văn bản hướng dẫn.
