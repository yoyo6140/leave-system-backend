from datetime import date

MAX_TURNS = 5
MAX_CALLS_PER_TOOL = 2  # 同一工具在一次 /chat 請求裡最多呼叫幾次
_DATE_ARGS = ("as_of", "start_date", "end_date")  # 這些參數名稱一律要求 YYYY-MM-DD


def check_tool_call(
    name: str,
    args: dict,
    history: list[dict],
    turn: int,
    tools: dict,
) -> str | None:
    """
    工具呼叫前的硬性規則檢查。回傳非 None 代表擋下，訊息會以
    {"error": "..."} 的形式還給模型，讓它下一輪自行修正或改用現有結果回答。
    history：這次 /chat 請求裡，目前為止每一次工具呼叫的紀錄（{"turn", "tool"}）。
    """
    if turn > MAX_TURNS:
        return "已達工具呼叫輪數上限，請直接根據現有結果回答，不要再呼叫工具"

    if name not in tools:
        return "沒有這個工具"

    same_tool_calls = sum(1 for h in history if h["tool"] == name)
    if same_tool_calls >= MAX_CALLS_PER_TOOL:
        return "這個工具本次對話已經呼叫過，請直接根據現有結果回答"

    for key in _DATE_ARGS:
        value = args.get(key)
        if value is not None:
            try:
                date.fromisoformat(value)
            except (TypeError, ValueError):
                return f"{key} 必須是 YYYY-MM-DD 格式"

    return None
