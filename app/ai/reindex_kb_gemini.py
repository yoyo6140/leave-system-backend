"""
一次性腳本：embedding 模型從 Modal（e5）換成 Gemini 後，
既有的 kb_documents 需要用新模型重新向量化。

因為 PUT /kb/documents/{id} 只有在 content 或 type 真的改變時才會重新向量化，
對內容不變的既有文件無效；而 POST /kb/documents/{id}/retry 只能用在 status=failed。
所以用「刪除後以相同內容重新上傳」的方式，走正常的新增流程觸發背景向量化。

執行：python -m app.ai.reindex_kb_gemini
"""
import time
import httpx

BASE_URL = "https://leaves-api.yoyodev.win"
LOGIN = {"username": "A0006", "password": "88888888"}  # 需為 admin/sup_admin 帳號


def main():
    login_resp = httpx.post(f"{BASE_URL}/auth/login", json=LOGIN, timeout=30)
    login_resp.raise_for_status()
    token = login_resp.json()["data"]["token"]
    headers = {"Authorization": f"Bearer {token}"}

    docs = httpx.get(f"{BASE_URL}/kb/documents", headers=headers, params={"limit": 100}, timeout=30).json()["data"]["data"]
    print(f"共 {len(docs)} 份文件待重新向量化")

    for doc in docs:
        detail = httpx.get(f"{BASE_URL}/kb/documents/{doc['id']}", headers=headers, timeout=30).json()["data"]
        title, content, doc_type = detail["title"], detail["content"], detail["type"]

        del_resp = httpx.delete(f"{BASE_URL}/kb/documents/{doc['id']}", headers=headers, timeout=30)
        print(f"刪除舊文件「{title}」: {del_resp.status_code}")

        create_resp = httpx.post(
            f"{BASE_URL}/kb/documents",
            headers=headers,
            json={"title": title, "content": content, "type": doc_type},
            timeout=30,
        )
        print(f"重新上傳「{title}」: {create_resp.status_code} {create_resp.json()}")

    time.sleep(15)
    final = httpx.get(f"{BASE_URL}/kb/documents", headers=headers, params={"limit": 100}, timeout=30).json()["data"]["data"]
    for d in final:
        print(d["title"], d["status"], d["error_message"])


if __name__ == "__main__":
    main()
