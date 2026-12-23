"""Fetch full-text legal sources published by the Vietnamese Government portal.

The downloaded pages are the official full-text pages linked by
vanban.chinhphu.vn. Only their h3/h4 article headings and paragraph text are
kept; unrelated news, menus, and recommendations are excluded. Raw source
HTML is not committed. The canonical URL and source HTML SHA-256 are recorded
in each normalized JSON file for provenance.
"""
import hashlib
import json
import re
import sys
import time
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

ROOT = Path(__file__).parent
RAW = ROOT / "raw"
SOURCES = {
    "168/2024/NĐ-CP": {
        "filename": "nghi_dinh_168_2024.json",
        "title": "Nghị định 168/2024/NĐ-CP về xử phạt vi phạm giao thông đường bộ",
        "issuer": "Chính phủ",
        "effective_date": "2025-01-01",
        "effective_status": "Ngày hiệu lực theo metadata Cổng TTĐT Chính phủ; cần rà soát văn bản sửa đổi trước khi tư vấn vụ việc thực tế.",
        "document_type": "Nghị định",
        "source_url": "https://xaydungchinhsach.chinhphu.vn/toan-van-nghi-dinh-168-2024-nd-cp-quy-dinh-xu-phat-vi-pham-hanh-chinh-ve-trat-tu-atgt-duong-bo-119241231164556785.htm",
        "source_metadata_url": "https://vanban.chinhphu.vn/?docid=212167&pageid=27160",
        "minimum_chars": 100_000,
        "required_articles": ["Điều 6.", "Điều 7."],
        "ending_prefix": "Mức phạt người điều khiển xe ô tô vi phạm quy tắc giao thông đường bộ từ 1/1/2025",
    },
    "74/2025/QH15": {
        "filename": "luat_viec_lam_74_2025.json",
        "title": "Luật Việc làm 74/2025/QH15",
        "issuer": "Quốc hội",
        "effective_date": "2026-01-01",
        "effective_status": "Ngày hiệu lực theo metadata Cổng TTĐT Chính phủ; cần rà soát văn bản sửa đổi trước khi tư vấn vụ việc thực tế.",
        "document_type": "Luật",
        "source_url": "https://xaydungchinhsach.chinhphu.vn/toan-van-luat-viec-lam-119250711173403835.htm",
        "source_metadata_url": "https://vanban.chinhphu.vn/?classid=1&docid=214560&pageid=27160",
        "minimum_chars": 30_000,
        "required_articles": ["Điều 38.", "Điều 39."],
        "ending_prefix": "Những nội dung của Luật Việc làm",
    },
    "36/2024/QH15": {
        "filename": "luat_trat_tu_an_toan_giao_thong_36_2024.json",
        "title": "Luật Trật tự, an toàn giao thông đường bộ 36/2024/QH15",
        "issuer": "Quốc hội",
        "effective_date": "2025-01-01",
        "effective_status": "Có hiệu lực từ 01/01/2025 theo metadata Cổng TTĐT Chính phủ; cần rà soát văn bản sửa đổi và quy định hướng dẫn trước khi tư vấn vụ việc thực tế.",
        "document_type": "Luật",
        "source_url": "https://xaydungchinhsach.chinhphu.vn/toan-van-luat-trat-tu-an-toan-giao-thong-duong-bo-119240909105718285.htm",
        "source_metadata_url": "https://vanban.chinhphu.vn/?docid=211194&pageid=27160",
        "minimum_chars": 80_000,
        "required_articles": ["Điều 12.", "Điều 88."],
        "ending_prefix": "Những điểm mới của Luật Trật tự, an toàn giao thông đường bộ 2024",
    },
    "293/2025/NĐ-CP": {
        "filename": "nghi_dinh_293_2025_luong_toi_thieu.json",
        "title": "Nghị định 293/2025/NĐ-CP quy định mức lương tối thiểu",
        "issuer": "Chính phủ",
        "effective_date": "2026-01-01",
        "effective_status": "Có hiệu lực từ 01/01/2026 theo metadata Cổng TTĐT Chính phủ; dữ liệu vùng lương cần đối chiếu nơi làm việc cụ thể và văn bản sửa đổi sau thời điểm trích xuất.",
        "document_type": "Nghị định",
        "source_url": "https://xaydungchinhsach.chinhphu.vn/nghi-dinh-so-293-2025-nd-cp-quy-dinh-muc-luong-toi-thieu-doi-voi-nguoi-lao-dong-lam-viec-theo-hop-dong-lao-dong-119251110172808433.htm",
        "source_metadata_url": "https://vanban.chinhphu.vn/?docid=215832&pageid=27160",
        "minimum_chars": 4_000,
        "required_articles": ["Điều 3.", "Điều 5."],
        "ending_prefix": "Đề xuất MỨC LƯƠNG TỐI THIỂU VÙNG từ 1/1/2026",
    },
}


def extract(html: bytes, spec: dict) -> tuple[str, str]:
    soup = BeautifulSoup(html, "html.parser")
    content = soup.select_one(".detail-content")
    if content is None:
        raise ValueError("Official page content selector did not match")

    # Paragraph and heading boundaries carry legal hierarchy. Concatenate the
    # inline spans within each paragraph: these pages sometimes split one word
    # between spans (for example `m` + `à`), where get_text(' ') would add a
    # false space and corrupt the statutory wording.
    lines = []
    for node in content.find_all(["h2", "h3", "h4", "p"]):
        value = re.sub(r"\s+", " ", node.get_text("", strip=False)).strip()
        if value:
            lines.append(value)
    ending = next((i for i, line in enumerate(lines) if line.startswith(spec["ending_prefix"])), None)
    if ending is None:
        raise ValueError(f"Related-content boundary not found: {spec['ending_prefix']}")
    lines = lines[:ending]
    text = "\n".join(lines)
    if len(text) < spec["minimum_chars"]:
        raise ValueError(f"Extracted only {len(text)} characters; expected at least {spec['minimum_chars']}")
    for article in spec["required_articles"]:
        if article not in text:
            raise ValueError(f"Required article heading missing: {article}")
    return text, hashlib.sha256(html).hexdigest()


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    RAW.mkdir(parents=True, exist_ok=True)
    headers = {"User-Agent": "LegalTechStudentResearch/1.0 (source attribution in project data)"}
    with httpx.Client(timeout=60, follow_redirects=True, headers=headers) as client:
        for number, spec in SOURCES.items():
            response = client.get(spec["source_url"])
            response.raise_for_status()
            if "text/html" not in response.headers.get("content-type", ""):
                raise ValueError(f"Expected HTML for {number}")
            text, source_sha256 = extract(response.content, spec)
            record = {
                key: value for key, value in spec.items()
                if key not in {"filename", "minimum_chars", "required_articles", "ending_prefix"}
            }
            record["number"] = number
            record["content"] = text
            record["source_sha256"] = source_sha256
            record["retrieved_at"] = time.strftime("%Y-%m-%d", time.gmtime())
            record["note"] = (
                "Trích h2/h3/h4 và đoạn p từ trang toàn văn chính thức; giữ ranh giới đoạn, "
                "chuẩn hóa khoảng trắng, không diễn giải. SHA-256 là của HTML phản hồi; "
                "đối chiếu source_metadata_url để kiểm tra số hiệu/ngày hiệu lực."
            )
            (RAW / spec["filename"]).write_text(
                json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            print(f"{number}: {len(text)} characters; html_sha256={source_sha256}")
            time.sleep(1)


if __name__ == "__main__":
    main()
