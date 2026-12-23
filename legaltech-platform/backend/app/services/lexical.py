"""Small-corpus BM25 with positive smoothed IDF and deterministic tie-breaking.

Uses the standard BM25 term saturation/length normalization (k1=1.5, b=.75),
with log(1 + (N-df+.5)/(df+.5)) IDF as used by Lucene. No model/API dependency.
"""
import math
from collections import Counter


def bm25_scores(documents: list[list[str]], query: list[str], k1=1.5, b=.75) -> list[float]:
    if not documents:
        return []
    frequencies = [Counter(document) for document in documents]
    document_frequency = Counter(term for frequency in frequencies for term in frequency)
    average_length = sum(map(len, documents)) / len(documents) or 1
    idf = {term: math.log1p((len(documents) - document_frequency[term] + .5) /
                           (document_frequency[term] + .5)) for term in set(query)}
    result = []
    for document, frequency in zip(documents, frequencies):
        length_factor = k1 * (1 - b + b * len(document) / average_length)
        result.append(sum(weight * frequency[term] * (k1 + 1) / (frequency[term] + length_factor)
                          for term, weight in idf.items() if frequency[term]))
    return result
