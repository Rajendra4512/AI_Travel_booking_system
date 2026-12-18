"""
PostgreSQL-backed Authentication & Role-Based Access Control (RBAC)
for the AI Travel Planning System.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from typing import Any

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

load_dotenv(override=True)

# ── Role & Permission Matrix ──────────────────────────────────────────────────
ROLES: tuple[str, ...] = ("admin", "planner", "viewer")

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "admin": frozenset(
        {
            "plan:create",
            "plan:view_own",
            "plan:view_all",
            "users:manage",
            "audit:view",
        }
    ),
    "planner": frozenset(
        {
            "plan:create",
            "plan:view_own",
        }
    ),
    "viewer": frozenset(
        {
            "plan:view_own",
        }
    ),
}

# ── Password Hashing Parameters (scrypt) ──────────────────────────────────────
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32


# ── Database Connection Helpers ───────────────────────────────────────────────
def _get_database_url() -> str:
    """Read DATABASE_URL from environment or fail fast if unconfigured."""
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not configured.")
    return url


def _connect() -> psycopg.Connection[dict[str, Any]]:
    """Open an autocommit PostgreSQL connection returning dict rows."""
    return psycopg.connect(
        _get_database_url(),
        autocommit=True,
        row_factory=dict_row,
    )


# ── Password Hashing & Verification ───────────────────────────────────────────
def hash_password(password: str) -> str:
    """Hash a plaintext password using per-user random salt and scrypt."""
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored `scrypt$<salt>$<hash>` string in constant time."""
    try:
        scheme, salt_hex, hash_hex = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
    except (ValueError, AttributeError):
        return False

    actual = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return hmac.compare_digest(actual, expected)


# ── Permission Checks ─────────────────────────────────────────────────────────
def has_permission(role: str, permission: str) -> bool:
    """Return True if the given role grants the requested permission string."""
    return permission in ROLE_PERMISSIONS.get(role, frozenset())


def require_permission(user: dict[str, Any] | None, permission: str) -> None:
    """Raise PermissionError unless `user` is active and holds `permission`."""
    if not user or not user.get("is_active", False):
        raise PermissionError("Authentication required.")
    if not has_permission(user.get("role", ""), permission):
        raise PermissionError(
            f"Role '{user.get('role')}' lacks required permission '{permission}'."
        )


