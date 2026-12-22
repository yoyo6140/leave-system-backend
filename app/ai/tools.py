from datetime import date

from sqlalchemy import or_
from google.genai import types

from app.models import LeaveType, LeaveRecord, User
from app.services.quota import build_quota
from app.services.leaves import build_leave_list_query, leave_query, summarize_leaves, MANAGER_ROLES
from app.services.benefits import get_benefit_rules as _get_benefit_rules, build_benefits
from app.ai.retrieval import search as search_chunks, get_article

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
    types.FunctionDeclaration(
        name="search_regulations",
        description=(
            "用語意搜尋查詢公司規章與勞基法條文的相關段落，回傳最相關的前 5 段"
            "（標題、內容、chunk_index）。問題跟請假規則、制度、法規有關但不是"
            "查詢使用者個人資料時使用；如果對話前面已經問過類似問題，把這句話"
            "改寫成完整的查詢詞（例如使用者接著問「那病假呢」，要查「病假規則」"
            "而不是「那病假呢」）。"
        ),
        parameters_json_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "查詢詞，須為完整語句"},
            },
            "required": ["query"],
        },
    ),
    types.FunctionDeclaration(
        name="get_law_article",
        description=(
            "精準取出法規指定條號的全文（例：38、7-3）。使用者講出明確條號"
            "（例如「勞基法第 38 條」「請假規則第 7-3 條」）時優先用這個，"
            "比語意搜尋 search_regulations 準，不會抓到「內文提到這個條號」的其他條文。"
        ),
        parameters_json_schema={
            "type": "object",
            "properties": {
                "article_no": {"type": "string", "description": "條號，不含「第」「條」字，例：38、7-3"},
            },
            "required": ["article_no"],
        },
    ),
    types.FunctionDeclaration(
        name="list_my_leaves",
        description=(
            "查詢目前登入者最近 10 筆請假紀錄（假別、起訖日期、時數、狀態）。"
            "使用者問「我最近請了哪些假」「我上次請假是什麼時候」等問題時使用。"
        ),
        parameters_json_schema={
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "description": "只查特定狀態，可省略：待審核、已通過、已拒絕、已取消、已銷假",
                },
            },
        },
    ),
    types.FunctionDeclaration(
        name="get_benefit_rules",
        description=(
            "查詢公司完整的年資福利規則（各年資級距的勞基法特休、公司加給天數、"
            "合計天數、年資獎金），不是查個人資料。使用者問「公司特休福利怎麼算」"
            "「做滿幾年加多少天」等一般性規則問題時使用。"
        ),
        parameters_json_schema={"type": "object", "properties": {}},
    ),
    types.FunctionDeclaration(
        name="get_my_benefits",
        description=(
            "試算目前登入者的年資、勞基法特休天數、公司加給天數、合計天數與"
            "年資獎金（獎金僅供參考，非保證發放）。可帶未來日期試算到職滿某年資時的狀況。"
            "使用者問「我做滿 X 年特休加多少」「我今年特休可以放幾天」時使用。"
        ),
        parameters_json_schema={
            "type": "object",
            "properties": {
                "as_of": {"type": "string", "description": "基準日期 YYYY-MM-DD，可省略（預設今天），可為未來日期"},
            },
        },
    ),
]

# 限 admin／sup_admin 使用，只在 get_tool_declarations() 判斷角色後附加，
# 一般員工的對話模型看不到這個工具存在。
MANAGER_TOOL_DECLARATIONS = [
    types.FunctionDeclaration(
        name="list_employee_leaves",
        description=(
            "（限主管使用）查詢指定員工的請假紀錄，不是查自己的——"
            "查自己要用 list_my_leaves。不帶 start_date/end_date 時只回傳最近 10 筆；"
            "有帶時間區間就回傳該區間內全部紀錄，不受 10 筆限制。"
            "employee 可以是姓名或員工編號（例：A0003）。"
            "找不到員工，或姓名對到多個人，回傳結果會說明，這時要照實告訴使用者、"
            "請他提供更精確的姓名或員工編號，不要自己猜一個人回答。"
        ),
        parameters_json_schema={
            "type": "object",
            "properties": {
                "employee": {"type": "string", "description": "員工姓名或員工編號"},
                "status": {
                    "type": "string",
                    "description": "只查特定狀態，可省略：待審核、已通過、已拒絕、已取消、已銷假",
                },
                "start_date": {"type": "string", "description": "查詢區間起日 YYYY-MM-DD，可省略"},
                "end_date": {"type": "string", "description": "查詢區間迄日 YYYY-MM-DD，可省略"},
            },
            "required": ["employee"],
        },
    ),
    types.FunctionDeclaration(
        name="get_employee_leave_summary",
        description=(
            "（限主管使用）統計指定員工某段期間的請假紀錄，依假別與月份彙總"
            "次數與時數——使用者要「統計」「分類」「摘要」請假狀況時用這個，"
            "不要用 list_employee_leaves 查出一堆原始紀錄後自己心算加總。"
            "只計入已通過／已銷假（代表確實發生的假），不含待審核、已拒絕、已取消。"
            "employee 可以是姓名或員工編號；找不到或同名多人時照實告知使用者。"
        ),
        parameters_json_schema={
            "type": "object",
            "properties": {
                "employee": {"type": "string", "description": "員工姓名或員工編號"},
                "start_date": {"type": "string", "description": "統計區間起日 YYYY-MM-DD，可省略（預設今年 1/1）"},
                "end_date": {"type": "string", "description": "統計區間迄日 YYYY-MM-DD，可省略（預設今年 12/31）"},
            },
            "required": ["employee"],
        },
    ),
]


