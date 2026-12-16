from datetime import date

from google.genai import types

from app.services.quota import build_quota

# Agent 工具的 function declaration（給 Gemini 看的參數 schema），
# 實際執行邏輯在 make_tools() 裡，一律薄包裝呼叫 app/services/ 的函式。
TOOL_DECLARATIONS = [
    types.FunctionDeclaration(
        name="get_my_quota",
        description=(
            "查詢目前登入者各假別（特休、病假、事假等）的總時數、已使用時數、"
            "剩餘時數，以及目前到職週年度的起訖日期。"
            "使用者問「我特休還剩多少」「我病假用了幾天」等問題時使用。"
        ),
        parameters_json_schema={"type": "object", "properties": {}},
    ),
]


def make_tools(db, current_user) -> dict:
    """
    用 closure 把目前登入者綁進每個工具，工具參數不會出現 user_id，
    模型只能決定「要不要查」，不能決定「查誰」。
    """

    def get_my_quota() -> dict:
        return build_quota(current_user, date.today(), db)

    return {
        "get_my_quota": get_my_quota,
    }
