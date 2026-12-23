import re

CHUNKING_VERSION = 'legal-v3'

def legal_chunks(content: str) -> list[dict]:
    """Split on legal hierarchy; repeat parent lead-ins to preserve qualifications."""
    chapter = article = title = clause = point = ''
    article_intro, clause_intro, body = [], [], []
    result = []

    def flush():
        if body:
            text = '\n'.join(dict.fromkeys(article_intro + clause_intro + body)).strip()
            result.append(dict(chapter=chapter, article_number=article, article_title=title,
                               clause_number=clause, point=point, content=text, position=len(result)))

    for line in content.splitlines():
        line = line.strip()
        if not line:
            continue
        if re.match(r'^Chương\s+[IVXLCDM\d]+', line):
            flush(); body = []; chapter = line; article = title = clause = point = ''; article_intro = []; clause_intro = []
        elif match := re.match(r'^Điều\s+(\d+[a-zđ]?)\s*[.:]?\s*(.*)', line):
            flush(); article, title = match.groups(); clause = point = ''; article_intro = [line]; clause_intro = []; body = []
        elif match := re.match(r'^(\d+)\.\s+(.+)', line):
            flush(); clause = match[1]; point = ''; clause_intro = [line]; body = [line]
        elif match := re.match(r'^([a-zđ])\)\s+(.+)', line):
            if body != clause_intro:
                flush()
            point = match[1]; body = [line]
        elif match := re.match(r'^\[(\d+)\]\s*(.*)', line):
            flush(); article = 'Đoạn ' + match[1]; title = 'Nhận định của Tòa án'; clause = point = ''; article_intro = []; clause_intro = []; body = [line]
        else:
            body.append(line)
            # A parent lead-in may span several lines. Carry every line into
            # child clauses/points, rather than dropping conditions at a boundary.
            if article and not clause and not point:
                article_intro.append(line)
            elif clause and not point:
                clause_intro.append(line)
    flush()
    if not result:
        raise ValueError('Document contains no ingestible text')
    return result