# ── Schema Initialization & Default User Seeding ──────────────────────────────
def init_rbac_db() -> None:
    """Create RBAC tables if missing and seed default users idempotently."""
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS rbac_users (
                id SERIAL PRIMARY KEY,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('admin', 'planner', 'viewer')),
                is_active BOOLEAN NOT NULL DEFAULT TRUE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS rbac_plans (
                id SERIAL PRIMARY KEY,
                username TEXT NOT NULL REFERENCES rbac_users(username) ON DELETE CASCADE,
                query TEXT NOT NULL,
                filename TEXT NOT NULL,
                content TEXT NOT NULL,
                llm_calls INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS rbac_audit_log (
                id SERIAL PRIMARY KEY,
                actor TEXT NOT NULL,
                action TEXT NOT NULL,
                target TEXT NOT NULL DEFAULT '',
                details TEXT NOT NULL DEFAULT '',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS rbac_sessions (
                token_hash TEXT PRIMARY KEY,
                username TEXT NOT NULL REFERENCES rbac_users(username) ON DELETE CASCADE,
                expires_at TIMESTAMPTZ NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_rbac_plans_username ON rbac_plans (username, created_at DESC);"
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_rbac_audit_created ON rbac_audit_log (created_at DESC);"
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_rbac_sessions_expires ON rbac_sessions (expires_at);"
        )

    seed_default_users()


def seed_default_users() -> None:
    """Seed initial local users if they do not already exist."""
    defaults = [
        ("rajendra_user", os.getenv("RBAC_ADMIN_PASSWORD", "Admin@1234"), "admin"),
        ("planner_demo", os.getenv("RBAC_PLANNER_PASSWORD", "Planner@1234"), "planner"),
        ("viewer_demo", os.getenv("RBAC_VIEWER_PASSWORD", "Viewer@1234"), "viewer"),
    ]
    with _connect() as conn, conn.cursor() as cur:
        for username, password, role in defaults:
            cur.execute(
                """
                INSERT INTO rbac_users (username, password_hash, role, is_active)
                VALUES (%s, %s, %s, TRUE)
                ON CONFLICT (username) DO NOTHING;
                """,
                (username, hash_password(password), role),
            )


# ── Audit Logging & Authentication ────────────────────────────────────────────
def _record_audit(actor: str, action: str, target: str = "", details: str = "") -> None:
    """Append an immutable security/activity event to `rbac_audit_log`."""
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO rbac_audit_log (actor, action, target, details)
            VALUES (%s, %s, %s, %s);
            """,
            (actor, action, target, details),
        )


def authenticate(username: str, password: str) -> dict[str, Any] | None:
    """Validate credentials against `rbac_users`, audit the attempt, and return user metadata."""
    clean_user = (username or "").strip()
    if not clean_user or not password:
        return None

    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, username, password_hash, role, is_active, created_at
            FROM rbac_users
            WHERE username = %s;
            """,
            (clean_user,),
        )
        row = cur.fetchone()

    if not row or not row["is_active"]:
        _record_audit(clean_user or "anonymous", "login_failed", clean_user, "inactive or unknown user")
        return None

    if not verify_password(password, row["password_hash"]):
        _record_audit(clean_user, "login_failed", clean_user, "invalid credentials")
        return None

    _record_audit(clean_user, "login_success", clean_user, f"role={row['role']}")
    return {
        "id": row["id"],
        "username": row["username"],
        "role": row["role"],
        "is_active": row["is_active"],
    }


# ── Persistent Session Token Management ───────────────────────────────────────
def _hash_token(token: str) -> str:
    """Compute SHA-256 hex digest of a session token so raw tokens are never stored in DB."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(username: str, ttl_hours: int = 24) -> str:
    """Create a persistent DB-backed session token (stored hashed in PostgreSQL)."""
    token = secrets.token_urlsafe(32)
    token_hash = _hash_token(token)
    with _connect() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM rbac_sessions WHERE expires_at <= NOW();")
        cur.execute(
            """
            INSERT INTO rbac_sessions (token_hash, username, expires_at)
            VALUES (%s, %s, NOW() + (%s * INTERVAL '1 hour'));
            """,
            (token_hash, username, ttl_hours),
        )
    return token


def get_user_by_session(token: str | None) -> dict[str, Any] | None:
    """Resolve an active, non-expired session token to the current user record."""
    if not token:
        return None
    token_hash = _hash_token(token)
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT u.id, u.username, u.role, u.is_active
            FROM rbac_sessions s
            JOIN rbac_users u ON u.username = s.username
            WHERE s.token_hash = %s
              AND s.expires_at > NOW()
              AND u.is_active = TRUE;
            """,
            (token_hash,),
        )
        row = cur.fetchone()
    return dict(row) if row else None


def revoke_session(token: str | None) -> None:
    """Delete a single session token from `rbac_sessions`."""
    if not token:
        return
    with _connect() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM rbac_sessions WHERE token_hash = %s;", (_hash_token(token),))


def revoke_user_sessions(username: str) -> None:
    """Invalidate all active sessions belonging to `username` (e.g., on account deactivation)."""
    with _connect() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM rbac_sessions WHERE username = %s;", (username,))


def record_logout(user: dict[str, Any] | None, session_token: str | None = None) -> None:
    """Revoke the current session token and write a logout event to the audit log."""
    revoke_session(session_token)
    if user and user.get("username"):
        _record_audit(user["username"], "logout", user["username"])


