from app.services.leaves import build_leave_list_query, summarize_leaves


def test_admin_without_mine_sees_everyone(db, make_user, make_leave):
    admin = make_user(role="admin")
    employee = make_user(role="employee")
    make_leave(admin, reason="admin 自己的假")
    make_leave(employee, reason="員工的假")

    query, query_all_users = build_leave_list_query(db, admin)
    assert query_all_users is True
    assert query.count() == 2


def test_admin_with_mine_only_sees_own(db, make_user, make_leave):
    admin = make_user(role="admin")
    employee = make_user(role="employee")
    make_leave(admin, reason="admin 自己的假")
    make_leave(employee, reason="員工的假")

    query, query_all_users = build_leave_list_query(db, admin, mine=True)
    assert query_all_users is False
    results = query.all()
    assert len(results) == 1
    assert results[0].user_id == admin.id


def test_employee_never_sees_all_even_without_mine(db, make_user, make_leave):
    employee = make_user(role="employee")
    other = make_user(role="employee")
    make_leave(employee)
    make_leave(other)

    query, query_all_users = build_leave_list_query(db, employee)
    assert query_all_users is False
    assert query.count() == 1


def test_status_filter(db, make_user, make_leave):
    me = make_user(role="employee")
    make_leave(me, status="待審核")
    make_leave(me, status="已通過")

    query, _ = build_leave_list_query(db, me, status_filter="已通過")
    results = query.all()
    assert len(results) == 1
    assert results[0].status == "已通過"


def test_date_range_filter(db, make_user, make_leave):
    me = make_user(role="employee")
    make_leave(me, start_date="2026-01-10")
    make_leave(me, start_date="2026-03-10")
    make_leave(me, start_date="2026-06-10")

    query, _ = build_leave_list_query(db, me, start_date="2026-02-01", end_date="2026-04-01")
    results = query.all()
    assert len(results) == 1
    assert results[0].start_date == "2026-03-10"


def test_search_matches_reason(db, make_user, make_leave):
    me = make_user(role="employee")
    make_leave(me, reason="感冒看醫生")
    make_leave(me, reason="家庭旅遊")

    query, _ = build_leave_list_query(db, me, search="感冒")
    results = query.all()
    assert len(results) == 1
    assert "感冒" in results[0].reason


def test_search_matches_applicant_name_for_manager(db, make_user, make_leave):
    admin = make_user(role="admin")
    employee = make_user(role="employee", name="王小明")
    make_leave(admin, reason="無關原因")
    make_leave(employee, reason="無關原因")

    query, _ = build_leave_list_query(db, admin, search="王小明")
    results = query.all()
    assert len(results) == 1
    assert results[0].user_id == employee.id


def test_summarize_leaves_only_counts_approved_and_revoked(db, make_user, make_leave):
    me = make_user(role="employee")
    make_leave(me, status="待審核", hours=8)
    make_leave(me, status="已拒絕", hours=8)
    make_leave(me, status="已取消", hours=8)
    make_leave(me, status="已通過", hours=8, start_date="2026-03-01", end_date="2026-03-01")
    make_leave(me, status="已銷假", hours=8, start_date="2026-05-01", end_date="2026-05-01")

    result = summarize_leaves(db, me.id, "2026-01-01", "2026-12-31")
    assert result["total_count"] == 2
    assert result["total_hours"] == 16


def test_summarize_leaves_groups_by_type_and_month(db, make_user, make_leave_type, make_leave):
    me = make_user(role="employee")
    make_leave_type(code="annual", name="特休")
    make_leave_type(code="sick", name="病假", quota_type="fixed", quota_hours=240, sort_order=2)

    make_leave(me, type="annual", start_date="2026-03-05", end_date="2026-03-05", hours=8)
    make_leave(me, type="annual", start_date="2026-03-20", end_date="2026-03-20", hours=8)
    make_leave(me, type="sick", start_date="2026-04-01", end_date="2026-04-01", hours=16)

    result = summarize_leaves(db, me.id, "2026-01-01", "2026-12-31")
    by_type = {r["type"]: r for r in result["by_type"]}
    by_month = {r["month"]: r for r in result["by_month"]}

    assert by_type["特休"] == {"type": "特休", "count": 2, "total_hours": 16}
    assert by_type["病假"] == {"type": "病假", "count": 1, "total_hours": 16}
    assert by_month["2026-03"]["count"] == 2
    assert by_month["2026-04"]["total_hours"] == 16


def test_summarize_leaves_respects_date_range(db, make_user, make_leave):
    me = make_user(role="employee")
    make_leave(me, start_date="2025-12-31", end_date="2025-12-31")
    make_leave(me, start_date="2026-06-15", end_date="2026-06-15")

    result = summarize_leaves(db, me.id, "2026-01-01", "2026-12-31")
    assert result["total_count"] == 1
