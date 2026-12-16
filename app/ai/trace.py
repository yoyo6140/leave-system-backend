import json
import logging
import uuid

logger = logging.getLogger("agent")


def new_trace_id() -> str:
    """同一次 /chat 請求共用一個 trace_id，方便在 log 裡搜尋完整過程"""
    return uuid.uuid4().hex[:8]


def log_tool_call(
    trace_id: str,
    user_id: int,
    turn: int,
    tool: str,
    args: dict,
    ms: int,
    error: str | None = None,
) -> None:
    """
    記錄一次工具呼叫。不記錄使用者提問、AI 回答、工具回傳結果——
    只記呼叫了什麼工具、花多久、有沒有被擋下或出錯。
    """
    logger.info(json.dumps({
        "event": "tool_call",
        "trace_id": trace_id,
        "user_id": user_id,
        "turn": turn,
        "tool": tool,
        "args": args,
        "ms": ms,
        "error": error,
    }, ensure_ascii=False))
