import os
import time
from datetime import date

from google import genai
from google.genai import types
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.auth import get_current_user
from app.models import User

from sqlalchemy.orm import Session

from app.database import get_db
from app.ai.tools import get_tool_declarations, make_tools
from app.ai.guardrails import MAX_TURNS, check_tool_call
from app.ai.trace import log_tool_call, new_trace_id
from app.services.leaves import MANAGER_ROLES

router = APIRouter(prefix="/chat", tags=["chat"])

_SYSTEM_PROMPT = """你是請假管理系統的 AI 助理，使用繁體中文回覆，語氣專業且友善。
你熟悉以下內容：
- 系統假別：特休、病假、事假、婚假、喪假、公假、其他
- 台灣勞基法第 38 條（特別休假）規定
- 請假申請、審核、取消流程
- 假別餘額與計算方式（以到職週年度為基準）
若問題超出請假範疇，禮貌說明你主要協助請假相關問題。

需要查詢使用者個人的請假額度時，使用 get_my_quota 工具取得正確數字；
查詢使用者最近的請假紀錄時，使用 list_my_leaves。
問題跟公司規章或勞基法條文有關時，使用者講出明確條號（例如「第 38 條」）
就用 get_law_article 精準取出，其他情況用 search_regulations 語意搜尋；
只根據查到的內容回答，不要自己編造或引用段落以外的資訊；查不到就直接
說明沒有足夠的資訊。
使用者問公司年資福利的一般規則時用 get_benefit_rules；問自己現在的年資、
特休加給、年資獎金時，呼叫一次 get_my_benefits()（不帶 as_of）。
若使用者問的是「做滿 N 年」這種未來年資（N 大於目前年資），依下列步驟：
1. 先呼叫一次 get_my_benefits()（不帶 as_of）取得目前的 seniority_years；
2. 用「今天日期的年份 +（N − 目前 seniority_years）」組出 as_of（月、日不變），
   再呼叫一次 get_my_benefits(as_of=...)；
3. 只能用這第二次、也是最後一次呼叫回傳的 legal_days/bonus_days/total_days/
   bonus_amount 回答，不得沿用第一次呼叫的數字，也不得自己加總或推算。
年資獎金只能說「依年資規則試算」，不得說成保證發放。
天數、時數、金額一律以**最近一次成功**的工具呼叫結果為準，不得自行計算、
推測，或混用不同次呼叫的數字。"""


class ChatMessage(BaseModel):
    role:    str   # "user" | "model"
    content: str


class ChatRequest(BaseModel):
    messages: list[ChatMessage]


class ChatSource(BaseModel):
    document_id: str
    title: str
    chunk_index: int


class ChatToolCall(BaseModel):
    name: str
    args: dict


class ChatResponse(BaseModel):
    reply: str
    sources: list[ChatSource] = []
    tool_calls: list[ChatToolCall] = []


@router.post(
    "",
    status_code=status.HTTP_200_OK,
    summary="AI 對話",
    description="以 Gemini 進行多輪對話，需登入。送入完整對話歷史，回傳 AI 回覆。",
    response_model=ChatResponse,
    responses={
        200: {
            "description": "AI 回覆",
            "content": {"application/json": {"example": {"reply": "特休假依勞基法第 38 條規定…"}}},
        },
        503: {"description": "GEMINI_API_KEY 未設定"},
    },
)
def chat(
    body: ChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    api_key = os.getenv("GEMINI_API_KEY", "")
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GEMINI_API_KEY 未設定，請聯繫管理員",
        )

    if not body.messages:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="訊息不可為空",
        )

    # 最後一則必須是 user
    if body.messages[-1].role != "user":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="最後一則訊息必須來自 user",
        )
    system_prompt = _SYSTEM_PROMPT
    if current_user.role in MANAGER_ROLES:
        system_prompt += """

你是主管身分。查詢「某個員工」的請假紀錄時，不是 list_my_leaves——
那支只會回傳你自己的紀錄。要看最近幾筆原始紀錄用 list_employee_leaves；
使用者要「統計」「分類」「摘要」某員工的請假狀況（例如依時間、依假別
分類）時用 get_employee_leave_summary，由它回傳算好的統計數字，不要
自己把 list_employee_leaves 查到的原始紀錄拿去心算加總。
這兩個工具的 employee 參數都可以是姓名或員工編號；找不到員工或同名
有多人時，照實告知使用者、請他提供更精確的資訊，不要自己猜一個人回答。"""
    system_prompt += f"""

今天的日期是 {date.today().isoformat()}。"""

    try:
        client = genai.Client(api_key=api_key)

        # history = 所有訊息（不含最後一則）
        history = [
            types.Content(role=m.role, parts=[types.Part(text=m.content)])
            for m in body.messages[:-1]
        ]
        user_input = body.messages[-1].content

        tools = make_tools(db, current_user)
        tool = types.Tool(function_declarations=get_tool_declarations(current_user))

        chat_session = client.chats.create(
            model="gemini-3.5-flash-lite",
            config=types.GenerateContentConfig(system_instruction=system_prompt, tools=[tool]),
            history=history,
        )
        response = chat_session.send_message(message=user_input)

        trace_id = new_trace_id()
        call_history: list[dict] = []   # 本次請求所有工具呼叫，用於護欄判斷
        tool_calls_out: list[dict] = []  # 回傳給前端的工具呼叫紀錄（不含回傳內容）
        sources_by_key: dict[tuple, dict] = {}  # search_regulations 查到的段落，依 (document_id, chunk_index) 去重
        turn = 0

        # agent 迴圈：模型要求呼叫工具就執行、把結果送回，直到它給出最終回答
        # 多一輪安全邊界（MAX_TURNS + 1）讓護欄擋下後，模型還有一次機會改成文字回答
        while response.function_calls and turn <= MAX_TURNS:
            turn += 1
            response_parts = []
            for fc in response.function_calls:
                name = fc.name
                args = dict(fc.args or {})
                t0 = time.monotonic()

                error = check_tool_call(name, args, call_history, turn, tools)
                exc_name = None
                if error:
                    result = {"error": error}
                else:
                    try:
                        result = tools[name](**args)
                    except Exception as e:
                        result = {"error": "工具暫時無法使用"}
                        exc_name = type(e).__name__

                ms = int((time.monotonic() - t0) * 1000)
                log_tool_call(trace_id, current_user.id, turn, name, args, ms, error or exc_name)
                call_history.append({"turn": turn, "tool": name})
                tool_calls_out.append({"name": name, "args": args})

                if name == "search_regulations" and not error and not exc_name:
                    for r in result.get("results", []):
                        key = (r["document_id"], r["chunk_index"])
                        sources_by_key[key] = {
                            "document_id": r["document_id"],
                            "title": r["title"],
                            "chunk_index": r["chunk_index"],
                        }
                elif name == "get_law_article" and not error and not exc_name and result.get("found"):
                    key = (result["document_id"], result["chunk_index"])
                    sources_by_key[key] = {
                        "document_id": result["document_id"],
                        "title": result["document_title"],
                        "chunk_index": result["chunk_index"],
                    }

                result_dict = result if isinstance(result, dict) else {"result": result}
                response_parts.append(types.Part.from_function_response(name=name, response=result_dict))

            response = chat_session.send_message(message=response_parts)

        sources = list(sources_by_key.values())
        return ChatResponse(reply=response.text, sources=sources, tool_calls=tool_calls_out)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"AI 服務錯誤：{e}",
        )
