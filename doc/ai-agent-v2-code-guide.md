# AI Agent v2 — 程式碼導覽

> 這份文件說明新增／修改的檔案裡，每個函式做什麼、被誰呼叫、它又呼叫了誰。
> 想看「每次 commit 改了什麼」請看 `doc/ai-agent-v2-progress.md`；想看完整規格請看 `doc/spec/ai-agent-v2.md`。

## 一次 `/chat` 請求怎麼走

```mermaid
flowchart TD
  A["POST /chat<br/>app/routers/chat.py: chat()"] --> B["search()<br/>app/ai/retrieval.py<br/>（固定檢索，下一步才會改成工具）"]
  A --> C["make_tools(db, current_user)<br/>app/ai/tools.py"]
  C --> D["chat_session.send_message()<br/>google-genai"]
  D -->|模型要求呼叫工具| E["check_tool_call()<br/>app/ai/guardrails.py"]
  E -->|沒被擋下| F["tools[name]()<br/>例：get_my_quota"]
  E -->|被擋下| G["回傳 error 給模型"]
  F --> H["build_quota()<br/>app/services/quota.py"]
  F --> I["log_tool_call()<br/>app/ai/trace.py"]
  G --> I
  H --> D
  I --> D
  D -->|沒有工具呼叫了| J["回傳最終文字<br/>ChatResponse"]
```

`chat()` 裡那段 `while response.function_calls and turn <= MAX_TURNS:` 就是上圖 D→E→F/G→D 繞圈圈的地方：模型每次回應如果還夾帶工具呼叫，就執行工具、把結果塞回去，再問模型一次；直到它不再要求呼叫工具為止。

## `app/routers/chat.py` — `/chat` 端點本身

| 函式 | 做什麼 | 被誰呼叫 | 呼叫了誰 |
| --- | --- | --- | --- |
| `chat(body, db, current_user)` | 處理一次 `/chat` 請求：驗證輸入 → 固定檢索規章（舊邏輯）→ 建立 agent 迴圈 → 回傳最終回答、`sources`、`tool_calls` | FastAPI 路由（前端打 `POST /chat`） | `search()`、`make_tools()`、`check_tool_call()`、`log_tool_call()`、`tools[name]()`、google-genai 的 `chat_session.send_message()` |

這支函式變長了，之後如果覺得太亂，可以考慮把「agent 迴圈」那段抽成 `app/ai/agent.py` 的獨立函式（例如 `run_agent_loop(chat_session, tools, trace_id, user_id)`），`chat()` 只負責組 request/response。這次先沒抽，因為還只有一個工具，抽出來反而要多傳一堆參數。

## `app/ai/tools.py` — 工具定義（Gemini 看得懂的介面）

| 名稱 | 做什麼 | 被誰呼叫 | 呼叫了誰 |
| --- | --- | --- | --- |
| `TOOL_DECLARATIONS` | 一份清單，每個元素是 `types.FunctionDeclaration`，描述工具的名稱、說明文字、參數 schema——這是**給 Gemini 看的**，Gemini 根據這份清單決定「現在這個問題該不該呼叫哪個工具」 | `chat()` 組 `types.Tool(function_declarations=...)` 時用到 | — |
| `make_tools(db, current_user)` | 回傳一個 `{工具名稱: 真正會被執行的 Python 函式}` 字典。用 closure 把 `db`、`current_user` 綁進每個工具，讓工具執行時自動用「目前登入的人」查資料，模型沒辦法指定查別人的 | `chat()` | 回傳的字典裡，每個函式各自呼叫對應的 `app/services/` 函式（目前 `get_my_quota` 呼叫 `build_quota`） |

**`TOOL_DECLARATIONS` 跟 `make_tools()` 必須保持對應**：兩邊都要有 `get_my_quota`，少寫一邊會造成「模型以為有這個工具但實際呼叫不到」或「工具存在但模型不知道可以用」。之後加新工具時，這兩個地方都要一起加。

## `app/ai/guardrails.py` — 護欄（擋下不合理的工具呼叫）

| 名稱 | 做什麼 | 被誰呼叫 |
| --- | --- | --- |
| `MAX_TURNS = 5` | 這次對話最多允許模型呼叫幾輪工具 | `chat()` 的迴圈條件、`check_tool_call()` |
| `check_tool_call(name, args, history, turn, tools)` | 在**真正執行工具之前**先檢查這次呼叫合不合理：是不是超過輪數上限、同一個工具這次請求是不是已經呼叫太多次、`as_of` 格式對不對、工具名稱存不存在。回傳一句錯誤訊息代表「擋下」；回傳 `None` 代表「可以執行」 | `chat()`，在每次工具呼叫前呼叫一次 |

