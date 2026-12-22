from datetime import date

from app.leave_quota import calc_annual_leave_days, calc_seniority_months

# 公司在勞基法特休之外另加給天數，滿 3 年後每年至少多 1 天（勞基法本身在 5～9 年停滯在 15 天）
# (滿幾年, 加給天數, 年資獎金)，由高到低排列
BENEFIT_RULES = [
    (10, 7, 5000),
    (9, 7, 2000),
    (8, 6, 2000),
    (7, 5, 2000),
    (6, 4, 2000),
    (5, 3, 2000),
    (4, 3, 1300),
    (3, 2, 1300),
    (2, 1, 1000),
    (1, 1, 1000),
]

_REF_DATE = date(2000, 1, 1)  # 只用來推算「剛滿 N 年」的勞基法天數，年份本身無意義


def _legal_days_for_full_years(years: int) -> int:
    """重用 calc_annual_leave_days，取得剛滿 N 年（無額外月份）對應的勞基法天數"""
    return calc_annual_leave_days(_REF_DATE, _REF_DATE.replace(year=_REF_DATE.year + years))


def _match_bonus(years: int) -> tuple[int, int]:
    """依年資取最高一級加給天數與年資獎金；未滿 1 年不適用公司加給"""
    for threshold, bonus_days, bonus_amount in BENEFIT_RULES:
        if years >= threshold:
            return bonus_days, bonus_amount
    return 0, 0


def get_benefit_rules() -> dict:
    """公司全部年資福利規則（不含個人資料）"""
    rows = []
    for threshold, bonus_days, bonus_amount in sorted(BENEFIT_RULES, key=lambda r: r[0]):
        legal_days = _legal_days_for_full_years(threshold)
        rows.append({
            "years": threshold,
            "legal_days": legal_days,
            "bonus_days": bonus_days,
            "total_days": legal_days + bonus_days,
            "bonus_amount": bonus_amount,
        })
    return {"rules": rows}


def build_benefits(hire_date_str: str, as_of: date) -> dict:
    """給定到職日與基準日，算出年資、勞基法特休、公司加給後的合計天數與年資獎金"""
    hire = date.fromisoformat(hire_date_str)
    years, months = calc_seniority_months(hire, as_of)
    legal_days = calc_annual_leave_days(hire, as_of)
    bonus_days, bonus_amount = _match_bonus(years)
    total_days = legal_days + bonus_days
    return {
        "as_of": as_of.isoformat(),
        "seniority_years": years,
        "seniority_months": months,
        "legal_days": legal_days,
        "bonus_days": bonus_days,
        "total_days": total_days,
        "bonus_amount": bonus_amount,
        "calculation": f"勞基法 {legal_days} 天 + 公司加給 {bonus_days} 天 = {total_days} 天",
    }
