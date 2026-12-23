from io import BytesIO
from docx import Document
from docx.shared import Cm, Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from app.schemas.drafting import DraftInput

def create_draft(data: DraftInput) -> BytesIO:
    document = Document()
    section = document.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin = section.bottom_margin = Cm(2)
    section.left_margin, section.right_margin = Cm(3), Cm(2)
    style = document.styles['Normal']
    style.font.name, style.font.size = 'Times New Roman', Pt(13)
    style.paragraph_format.line_spacing = 1.15
    for title in ('CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM', 'Độc lập - Tự do - Hạnh phúc'):
        p = document.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run(title).bold = True
    p = document.add_paragraph(f'{data.place}, ngày {data.signed_date.day:02d} tháng {data.signed_date.month:02d} năm {data.signed_date.year}')
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p = document.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run('ĐƠN KHIẾU NẠI').bold = True
    for label, value in [('Kính gửi', data.recipient), ('Người khiếu nại', data.name), ('Địa chỉ liên hệ', data.address), ('Quyết định / hành vi bị khiếu nại', data.target), ('Nội dung và lý do khiếu nại', data.reason), ('Yêu cầu giải quyết', data.request), ('Tài liệu kèm theo', data.attachments or 'Chưa kê khai')]:
        p = document.add_paragraph()
        p.add_run(label + ': ').bold = True
        p.add_run(value)
    document.add_paragraph('Tôi cam đoan những nội dung trình bày và tài liệu cung cấp là đúng sự thật và chịu trách nhiệm về nội dung đơn này.')
    p = document.add_paragraph('Người làm đơn\n(Ký, ghi rõ họ tên)\n\n\n' + data.name)
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    footer = section.footer.paragraphs[0]
    footer.add_run('BẢN NHÁP — Rà soát thẩm quyền, thời hạn và hồ sơ trước khi nộp.').font.size = Pt(9)
    output = BytesIO()
    document.save(output)
    output.seek(0)
    return output
