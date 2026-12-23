import hashlib
import math
import re
import unicodedata
from openai import AsyncOpenAI
import httpx
from app.core.config import settings

def normalize(text: str) -> str:
    text = unicodedata.normalize('NFD', text.lower().replace('đ', 'd'))
    return ' '.join(re.findall(r'\w+', ''.join(c for c in text if unicodedata.category(c) != 'Mn')))

def mock_embedding(text: str) -> list[float]:
    vector = [0.0] * 1536
    words = normalize(text).split()
    for word in words + [' '.join(words[i:i+2]) for i in range(len(words)-1)]:
        index = int.from_bytes(hashlib.sha256(word.encode()).digest()[:4], 'big') % 1536
        vector[index] += 1
    norm = math.sqrt(sum(x*x for x in vector)) or 1
    return [x/norm for x in vector]

def model_id() -> str:
    return 'mock-hash-v1' if settings.embedding_mode == 'mock' else f'{settings.embedding_mode}:{settings.embedding_model}:1536'


def normalize_vectors(vectors, expected_count):
    if not isinstance(vectors, list) or len(vectors) != expected_count:
        raise ValueError('Embedding count mismatch')
    normalized = []
    for vector in vectors:
        if not isinstance(vector, (list, tuple)) or not 0 < len(vector) <= 1536:
            raise ValueError('Embedding dimension mismatch')
        if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) for value in vector):
            raise ValueError('Embedding contains invalid numbers')
        norm = math.sqrt(sum(value * value for value in vector))
        if not norm:
            raise ValueError('Embedding must not be a zero vector')
        normalized.append([value / norm for value in vector] + [0.0] * (1536 - len(vector)))
    return normalized

async def embed(texts: list[str]) -> list[list[float]]:
    if settings.embedding_mode == 'mock':
        return [mock_embedding(t) for t in texts]
    if settings.embedding_mode == 'ollama':
        async with httpx.AsyncClient(base_url=settings.ollama_api_url, timeout=180) as client:
            response = await client.post('/api/embed', json={'model':settings.embedding_model,'input':texts})
            response.raise_for_status()
            vectors = response.json().get('embeddings', [])
        # Keep the established pgvector(1536) schema. Zero padding preserves cosine distance.
    else:
        if not settings.openai_api_key:
            raise ValueError('OPENAI_API_KEY missing. OpenAI embeddings are optional; use EMBEDDING_MODE=ollama or mock for local retrieval.')
        async with AsyncOpenAI(api_key=settings.openai_api_key, timeout=45, max_retries=2) as client:
            result = await client.embeddings.create(model=settings.embedding_model, input=texts, dimensions=1536)
        vectors = [row.embedding for row in sorted(result.data, key=lambda x: x.index)]
    return normalize_vectors(vectors, len(texts))
