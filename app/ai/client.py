import os

from google import genai
from google.genai import types

GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
EMBEDDING_MODEL_NAME = "models/gemini-embedding-001"
EMBEDDING_DIMENSIONS = 1024  # 對應現有 kb_chunks.embedding 的 vector(1024)，沿用 e5 時代的欄位維度
BATCH_SIZE = 100  # Gemini batchEmbedContents 單次請求上限

_client = genai.Client(api_key=GEMINI_API_KEY)

_TASK_TYPE_BY_KIND = {
    "query": "RETRIEVAL_QUERY",
    "passage": "RETRIEVAL_DOCUMENT",
}

def embed(texts: list[str], kind: str = "passage") -> list[list[float]]:
    task_type = _TASK_TYPE_BY_KIND[kind]

    embeddings = []
    for i in range(0, len(texts), BATCH_SIZE):
        batch = texts[i:i + BATCH_SIZE]
        result = _client.models.embed_content(
            model=EMBEDDING_MODEL_NAME,
            contents=batch,
            config=types.EmbedContentConfig(
                task_type=task_type,
                output_dimensionality=EMBEDDING_DIMENSIONS,
            ),
        )
        embeddings.extend(e.values for e in result.embeddings)
    return embeddings