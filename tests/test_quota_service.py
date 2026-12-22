from datetime import date

from app.services.quota import build_quota


def test_build_quota_seniority_type_usage_and_remaining(db, make_user, make_leave_type, make_leave):
    user = make_user(hire_date="2020-01-01")
    make_leave_type(code="annual", name="特休", quota_type="seniority", sort_order=1)
    # 2026-01-01 的週年度內：已通過的算已使用，待審核也算已佔用（送出即預扣）
    make_leave(user, type="annual", status="已通過", hours=8, start_date="2026-02-01", end_date="2026-02-01")
    make_leave(user, type="annual", status="待審核", hours=8, start_date="2026-03-01", end_date="2026-03-01")
    # 已拒絕的不該被算進已使用
    make_leave(user, type="annual", status="已拒絕", hours=8, start_date="2026-04-01", end_date="2026-04-01")

    result = build_quota(user, date(2026, 6, 1), db)
    quota = result["quotas"][0]

    assert quota["type"] == "annual"
    assert quota["total_days"] == 15  # 滿 6 年，勞基法 15 天
    assert quota["used_hours"] == 16
    assert quota["remaining_hours"] == quota["total_hours"] - 16


def test_build_quota_unlimited_type_has_no_remaining_cap(db, make_user, make_leave_type):
    user = make_user(hire_date="2020-01-01")
    make_leave_type(code="marriage", name="婚假", quota_type="unlimited", quota_hours=None, sort_order=2)

    result = build_quota(user, date(2026, 6, 1), db)
    quota = result["quotas"][0]

    assert quota["total_hours"] is None
    assert quota["remaining_hours"] is None


def test_build_quota_usage_outside_anniversary_year_not_counted(db, make_user, make_leave_type, make_leave):
    user = make_user(hire_date="2020-06-01")
    make_leave_type(code="annual", name="特休", quota_type="seniority", sort_order=1)
    # as_of 2026-07-01 的週年度是 2026-06-01 ~ 2027-05-31，這筆落在上一個週年度，不該被算入
    make_leave(user, type="annual", status="已通過", hours=8, start_date="2026-05-01", end_date="2026-05-01")

    result = build_quota(user, date(2026, 7, 1), db)
    quota = result["quotas"][0]
    assert quota["used_hours"] == 0
