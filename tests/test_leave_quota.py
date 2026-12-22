from datetime import date

from app.leave_quota import (
    calc_seniority_months,
    calc_annual_leave_days,
    get_all_quotas,
    get_anniversary_year_start,
    get_anniversary_year_end,
)


class FakeLeaveType:
    """LeaveTypeLike 只需要這三個欄位，不用真的建 ORM 物件"""

    def __init__(self, code, quota_type, quota_hours=None):
        self.code = code
        self.quota_type = quota_type
        self.quota_hours = quota_hours


def test_calc_seniority_months_exact_years():
    years, months = calc_seniority_months(date(2020, 1, 1), date(2023, 1, 1))
    assert (years, months) == (3, 0)


def test_calc_seniority_months_day_not_yet_reached_rounds_down():
    # 1/15 到職，as_of 2/10：還沒到當月的 15 號，月數要扣 1
    years, months = calc_seniority_months(date(2020, 1, 15), date(2020, 2, 10))
    assert (years, months) == (0, 0)


def test_calc_seniority_months_day_reached():
    years, months = calc_seniority_months(date(2020, 1, 15), date(2020, 2, 20))
    assert (years, months) == (0, 1)


def test_calc_annual_leave_days_under_6_months():
    assert calc_annual_leave_days(date(2024, 1, 1), date(2024, 6, 1)) == 0


def test_calc_annual_leave_days_6_months_to_1_year():
    assert calc_annual_leave_days(date(2024, 1, 1), date(2024, 7, 1)) == 3


def test_calc_annual_leave_days_1_year():
    assert calc_annual_leave_days(date(2024, 1, 1), date(2025, 1, 1)) == 7


def test_calc_annual_leave_days_2_years():
    assert calc_annual_leave_days(date(2024, 1, 1), date(2026, 1, 1)) == 10


def test_calc_annual_leave_days_3_years():
    assert calc_annual_leave_days(date(2024, 1, 1), date(2027, 1, 1)) == 14


def test_calc_annual_leave_days_5_years():
    assert calc_annual_leave_days(date(2024, 1, 1), date(2029, 1, 1)) == 15


def test_calc_annual_leave_days_10_years():
    assert calc_annual_leave_days(date(2024, 1, 1), date(2034, 1, 1)) == 15


def test_calc_annual_leave_days_11_years_plus_one():
    assert calc_annual_leave_days(date(2024, 1, 1), date(2035, 1, 1)) == 16


def test_calc_annual_leave_days_caps_at_30():
    assert calc_annual_leave_days(date(1990, 1, 1), date(2030, 1, 1)) == 30


def test_get_anniversary_year_handles_feb_29_hire_date():
    # 閏年 2/29 到職，當年度週年日在非閏年要退到 2/28
    hire = date(2020, 2, 29)
    year_start = get_anniversary_year_start(hire, date(2023, 3, 1))
    assert year_start == date(2023, 2, 28)


def test_get_anniversary_year_end_is_day_before_next_start():
    hire = date(2020, 6, 15)
    year_start = get_anniversary_year_start(hire, date(2024, 7, 1))
    year_end = get_anniversary_year_end(hire, year_start)
    assert year_start == date(2024, 6, 15)
    assert year_end == date(2025, 6, 14)


def test_get_all_quotas_seniority_type():
    leave_types = [FakeLeaveType("annual", "seniority")]
    result = get_all_quotas("2024-01-01", leave_types, as_of=date(2025, 1, 1))
    assert result[0]["type"] == "annual"
    assert result[0]["total_days"] == 7
    assert result[0]["total_hours"] == 56


def test_get_all_quotas_fixed_type():
    leave_types = [FakeLeaveType("sick", "fixed", quota_hours=240)]
    result = get_all_quotas("2024-01-01", leave_types, as_of=date(2025, 1, 1))
    assert result[0]["total_days"] == 30
    assert result[0]["total_hours"] == 240


def test_get_all_quotas_unlimited_type():
    leave_types = [FakeLeaveType("marriage", "unlimited")]
    result = get_all_quotas("2024-01-01", leave_types, as_of=date(2025, 1, 1))
    assert result[0]["total_days"] is None
    assert result[0]["total_hours"] is None
    assert result[0]["note"] == "無上限"
