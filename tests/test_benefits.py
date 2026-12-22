from datetime import date

from app.services.benefits import get_benefit_rules, build_benefits, BENEFIT_RULES


def test_benefit_rules_constant_sorted_descending_by_years():
    years = [r[0] for r in BENEFIT_RULES]
    assert years == sorted(years, reverse=True)


def test_get_benefit_rules_shape_and_known_values():
    rules = get_benefit_rules()["rules"]
    by_year = {r["years"]: r for r in rules}

    assert len(rules) == len(BENEFIT_RULES)
    # 規格第 4 節範例：滿 6 年 -> 勞基法 15 天 + 公司加給 4 天 = 19 天
    assert by_year[6] == {
        "years": 6,
        "legal_days": 15,
        "bonus_days": 4,
        "total_days": 19,
        "bonus_amount": 2000,
    }
    # 滿 10 年：勞基法第 38 條在 10 年整剛好是 15 天（10 年以上才開始 +1/年）
    assert by_year[10]["legal_days"] == 15
    assert by_year[10]["total_days"] == 22


def test_build_benefits_under_6_months_no_bonus():
    result = build_benefits("2024-01-01", date(2024, 3, 1))
    assert result["legal_days"] == 0
    assert result["bonus_days"] == 0
    assert result["bonus_amount"] == 0
    assert result["total_days"] == 0


def test_build_benefits_exactly_5_years():
    result = build_benefits("2016-06-01", date(2021, 6, 1))
    assert result["seniority_years"] == 5
    assert result["legal_days"] == 15
    assert result["bonus_days"] == 3
    assert result["bonus_amount"] == 2000
    assert result["total_days"] == 18
    assert result["calculation"] == "勞基法 15 天 + 公司加給 3 天 = 18 天"


def test_build_benefits_exactly_10_years():
    result = build_benefits("2016-06-01", date(2026, 6, 1))
    assert result["seniority_years"] == 10
    assert result["legal_days"] == 15
    assert result["bonus_days"] == 7
    assert result["bonus_amount"] == 5000
    assert result["total_days"] == 22


def test_build_benefits_just_under_1_year_no_bonus():
    # 10 個月：有勞基法 3 天，但公司加給要滿 1 年才有
    result = build_benefits("2024-01-01", date(2024, 11, 1))
    assert result["seniority_years"] == 0
    assert result["legal_days"] == 3
    assert result["bonus_days"] == 0
    assert result["bonus_amount"] == 0
