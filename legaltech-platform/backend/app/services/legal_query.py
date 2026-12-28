"""Parse document references while preserving the distinction between d and đ."""
import re
import unicodedata
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class LegalReferences:
    articles: tuple[str, ...] = ()
    clauses: tuple[str, ...] = ()
    points: tuple[str, ...] = ()
    numbers: tuple[str, ...] = ()
    as_of_date: date | None = None


def parse_references(question: str) -> LegalReferences:
    # Case-fold and compose Unicode; unlike retrieval normalization, keep đ.
    text = unicodedata.normalize('NFC', question.casefold())
    # A follow-up can inherit an article but override the current clause/point.
    parts = text.rsplit('thông tin/câu hỏi bổ sung:', 1)

    patterns = (r'\b(\d+/\d{4}/[\w-]+|\d+/vbhn-[\w-]+)\b',
                r'\b(?:điều|dieu)\s+(\d+[a-zđ]?)\b',
                r'\b(?:khoản|khoan)\s+(\d+)\b',
                r'\b(?:điểm|diem)\s+([a-zđ])\b')
    result = []
    parent_changed = False
    for pattern in patterns:
        current = tuple(dict.fromkeys(re.findall(pattern, parts[-1])))
        inherited = tuple(dict.fromkeys(re.findall(pattern, parts[0]))) if len(parts) > 1 else ()
        result.append(current or (() if parent_changed else inherited))
        parent_changed = parent_changed or bool(current)
    numbers, articles, clauses, points = result
    return LegalReferences(articles, clauses, points, numbers, incident_date(question))


def incident_date(question: str) -> date | None:
    """Use only an unambiguous complete date; document numbers are not dates."""
    candidates = []
    for day, month, year in re.findall(r'\b(\d{1,2})[/.-](\d{1,2})[/.-]((?:19|20)\d{2})\b', question):
        try:
            candidates.append(date(int(year), int(month), int(day)))
        except ValueError:
            pass
    for year, month, day in re.findall(r'\b((?:19|20)\d{2})-(\d{2})-(\d{2})\b', question):
        try:
            candidates.append(date(int(year), int(month), int(day)))
        except ValueError:
            pass
    unique = set(candidates)
    return next(iter(unique)) if len(unique) == 1 else None
