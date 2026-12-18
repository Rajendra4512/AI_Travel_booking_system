"""
Focused unit & PostgreSQL integration tests for `auth_rbac.py`.

Covers:
1. Salted scrypt password hashing and verification.
2. Authentication, role permissions, and PermissionError enforcement.
3. Tenant isolation on saved travel plans (`admin` vs `planner` vs `viewer`).
4. Persistent session tokens, live role refresh, deactivation revocation, and logout.
5. Audit log recording and automatic test-row cleanup.
"""

import uuid
import auth_rbac as rbac


# ── Unit Test: Password Hashing ───────────────────────────────────────────────
def test_password_hashing():
    """Verify unique salts, valid password match, and rejection of bad passwords/hashes."""
    h1 = rbac.hash_password("SecretPass123!")
    h2 = rbac.hash_password("SecretPass123!")
    assert h1 != h2, "Each password hash must use a unique random salt"
    assert rbac.verify_password("SecretPass123!", h1)
    assert not rbac.verify_password("WrongPass123!", h1)
    assert not rbac.verify_password("SecretPass123!", "invalid_format")


# ── Integration Test: Full RBAC & Session Lifecycle ───────────────────────────
def test_rbac_end_to_end():
    """Run end-to-end RBAC checks against PostgreSQL using isolated temporary test users."""
    rbac.init_rbac_db()

    # Create isolated temporary admin, planner, and viewer users for testing
    suffix = uuid.uuid4().hex[:6]
    admin_name = f"test_admin_{suffix}"
    planner_name = f"test_planner_{suffix}"
    viewer_name = f"test_viewer_{suffix}"

    with rbac._connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO rbac_users (username, password_hash, role, is_active)
            VALUES (%s, %s, 'admin', TRUE);
            """,
            (admin_name, rbac.hash_password("AdminPass123!")),
        )

    admin = rbac.authenticate(admin_name, "AdminPass123!")
    assert admin is not None and admin["role"] == "admin"
    assert rbac.authenticate(admin_name, "WrongPass!") is None

    try:
        rbac.create_user(admin, planner_name, "PlanPass123!", "planner")
        rbac.create_user(admin, viewer_name, "ViewPass123!", "viewer")

        planner = rbac.authenticate(planner_name, "PlanPass123!")
        viewer = rbac.authenticate(viewer_name, "ViewPass123!")
        assert planner is not None and planner["role"] == "planner"
        assert viewer is not None and viewer["role"] == "viewer"

        # Permission enforcement
        assert rbac.has_permission("admin", "users:manage")
        assert rbac.has_permission("planner", "plan:create")
        assert not rbac.has_permission("planner", "users:manage")
        assert not rbac.has_permission("viewer", "plan:create")

        # Viewer cannot create plans or manage users
        for fn in (
            lambda: rbac.save_travel_plan(viewer, "q", "f.md", "body", 1),
            lambda: rbac.list_users(viewer),
            lambda: rbac.list_audit_logs(viewer),
            lambda: rbac.list_users(planner),
        ):
            try:
                fn()
                raise AssertionError("Expected PermissionError")
            except PermissionError:
                pass

        # Tenant isolation on saved plans
        rbac.save_travel_plan(admin, "Admin Japan Trip", f"admin_{suffix}.md", "# Admin", 2)
        rbac.save_travel_plan(planner, "Planner Paris Trip", f"planner_{suffix}.md", "# Planner", 2)

        planner_plans = rbac.list_travel_plans(planner)
        assert all(p["username"] == planner_name for p in planner_plans)
        assert any(p["filename"] == f"planner_{suffix}.md" for p in planner_plans)

        viewer_plans = rbac.list_travel_plans(viewer)
        assert viewer_plans == []

        admin_plans = rbac.list_travel_plans(admin)
        admin_files = {p["filename"] for p in admin_plans}
        assert f"admin_{suffix}.md" in admin_files and f"planner_{suffix}.md" in admin_files

        # Persistent session token lifecycle & revocation on deactivation
        tok = rbac.create_session(viewer_name, ttl_hours=24)
        resolved = rbac.get_user_by_session(tok)
        assert resolved is not None and resolved["username"] == viewer_name

        # Role update & deactivation enforcement
        rbac.update_user_role(admin, viewer_name, "planner")
        resolved_after_role = rbac.get_user_by_session(tok)
        assert resolved_after_role is not None and resolved_after_role["role"] == "planner"

        rbac.set_user_active(admin, viewer_name, False)
        assert rbac.authenticate(viewer_name, "ViewPass123!") is None
        assert rbac.get_user_by_session(tok) is None

        # Explicit logout revocation
        p_tok = rbac.create_session(planner_name, ttl_hours=24)
        assert rbac.get_user_by_session(p_tok) is not None
        rbac.record_logout(planner, p_tok)
        assert rbac.get_user_by_session(p_tok) is None

        # Audit log recorded actions
        logs = rbac.list_audit_logs(admin, limit=20)
        actions = {log["action"] for log in logs}
        assert {"login_success", "user_created", "plan_created", "role_updated", "user_deactivated"}.issubset(actions)
    finally:
        # Clean up test rows so the live DB stays tidy
        with rbac._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM rbac_plans WHERE filename IN (%s, %s);", (f"admin_{suffix}.md", f"planner_{suffix}.md"))
            cur.execute("DELETE FROM rbac_users WHERE username IN (%s, %s, %s);", (admin_name, planner_name, viewer_name))
            cur.execute(
                "DELETE FROM rbac_audit_log WHERE actor IN (%s, %s, %s) OR target IN (%s, %s, %s);",
                (admin_name, planner_name, viewer_name, admin_name, planner_name, viewer_name),
            )


# ── Script Entrypoint ─────────────────────────────────────────────────────────
if __name__ == "__main__":
    test_password_hashing()
    test_rbac_end_to_end()
    print("ALL_RBAC_TESTS_PASSED")
