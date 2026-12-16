from datetime import date

MAX_TURNS = 5
MAX_CALLS_PER_TOOL = 2  # 同一工具在一次 /chat 請求裡最多呼叫幾次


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

    as_of = args.get("as_of")
    if as_of is not None:
        try:
            date.fromisoformat(as_of)
        except (TypeError, ValueError):
            return "as_of 必須是 YYYY-MM-DD 格式"

    return None
