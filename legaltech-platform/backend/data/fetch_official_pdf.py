"""Download and extract a source PDF published by the Government document portal."""
import hashlib
from io import BytesIO
import json
import re
import time
from pathlib import Path

import httpx
from pypdf import PdfReader

ROOT = Path(__file__).parent
RAW = ROOT / "raw"
SOURCES_DIR = ROOT / "sources"

SOURCES = {
    "28/VBHN-VPQH": {
        "filename": "luat_khieu_nai_28_vbhn_vpqh_2026.json",
        "pdf_filename": "luat_khieu_nai_28_vbhn_vpqh_2026.pdf",
        "title": "Văn bản hợp nhất 28/VBHN-VPQH năm 2026: Luật Khiếu nại",
        "number": "28/VBHN-VPQH",
        "issuer": "Văn phòng Quốc hội",
        "effective_date": "2026-07-01",
        "effective_status": "Văn bản hợp nhất công bố ngày 13/03/2026, có ghi nhận sửa đổi theo Luật 136/2025/QH15 hiệu lực 01/07/2026. Một số điều/chương lịch sử có chú thích hết hiệu lực; phải đọc chú thích và phạm vi áp dụng trước khi viện dẫn.",
        "document_type": "Văn bản hợp nhất",
        "source_url": "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/3/28-vbhn-vpqh.pdf",
        "source_metadata_url": "https://vanban.chinhphu.vn/?classid=0&docid=217201&pageid=27160",
        "required_markers": ["Điều 1.", "Điều 70."],
        "minimum_chars": 20_000,
        "note": "Trích xuất văn bản từ PDF chính thức bằng pypdf, giữ ngắt trang và ngắt dòng, không diễn giải. PDF có chú thích sửa đổi và hết hiệu lực; nội dung trích xuất có thể lẫn chú thích cuối trang nên cần đối chiếu PDF gốc trước khi dùng trong vụ việc thực tế.",
    },
}


def extract_pdf(data: bytes, spec: dict) -> tuple[str, int]:
    reader = PdfReader(BytesIO(data))
    pages = []
    for page_number, page in enumerate(reader.pages, start=1):
        page_text = page.extract_text() or ""
        page_text = page_text.replace("\x00", "")
        page_text = re.sub(r"[ \t]+", " ", page_text)
        if page_text.strip():
            pages.append(f"[Trang PDF {page_number}]\n{page_text.strip()}")
    text = "\n\n".join(pages)
    if len(text) < spec["minimum_chars"]:
        raise ValueError(f"PDF text extraction too short: {len(text)} characters")
    for marker in spec["required_markers"]:
        if marker not in text:
            raise ValueError(f"Expected legal marker not found in extracted PDF: {marker}")
    return text, len(reader.pages)


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    SOURCES_DIR.mkdir(parents=True, exist_ok=True)
    headers = {"User-Agent": "LegalTechStudentResearch/1.0 (official legal text extraction)"}
    with httpx.Client(timeout=90, follow_redirects=True, headers=headers) as client:
        for number, spec in SOURCES.items():
            response = client.get(spec["source_url"])
            response.raise_for_status()
            if "pdf" not in response.headers.get("content-type", "").lower():
                raise ValueError(f"Expected PDF for {number}")
            pdf_bytes = response.content
            content, page_count = extract_pdf(pdf_bytes, spec)
            digest = hashlib.sha256(pdf_bytes).hexdigest()
            (SOURCES_DIR / spec["pdf_filename"]).write_bytes(pdf_bytes)
            record = {
                key: value for key, value in spec.items()
                if key not in {"filename", "pdf_filename", "required_markers", "minimum_chars"}
            }
            record.update({
                "content": content,
                "source_sha256": digest,
                "retrieved_at": time.strftime("%Y-%m-%d", time.gmtime()),
                "source_format": "PDF",
                "source_page_count": page_count,
            })
            (RAW / spec["filename"]).write_text(
                json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            print(f"{number}: {page_count} pages, {len(content)} chars, sha256={digest}")


if __name__ == "__main__":
    main()
