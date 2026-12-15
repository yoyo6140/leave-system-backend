from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.models import User, LeaveRecord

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
):
    """依權限、狀態、關鍵字組出請假紀錄查詢（未排序、未分頁）。
    回傳 (query, query_all_users)：query_all_users 代表這次查詢涵蓋全公司還是僅自己。
    """
    query = leave_query(db)

    query_all_users = not mine and current_user.role in MANAGER_ROLES
    if not query_all_users:
        query = query.filter(LeaveRecord.user_id == current_user.id)

    if status_filter:
        query = query.filter(LeaveRecord.status == status_filter)

    if search:
        conditions = [LeaveRecord.reason.contains(search)]
        if query_all_users:
            query = query.join(User, LeaveRecord.user_id == User.id)
            conditions.append(User.name.contains(search))
            conditions.append(User.username.contains(search))
        query = query.filter(or_(*conditions))

    return query, query_all_users
