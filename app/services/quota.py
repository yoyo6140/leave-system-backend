from datetime import date, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import User, LeaveRecord, LeaveType
from app.leave_quota import get_all_quotas, get_anniversary_year_start, get_anniversary_year_end


def build_quota(user: User, as_of: date, db: Session) -> dict:
    hire = date.fromisoformat(user.hire_date)
    year_start = get_anniversary_year_start(hire, as_of)
    year_end   = get_anniversary_year_end(hire, year_start)

    # 下一個週年日（作為查詢的排他上界）
    next_anniversary = year_end + timedelta(days=1)

    leave_types = db.query(LeaveType).order_by(LeaveType.sort_order).all()
    quotas = get_all_quotas(user.hire_date, leave_types, as_of)

    # 撈該週年度內狀態為「待審核」或「已通過」的假單，依假別加總時數
    # 送出即預扣：待審核的時數也算已佔用（規格第 5 節）
    used_rows = (
        db.query(LeaveRecord.type, func.sum(LeaveRecord.hours))
        .filter(
            LeaveRecord.user_id == user.id,
            LeaveRecord.status.in_(["待審核", "已通過"]),
            LeaveRecord.start_date >= year_start.isoformat(),
            LeaveRecord.start_date <  next_anniversary.isoformat(),
        )
        .group_by(LeaveRecord.type)
        .all()
    )
    used_map = {t: h for t, h in used_rows}

    for q in quotas:
        used_h = used_map.get(q["type"], 0)
        q["used_hours"]      = used_h
        q["remaining_hours"] = (q["total_hours"] - used_h) if q["total_hours"] is not None else None

    return {
        "user_id":    user.id,
        "username":   user.username,
        "name":       user.name,
        "as_of":      as_of.isoformat(),
        "year_start": year_start.isoformat(),
        "year_end":   year_end.isoformat(),
        "quotas":     quotas,
    }
