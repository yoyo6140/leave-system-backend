from datetime import date
from fastapi import APIRouter, Depends, status, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.auth import get_current_user
from app.services.quota import build_quota
from app.schemas import LeaveQuotaResponse, ok, fail

router = APIRouter(prefix="/leave-quota", tags=["leave-quota"])

_QUOTA_EXAMPLE = {
    "success": True,
    "data": {
        "user_id": 1,
        "username": "john_doe",
        "name": "John Doe",
        "as_of": "2024-06-30",
        "year_start": "2024-03-15",
        "year_end": "2025-03-14",
        "quotas": [
            {"type": "annual", "total_days": 14, "total_hours": 112, "used_hours": 16, "remaining_hours": 96, "note": "年資 4 年"},
            {"type": "sick", "total_days": 30, "total_hours": 240, "used_hours": 0, "remaining_hours": 240, "note": None},
            {"type": "personal", "total_days": 14, "total_hours": 112, "used_hours": 8, "remaining_hours": 104, "note": None},
            {"type": "marriage", "total_days": None, "total_hours": None, "used_hours": 0, "remaining_hours": None, "note": "無上限"},
            {"type": "bereavement", "total_days": None, "total_hours": None, "used_hours": 0, "remaining_hours": None, "note": "無上限"},
            {"type": "official", "total_days": None, "total_hours": None, "used_hours": 0, "remaining_hours": None, "note": "無上限"},
            {"type": "other", "total_days": None, "total_hours": None, "used_hours": 0, "remaining_hours": None, "note": "無上限"},
        ],
    },
}


@router.get(
    "/me",
    status_code=status.HTTP_200_OK,
    summary="查詢自己的假別額度",
    description="依勞基法及到職週年度計算額度，並扣除本週年度內已通過的請假時數",
    response_model=LeaveQuotaResponse,
    responses={
        200: {
            "description": "查詢成功",
            "content": {"application/json": {"example": _QUOTA_EXAMPLE}},
        },
    },
)
def get_my_quota(
    as_of: date = Query(default=None, description="計算基準日，預設為今天"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    target_date = as_of or date.today()
    return ok(build_quota(current_user, target_date, db))


@router.get(
    "/{user_id}",
    status_code=status.HTTP_200_OK,
    summary="查詢指定員工的假別額度",
    description="admin 限定，依勞基法及到職週年度計算，並扣除本週年度內已通過的請假時數",
    response_model=LeaveQuotaResponse,
    responses={
        200: {
            "description": "查詢成功",
            "content": {"application/json": {"example": _QUOTA_EXAMPLE}},
        },
    },
)
def get_user_quota(
    user_id: int,
    as_of: date = Query(default=None, description="計算基準日，預設為今天"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role not in ("admin", "sup_admin"):
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content=fail("FORBIDDEN", "僅 admin、sup_admin 可查詢其他員工的假別額度"),
        )

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=fail("USER_NOT_FOUND", "找不到使用者"),
        )

    target_date = as_of or date.today()
    return ok(build_quota(user, target_date, db))