def get_tool_declarations(current_user) -> list:
    """依角色決定模型看得到哪些工具；主管專用工具不讓一般員工的對話看到"""
    if current_user.role in MANAGER_ROLES:
        return TOOL_DECLARATIONS + MANAGER_TOOL_DECLARATIONS
    return TOOL_DECLARATIONS


def make_tools(db, current_user) -> dict:
    """
    用 closure 把目前登入者綁進每個工具，工具參數不會出現 user_id，
    模型只能決定「要不要查」，不能決定「查誰」。
    """

    def get_my_quota() -> dict:
        return build_quota(current_user, date.today(), db)

    def search_regulations(query: str) -> dict:
        chunks = search_chunks(db, query, top_k=5)
        return {
            "results": [
                {
                    "document_id": c["document_id"],
                    "title": c["document_title"],
                    "chunk_index": c["chunk_index"],
                    "content": c["content"],
                }
                for c in chunks
            ]
        }

    def get_law_article(article_no: str) -> dict:
        return get_article(db, article_no)

    def _leave_type_names() -> dict:
        return {lt.code: lt.name for lt in db.query(LeaveType).all()}

    def _serialize_leaves(records) -> list[dict]:
        type_names = _leave_type_names()
        return [
            {
                "type": type_names.get(r.type, r.type),
                "start_date": r.start_date,
                "end_date": r.end_date,
                "hours": r.hours,
                "status": r.status,
            }
            for r in records
        ]

    def list_my_leaves(status: str | None = None) -> dict:
        query, _ = build_leave_list_query(db, current_user, status_filter=status, mine=True)
        records = query.order_by(LeaveRecord.start_date.desc()).limit(10).all()
        return {"records": _serialize_leaves(records)}

    def get_benefit_rules() -> dict:
        return _get_benefit_rules()

    def get_my_benefits(as_of: str | None = None) -> dict:
        as_of_date = date.fromisoformat(as_of) if as_of else date.today()
        return build_benefits(current_user.hire_date, as_of_date)

    tools = {
        "get_my_quota": get_my_quota,
        "search_regulations": search_regulations,
        "get_law_article": get_law_article,
        "list_my_leaves": list_my_leaves,
        "get_benefit_rules": get_benefit_rules,
        "get_my_benefits": get_my_benefits,
    }

    if current_user.role in MANAGER_ROLES:
        def _find_employee(employee: str):
            """回傳符合的 User，或是「找不到／有多個符合」的 error dict"""
            matches = (
                db.query(User)
                .filter(or_(User.name.contains(employee), User.username == employee))
                .all()
            )
            if not matches:
                return {"error": f"找不到符合「{employee}」的員工"}
            if len(matches) > 1:
                return {
                    "error": "有多名員工符合，請提供更精確的姓名或員工編號",
                    "candidates": [{"employee_no": u.username, "name": u.name} for u in matches],
                }
            return matches[0]

        def list_employee_leaves(
            employee: str,
            status: str | None = None,
            start_date: str | None = None,
            end_date: str | None = None,
        ) -> dict:
            target = _find_employee(employee)
            if isinstance(target, dict):
                return target

            query = leave_query(db).filter(LeaveRecord.user_id == target.id)
            if status:
                query = query.filter(LeaveRecord.status == status)
            if start_date:
                query = query.filter(LeaveRecord.start_date >= start_date)
            if end_date:
                query = query.filter(LeaveRecord.start_date <= end_date)
            query = query.order_by(LeaveRecord.start_date.desc())
            if not start_date and not end_date:
                query = query.limit(10)
            return {
                "employee_no": target.username,
                "employee_name": target.name,
                "records": _serialize_leaves(query.all()),
            }

        def get_employee_leave_summary(
            employee: str,
            start_date: str | None = None,
            end_date: str | None = None,
        ) -> dict:
            target = _find_employee(employee)
            if isinstance(target, dict):
                return target

            year = date.today().year
            s = start_date or f"{year}-01-01"
            e = end_date or f"{year}-12-31"
            summary = summarize_leaves(db, target.id, s, e)
            return {"employee_no": target.username, "employee_name": target.name, **summary}

        tools["list_employee_leaves"] = list_employee_leaves
        tools["get_employee_leave_summary"] = get_employee_leave_summary

    return tools