# ── Admin User Management Operations ──────────────────────────────────────────
def create_user(
    actor: dict[str, Any],
    username: str,
    password: str,
    role: str,
) -> dict[str, Any]:
    """Create a new user account (requires `users:manage` permission)."""
    require_permission(actor, "users:manage")
    clean_user = (username or "").strip()
    if not clean_user or len(clean_user) < 3 or " " in clean_user:
        raise ValueError("Username must be at least 3 characters with no spaces.")
    if role not in ROLES:
        raise ValueError(f"Invalid role '{role}'. Must be one of {ROLES}.")

    pw_hash = hash_password(password)
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO rbac_users (username, password_hash, role, is_active)
            VALUES (%s, %s, %s, TRUE)
            RETURNING id, username, role, is_active, created_at;
            """,
            (clean_user, pw_hash, role),
        )
        created = cur.fetchone()

    _record_audit(actor["username"], "user_created", clean_user, f"role={role}")
    return dict(created)


def update_user_role(
    actor: dict[str, Any],
    target_username: str,
    new_role: str,
) -> None:
    """Change a user's RBAC role while preventing self-demotion of the active admin."""
    require_permission(actor, "users:manage")
    if new_role not in ROLES:
        raise ValueError(f"Invalid role '{new_role}'. Must be one of {ROLES}.")
    if actor["username"] == target_username and new_role != "admin":
        raise ValueError("You cannot demote your own active admin account.")

    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE rbac_users
            SET role = %s, updated_at = NOW()
            WHERE username = %s;
            """,
            (new_role, target_username),
        )
        if cur.rowcount == 0:
            raise ValueError(f"User '{target_username}' not found.")

    _record_audit(actor["username"], "role_updated", target_username, f"new_role={new_role}")


def set_user_active(
    actor: dict[str, Any],
    target_username: str,
    is_active: bool,
) -> None:
    """Enable or disable a user account and revoke active sessions upon deactivation."""
    require_permission(actor, "users:manage")
    if actor["username"] == target_username and not is_active:
        raise ValueError("You cannot deactivate your own active admin account.")

    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE rbac_users
            SET is_active = %s, updated_at = NOW()
            WHERE username = %s;
            """,
            (is_active, target_username),
        )
        if cur.rowcount == 0:
            raise ValueError(f"User '{target_username}' not found.")

    if not is_active:
        revoke_user_sessions(target_username)

    _record_audit(
        actor["username"],
        "user_activated" if is_active else "user_deactivated",
        target_username,
    )


def change_password(
    actor: dict[str, Any],
    target_username: str,
    new_password: str,
) -> None:
    """Update a user's password (allowed for self or any admin with `users:manage`)."""
    if not actor or not actor.get("is_active", False):
        raise PermissionError("Authentication required.")
    if actor["username"] != target_username:
        require_permission(actor, "users:manage")

    pw_hash = hash_password(new_password)
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE rbac_users
            SET password_hash = %s, updated_at = NOW()
            WHERE username = %s;
            """,
            (pw_hash, target_username),
        )
        if cur.rowcount == 0:
            raise ValueError(f"User '{target_username}' not found.")

    _record_audit(actor["username"], "password_changed", target_username)


def list_users(actor: dict[str, Any]) -> list[dict[str, Any]]:
    """Return all registered users without password hashes (admin only)."""
    require_permission(actor, "users:manage")
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, username, role, is_active, created_at, updated_at
            FROM rbac_users
            ORDER BY id ASC;
            """
        )
        return [dict(r) for r in cur.fetchall()]


# ── Tenant-Isolated Travel Plan Storage & Audit Queries ───────────────────────
def save_travel_plan(
    user: dict[str, Any],
    query: str,
    filename: str,
    content: str,
    llm_calls: int,
) -> int:
    """Persist a generated Markdown travel plan linked to the authenticated user."""
    require_permission(user, "plan:create")
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO rbac_plans (username, query, filename, content, llm_calls)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id;
            """,
            (user["username"], query, filename, content, llm_calls),
        )
        plan_id = cur.fetchone()["id"]

    _record_audit(user["username"], "plan_created", filename, f"llm_calls={llm_calls}")
    return int(plan_id)


def list_travel_plans(user: dict[str, Any], limit: int = 50) -> list[dict[str, Any]]:
    """Return saved travel plans scoped by role (all plans for admin; own plans only otherwise)."""
    require_permission(user, "plan:view_own")
    can_view_all = has_permission(user["role"], "plan:view_all")
    with _connect() as conn, conn.cursor() as cur:
        if can_view_all:
            cur.execute(
                """
                SELECT id, username, query, filename, content, llm_calls, created_at
                FROM rbac_plans
                ORDER BY created_at DESC
                LIMIT %s;
                """,
                (limit,),
            )
        else:
            cur.execute(
                """
                SELECT id, username, query, filename, content, llm_calls, created_at
                FROM rbac_plans
                WHERE username = %s
                ORDER BY created_at DESC
                LIMIT %s;
                """,
                (user["username"], limit),
            )
        return [dict(r) for r in cur.fetchall()]


def list_audit_logs(actor: dict[str, Any], limit: int = 50) -> list[dict[str, Any]]:
    """Return recent security/activity audit events (requires `audit:view` permission)."""
    require_permission(actor, "audit:view")
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, actor, action, target, details, created_at
            FROM rbac_audit_log
            ORDER BY created_at DESC
            LIMIT %s;
            """,
            (limit,),
        )
        return [dict(r) for r in cur.fetchall()]