擋下的情況不會讓 `/chat` 失敗——錯誤訊息會包成 `{"error": "..."}` 送回給模型，模型看到之後通常會自己改用別的方式回答，不會整個對話中斷。

## `app/ai/trace.py` — 紀錄（只負責寫 log，不影響流程）

| 名稱 | 做什麼 | 被誰呼叫 |
| --- | --- | --- |
| `new_trace_id()` | 產生一個短 id（例如 `d48cad7f`），同一次 `/chat` 請求裡所有工具呼叫共用同一個，方便之後在 Render Logs 用這個 id 搜尋，看到完整過程 | `chat()`，每次請求開始時呼叫一次 |
| `log_tool_call(trace_id, user_id, turn, tool, args, ms, error)` | 印一行 JSON 到 stdout，記錄「這次工具呼叫」的 metadata。**不記錄**使用者問了什麼、AI 回答了什麼、工具實際查到的資料內容——只記錄呼叫了誰、花多久、有沒有出錯 | `chat()`，每次工具呼叫（不管成功、被擋下、還是拋例外）都呼叫一次 |

## `app/services/quota.py` — 額度計算邏輯（router 跟 agent 工具共用）

| 函式 | 做什麼 | 被誰呼叫 |
| --- | --- | --- |
| `build_quota(user, as_of, db)` | 給定一個使用者跟一個基準日期，算出他當前到職週年度的各假別總時數、已使用時數、剩餘時數 | `app/routers/quota.py` 的 `get_my_quota()`（查自己）、`get_user_quota()`（admin 查別人）；`app/ai/tools.py` 的 `get_my_quota` 工具（agent 用） |

這支函式是從 `app/routers/quota.py` 原本的私有函式 `_build_quota` 搬過來的，邏輯完全沒變，只是搬到一個 router 跟工具都能乾淨呼叫的地方——這樣以後只有一份「怎麼算額度」的邏輯，不會變成兩邊各寫一次、改一個忘改另一個。

## `app/services/leaves.py` — 假單查詢邏輯（router 共用，之後 `list_my_leaves` 工具也會用）

| 名稱 | 做什麼 | 被誰呼叫 |
| --- | --- | --- |
| `MANAGER_ROLES` | 哪些角色（`admin`、`sup_admin`）可以查看全公司的假單，不只自己的 | `app/services/leaves.py` 自己、`app/routers/leaves.py` 好幾個端點 |
| `leave_query(db)` | 查假單的起手式：`db.query(LeaveRecord)`，順便 eager-load `reviewer_user`（審核人），避免每筆都多查一次資料庫 | `build_leave_list_query()`、`app/routers/leaves.py` 的 `get_leave()`（查單筆） |
| `build_leave_list_query(db, current_user, status_filter, search, mine)` | 根據「誰在查」「查什麼狀態」「有沒有關鍵字」「是不是強制只查自己」，組出一個篩選好、但還沒排序分頁的 query | `app/routers/leaves.py` 的 `get_leaves()`（查列表），之後 `list_my_leaves` 工具也會呼叫這個 |

排序（`order_by`）跟分頁（`offset`/`limit`）刻意留在 `app/routers/leaves.py` 裡沒有搬過來——那是 HTTP 分頁參數的事，跟「誰能看到哪些假單」這個業務邏輯是兩件事，agent 工具不需要分頁，只需要篩選。

## `app/ai/client.py` — Gemini embedding 呼叫介面（SDK 遷移後）

| 函式 | 做什麼 | 被誰呼叫 |
| --- | --- | --- |
| `embed(texts, kind)` | 把一批文字轉成向量。`kind="passage"` 給要存進知識庫的規章段落用，`kind="query"` 給使用者的提問用（Gemini 內部會用不同方式處理這兩種） | `app/ai/retrieval.py` 的 `search()`（`kind="query"`，問答檢索用）、`app/routers/kb.py` 上傳規章時（`kind="passage"`，向量化規章內容用） |

這支函式這次只是把底層 SDK 從 `google-generativeai` 換成 `google-genai`，呼叫方式（`embed(texts, kind)`）完全沒變，所以 `retrieval.py`、`kb.py` 都不用跟著改。
