import re

from sqlalchemy.orm import Session
from app.ai.client import embed
from app.models import KbChunk, KbDocument

_NEXT_ARTICLE_RE = re.compile(r'第\s*\d+(?:-\d+)?\s*條')


def get_article(db: Session, article_no: str) -> dict:
    """
    在 type="raw" 的文件（勞基法等法規全文）裡直接找指定條號的全文，
    不透過 kb_chunks：chunks 是按字數切的，長條文會被切成好幾段、
    且條號前綴只留在第一段，從 KbDocument.content（完整原文）找邊界更準確。
    """
    article_no = article_no.strip().removeprefix("第").removesuffix("條").strip()
    pattern = re.compile(r'第\s*' + re.escape(article_no) + r'\s*條')

    docs = db.query(KbDocument).filter(KbDocument.type == "raw").all()
    for doc in docs:
        m = pattern.search(doc.content)
        if not m:
            continue
        next_m = _NEXT_ARTICLE_RE.search(doc.content, m.end())
        end = next_m.start() if next_m else len(doc.content)
        return {
            "found": True,
            "document_id": doc.id,
            "document_title": doc.title,
            "article_no": article_no,
            # 用條文在原文裡的起始位置當去重用的識別碼，不是真正的向量 chunk 編號
            "chunk_index": m.start(),
            "content": doc.content[m.start():end].strip(),
        }
    return {"found": False, "article_no": article_no}


def search(db: Session, query: str, top_k: int=5) ->list[dict]:
    query_vector = embed([query], kind="query")[0]

    results = (
        db.query(KbChunk, KbDocument.title)
        .join(KbDocument, KbChunk.document_id == KbDocument.id)
        .order_by(KbChunk.embedding.cosine_distance(query_vector))
        .limit(top_k)
        .all()
    )

    return [
        {
            "document_id": chunk.document_id,
            "document_title": title,
            "chunk_index": chunk.chunk_index,
            "content": chunk.content
        }
        for chunk, title in results
    ]