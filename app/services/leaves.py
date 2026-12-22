from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.models import User, LeaveRecord, LeaveType

MANAGER_ROLES = ("sup_admin", "admin")  # 可審核/查看所有人假單的角色


def leave_query(db: Session):
    """共用：GET 查詢一律 eager load reviewer_user，避免每筆都多查一次"""
    return db.query(LeaveRecord).options(joinedload(LeaveRecord.reviewer_user))


def build_leave_list_query(
    db: Session,
    current_user: User,
    status_filter: str | None = None,
    search: str = "",
    mine: bool = False,
    start_date: str | None = None,
    end_date: str | None = None,
):
    """依權限、狀態、關鍵字、時間區間組出請假紀錄查詢（未排序、未分頁）。
    start_date／end_date 比對的是 LeaveRecord.start_date（請假起始日）。
    回傳 (query, query_all_users)：query_all_users 代表這次查詢涵蓋全公司還是僅自己。
    """
    query = leave_query(db)

    query_all_users = not mine and current_user.role in MANAGER_ROLES
    if not query_all_users:
        query = query.filter(LeaveRecord.user_id == current_user.id)

    if status_filter:
        query = query.filter(LeaveRecord.status == status_filter)

    if start_date:
        query = query.filter(LeaveRecord.start_date >= start_date)
    if end_date:
        query = query.filter(LeaveRecord.start_date <= end_date)

    if search:
        conditions = [LeaveRecord.reason.contains(search)]
        if query_all_users:
            query = query.join(User, LeaveRecord.user_id == User.id)
            conditions.append(User.name.contains(search))
            conditions.append(User.username.contains(search))
        query = query.filter(or_(*conditions))

    return query, query_all_users


def summarize_leaves(db: Session, user_id: int, start_date: str, end_date: str) -> dict:
    """
    依假別、月份彙總指定使用者在 [start_date, end_date] 區間內的請假紀錄。
    只算「已通過」「已銷假」：代表確實發生的假，待審核還不確定、已拒絕／已取消沒有真的請。
    """
    records = (
        leave_query(db)
        .filter(
            LeaveRecord.user_id == user_id,
            LeaveRecord.status.in_(("已通過", "已銷假")),
            LeaveRecord.start_date >= start_date,
            LeaveRecord.start_date <= end_date,
        )
        .all()
    )
    type_names = {lt.code: lt.name for lt in db.query(LeaveType).all()}

    by_type: dict[str, dict] = {}
    by_month: dict[str, dict] = {}
    for r in records:
        t = type_names.get(r.type, r.type)
        type_row = by_type.setdefault(t, {"type": t, "count": 0, "total_hours": 0})
        type_row["count"] += 1
        type_row["total_hours"] += r.hours

        month = r.start_date[:7]  # start_date 存 "YYYY-MM-DD"，切前 7 碼就是年月
        month_row = by_month.setdefault(month, {"month": month, "count": 0, "total_hours": 0})
        month_row["count"] += 1
        month_row["total_hours"] += r.hours

    return {
        "start_date": start_date,
        "end_date": end_date,
        "total_count": len(records),
        "total_hours": sum(r.hours for r in records),
        "by_type": sorted(by_type.values(), key=lambda x: x["type"]),
        "by_month": sorted(by_month.values(), key=lambda x: x["month"]),
    }
