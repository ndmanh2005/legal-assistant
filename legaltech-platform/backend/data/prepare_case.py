"""Recreate the case sample from the archived official PDF extraction."""
import json
from pathlib import Path

root = Path(__file__).parent
case = (root / 'sources/case.txt').read_text(encoding='utf-8')
excerpt = case.rsplit('NỘI DUNG ÁN LỆ', 1)[1].strip().strip('“').rstrip('” .\n')
data = dict(number='38/2020/AL', title='Án lệ 38/2020/AL về yêu cầu đòi tài sản đã được phân chia bằng bản án', issuer='Tòa án nhân dân tối cao', effective_date='2020-11-15', effective_status='Án lệ mẫu — chưa xác minh tình trạng áp dụng hiện tại', document_type='Án lệ', source_url='https://anle.toaan.gov.vn/webcenter/ShowProperty?nodeId=%2FUCMServer%2FTAND144391', note='Trích nội dung án lệ từ PDF của TANDTC; chỉ chuẩn hóa khoảng trắng. Tên file 01 là số thứ tự mẫu, không phải án lệ 01/2016/AL.', content=' '.join(excerpt.split()))
(root / 'raw/an_le_mau_01.json').write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
