from app.ai.ingest import split_into_chunks

LAW_TEXT = """第 1 條
為規定勞動條件最低標準，保障勞工權益，加強勞雇關係，促進社會與經濟發展，特制定本法。
第 2 條
本法用詞，定義如下：
一、勞工：指受雇主僱用從事工作獲致工資者。
第 3 條
本法於左列各業適用之。"""


def test_rule_type_splits_on_blank_lines():
    text = "第一段內容\n\n第二段內容\n\n第三段內容"
    chunks = split_into_chunks(text, doc_type="rule")
    assert chunks == ["第一段內容", "第二段內容", "第三段內容"]


def test_letter_type_does_not_split_on_blank_lines():
    text = "第一段\n\n第二段"
    chunks = split_into_chunks(text, doc_type="letter")
    assert chunks == ["第一段\n\n第二段"]


def test_raw_type_splits_on_article_boundaries():
    chunks = split_into_chunks(LAW_TEXT, doc_type="raw", max_chars=500)
    assert len(chunks) == 3
    assert chunks[0].startswith("第 1 條")
    assert chunks[1].startswith("第 2 條")
    assert chunks[2].startswith("第 3 條")


def test_raw_type_does_not_split_on_dash_numbered_articles():
    # 「第 7-3 條」這種條號前面沒有切點，會跟著留在上一條的 chunk 裡——
    # app/ai/retrieval.py 的 get_law_article() 依賴這個行為，直接在
    # KbDocument.content 全文裡找條號邊界，而不是指望 kb_chunks 每條都切好
    text = "第 7 條\n前段內容。\n第 7-3 條\n後段內容。\n第 8 條\n下一條內容。"
    chunks = split_into_chunks(text, doc_type="raw", max_chars=500)
    assert len(chunks) == 2
    assert "第 7-3 條" in chunks[0]
    assert chunks[1].startswith("第 8 條")


def test_long_text_is_split_with_overlap():
    text = "a" * 1200
    chunks = split_into_chunks(text, max_chars=500, overlap=50, doc_type="letter")
    assert chunks == [text[0:500], text[450:950], text[900:1200]]
