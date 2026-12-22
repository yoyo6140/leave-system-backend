from app.ai.guardrails import check_tool_call, MAX_TURNS, MAX_CALLS_PER_TOOL

TOOLS = {"get_my_quota": lambda: None, "search_regulations": lambda query: None}


def test_allows_normal_call():
    assert check_tool_call("get_my_quota", {}, [], turn=1, tools=TOOLS) is None


def test_blocks_unknown_tool():
    error = check_tool_call("delete_everything", {}, [], turn=1, tools=TOOLS)
    assert error == "沒有這個工具"


def test_blocks_when_turn_exceeds_max():
    error = check_tool_call("get_my_quota", {}, [], turn=MAX_TURNS + 1, tools=TOOLS)
    assert error is not None


def test_allows_up_to_max_calls_per_tool():
    history = [{"turn": i, "tool": "get_my_quota"} for i in range(MAX_CALLS_PER_TOOL - 1)]
    assert check_tool_call("get_my_quota", {}, history, turn=1, tools=TOOLS) is None


def test_blocks_when_same_tool_called_too_many_times():
    history = [{"turn": i, "tool": "get_my_quota"} for i in range(MAX_CALLS_PER_TOOL)]
    error = check_tool_call("get_my_quota", {}, history, turn=1, tools=TOOLS)
    assert error is not None


def test_allows_valid_date_args():
    args = {"as_of": "2026-01-01", "start_date": "2026-01-01", "end_date": "2026-12-31"}
    assert check_tool_call("search_regulations", args, [], turn=1, tools=TOOLS) is None


def test_blocks_invalid_as_of_format():
    error = check_tool_call("get_my_quota", {"as_of": "2026/01/01"}, [], turn=1, tools=TOOLS)
    assert error == "as_of 必須是 YYYY-MM-DD 格式"


def test_blocks_invalid_start_date_format():
    error = check_tool_call("search_regulations", {"start_date": "not-a-date"}, [], turn=1, tools=TOOLS)
    assert error == "start_date 必須是 YYYY-MM-DD 格式"


def test_none_date_value_is_not_blocked():
    error = check_tool_call("get_my_quota", {"as_of": None}, [], turn=1, tools=TOOLS)
    assert error is None
