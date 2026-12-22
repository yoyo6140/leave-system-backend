# AI Agent v2 — 開發進度記錄

> 對應規格：`doc/spec/ai-agent-v2.md`。記錄每次 commit 做了什麼，方便回溯。

## 2fd3053 — docs: 新增 AI Agent v2 規格書

對應使用者提供的 Claude Docs 規格書（`https://claude.ai/artifact/1Exs5Q2NkDs1VQRYDAkyDR`）。

**做了什麼**：
- 把規格書內容（agent 迴圈架構、6 個唯讀工具、公司年資福利規則、勞基法自動同步、工具呼叫紀錄與護欄、開發步驟、測試案例）轉成 Markdown，寫入 `doc/spec/ai-agent-v2.md`
- 架構圖（原本是文件裡的互動式 SVG 元件）轉成等效的 mermaid flowchart
- 順手修正原文一個打字錯誤（「聺天畫面」→「聊天畫面」）

## ccb2899 — feat: SDK 遷移到 google-genai，取代已停止維護的 google-generativeai

對應規格第 9 節開發步驟「2」。

**做了什麼**：
- `app/ai/client.py` 的 `embed()` 改用 `genai.Client().models.embed_content()`，`task_type` 改成新 SDK 的大寫格式（`RETRIEVAL_QUERY`/`RETRIEVAL_DOCUMENT`），回傳改讀 `result.embeddings[i].values`
- `app/routers/chat.py` 的 `genai.GenerativeModel` + `start_chat` 改成 `client.chats.create(config=GenerateContentConfig(system_instruction=...), history=[...])`
- `requirements.txt`：`google-generativeai` → `google-genai`
- **刻意沒改**：`EMBEDDING_MODEL_NAME` 保留 `"models/"` 前綴——這個值只是存進 `kb_chunks.embedding_model` 當人看的紀錄，沒有程式邏輯在比對它，改掉反而會讓新舊資料的標記對不起來，跟這次 SDK 遷移無關

**實測**：用真實 `GEMINI_API_KEY` 直接呼叫驗證：`embed()` 成功回傳 1024 維向量；多輪對話（`history` + `system_instruction`）也測過，模型正確記得注入的歷史

## 3d5877b — refactor: 建立 app/services/，把額度計算與假單查詢邏輯從 router 抽出

對應規格第 9 節開發步驟「1」。

**為什麼**：`app/ai/tools.py` 之後要呼叫「查詢我的額度」這類邏輯，但原本的 `_build_quota` 是 `app/routers/quota.py` 裡的私有函式（底線開頭）。工具層如果硬 import router 的私有函式，會把 HTTP 層跟 agent 工具層綁死，之後 router 改動也容易悄悄弄壞工具。抽成 service 層後，router 跟工具呼叫同一份邏輯，不用兩邊各自維護一份、改一個忘改另一個。

**做了什麼**：
- 新增 `app/services/quota.py`：`build_quota()`（原封不動從 `_build_quota` 搬過來，拿掉底線）
- 新增 `app/services/leaves.py`：`leave_query()`、`build_leave_list_query()`（原本寫在 `get_leaves()` 裡的權限/狀態/關鍵字過濾邏輯）、`MANAGER_ROLES`
- `app/routers/quota.py`、`app/routers/leaves.py` 改呼叫 service，邏輯一行都沒動，只改呼叫方式

**實測**：兩個 router 檔與兩個新 service 檔語法都過；把整個 `main:app` import 起來，確認 `/leaves`、`/leave-quota/me` 等路由正常註冊、沒有啟動錯誤。原本想直接打 API 驗證回傳值跟重構前完全一致，但發現 `.env` 的 `DATABASE_URL` 指向 Supabase（不確定是不是共用或正式環境），先用 import/路由註冊驗證，沒有實際打 API——下一步（agent 迴圈）確認有測試帳號可用後，才一併實際驗證過。

## （本次未附 commit hash，待補）— feat: agent 迴圈 + get_my_quota 一個工具

對應規格第 9 節開發步驟「3」。

**做了什麼**：
- 新增 `app/ai/trace.py`：`log_tool_call()`，輸出一行 JSON 到 stdout（欄位：`event`/`trace_id`/`user_id`/`turn`/`tool`/`args`/`ms`/`error`），不記錄使用者提問、AI 回答、工具回傳結果
- 新增 `app/ai/guardrails.py`：`MAX_TURNS = 5`、`check_tool_call()`——擋下「超過輪數上限」「同一工具本次請求已呼叫 2 次」「`as_of` 不是 `YYYY-MM-DD` 格式」「工具不存在」這幾種情況
- 新增 `app/ai/tools.py`：`make_tools(db, current_user)` 用 closure 把登入者綁進每個工具（工具參數不會出現 `user_id`，模型只能決定「要不要查」不能決定「查誰」），目前只有 `get_my_quota`；`TOOL_DECLARATIONS` 是給 Gemini 看的 function schema
- `app/routers/chat.py` 加上 agent 迴圈：`chat_session.send_message()` 反覆呼叫，檢查 `response.function_calls`，執行對應工具、組 `Part.from_function_response` 把結果送回去，直到模型給出最終文字回答為止；`ChatResponse` 新增 `tool_calls` 欄位
- `main.py` 加上 `logging.basicConfig(level=logging.INFO, format="%(message)s")`
- 原本的固定檢索邏輯（每則訊息都先做一次規章向量檢索）**沒有動**——移除它是下一步（步驟 4）的事，這一步是在舊邏輯之上疊加工具呼叫

**跟規格文字的小出入**：規格描述 `check_tool_call(name, args, history)` 三個參數，實作時多加了 `turn` 參數（實際簽章是 `check_tool_call(name, args, history, turn, tools)`）——判斷「超過 MAX_TURNS」跟「工具不存在」需要這個資訊，直接傳比較乾淨；行為跟規格描述的規則完全一致，只是函式簽章多一個參數。

**實測**：使用者提供測試帳號（`A0006`），實際登入打 API：
- `GET /leave-quota/me` → 特休 `remaining_hours: 152`（19 天）
- `POST /chat` 問「我特休還剩多少？」→ 正確呼叫 `get_my_quota`，回答「剩餘時數：152 小時（相當於 19 天）」，跟上面查到的數字完全一致
- 伺服器 log 印出對應的 `tool_call` JSON，欄位（`trace_id`/`user_id`/`turn`/`tool`/`args`/`ms`/`error`）都正確
- 問「你好」→ `tool_calls` 正確回傳空陣列，沒有誤觸發工具呼叫

**還沒做**（規格第 9 節後續步驟，截至本次）：
- 步驟 4：`search_regulations` 改為工具，移除固定檢索
- 步驟 5：`list_my_leaves`、`get_law_article`
- 步驟 6：`BENEFIT_RULES` + `get_benefit_rules`、`get_my_benefits`
- 步驟 7、8：勞基法自動同步（`/kb/sync/labor-law`）、n8n 排程
- 步驟 9：前端顯示 `tool_calls`/`sources`
- 第 12 節前置待辦：`tests/`、ruff、CI 都還沒建立
