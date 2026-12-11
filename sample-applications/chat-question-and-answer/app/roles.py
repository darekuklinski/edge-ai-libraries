# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

import json
import secrets

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from .account_store import _ensure_tables, _get_engine

PERMISSIONS = (
    "models.read", "models.write", "models.add", "models.execute",
    "system_prompt.read", "system_prompt.write", "system_prompt.add", "system_prompt.remove",
    "web_access.read", "web_access.add", "web_access.remove", "web_access.write",
)
WEB_WRITE_ROLE = "Web Write"
WEB_WRITE_ROLE_KEY = "web_write"
WEB_WRITE_PERMISSION = "web_access.write"
STANDARD_PERMISSIONS = (
    "models.read", "models.write", "models.add", "models.execute",
    "web_access.read", "web_access.add", "web_access.remove",
)


async def initialize_roles(connection):
    await connection.execute(text("""
        CREATE TABLE IF NOT EXISTS chat_access_roles (
            id BIGSERIAL PRIMARY KEY,
            name VARCHAR(64) NOT NULL UNIQUE,
            permissions JSONB NOT NULL
        )
    """))
    await connection.execute(text("""
        ALTER TABLE chat_access_roles ADD COLUMN IF NOT EXISTS system_key TEXT
    """))
    await connection.execute(text("""
        CREATE UNIQUE INDEX IF NOT EXISTS chat_access_roles_system_key
        ON chat_access_roles (system_key)
    """))
    await connection.execute(text("""
        CREATE TABLE IF NOT EXISTS chat_user_access_roles (
            user_id BIGINT NOT NULL REFERENCES chat_users(id) ON DELETE CASCADE,
            role_id BIGINT NOT NULL REFERENCES chat_access_roles(id) ON DELETE CASCADE,
            PRIMARY KEY (user_id, role_id)
        )
    """))
    await connection.execute(text("""
        WITH new_role AS (
            INSERT INTO chat_access_roles (name, permissions)
            VALUES ('Standard', CAST(:permissions AS JSONB))
            ON CONFLICT (name) DO NOTHING RETURNING id
        )
        INSERT INTO chat_user_access_roles (user_id, role_id)
        SELECT users.id, new_role.id FROM chat_users users CROSS JOIN new_role
        ON CONFLICT DO NOTHING
    """), {"permissions": json.dumps(STANDARD_PERMISSIONS)})
    await connection.execute(text("""
        INSERT INTO chat_access_roles (name, permissions, system_key)
        SELECT CASE WHEN EXISTS (
            SELECT 1 FROM chat_access_roles WHERE name = :name
        ) THEN :fallback_name ELSE :name END, CAST(:permissions AS JSONB), :system_key
        ON CONFLICT (system_key) DO NOTHING
    """), {
        "name": WEB_WRITE_ROLE,
        "fallback_name": f"{WEB_WRITE_ROLE} (managed {secrets.token_hex(8)})",
        "permissions": json.dumps([WEB_WRITE_PERMISSION]),
        "system_key": WEB_WRITE_ROLE_KEY,
    })


async def get_permissions(user_id: int) -> list[str]:
    await _ensure_tables()
    async with _get_engine().connect() as connection:
        rows = await connection.execute(text("""
            SELECT roles.permissions FROM chat_access_roles roles
            JOIN chat_user_access_roles memberships ON memberships.role_id = roles.id
            WHERE memberships.user_id = :user_id
        """), {"user_id": user_id})
        return sorted({permission for row in rows for permission in row[0] if permission in PERMISSIONS})


def _validate_permissions(permissions: list[str]) -> list[str]:
    if len(set(permissions)) != len(permissions) or any(p not in PERMISSIONS for p in permissions):
        raise ValueError("Invalid or duplicate permission.")
    if WEB_WRITE_PERMISSION in permissions:
        raise ValueError("Web write access is managed through access requests.")
    return sorted(permissions)


async def list_roles():
    await _ensure_tables()
    async with _get_engine().connect() as connection:
        roles = await connection.execute(text("SELECT id, name, permissions, system_key FROM chat_access_roles ORDER BY name"))
        memberships = await connection.execute(text("SELECT user_id, role_id FROM chat_user_access_roles"))
        return [dict(row) for row in roles.mappings()], [dict(row) for row in memberships.mappings()]


async def create_role(name: str, permissions: list[str]):
    name = name.strip()
    if not name or len(name) > 64:
        raise ValueError("Role name must contain 1 to 64 characters.")
    permissions = _validate_permissions(permissions)
    await _ensure_tables()
    try:
        async with _get_engine().begin() as connection:
            result = await connection.execute(text("""
                INSERT INTO chat_access_roles (name, permissions)
                VALUES (:name, CAST(:permissions AS JSONB))
                RETURNING id, name, permissions
            """), {"name": name, "permissions": json.dumps(permissions)})
            return dict(result.mappings().one())
    except IntegrityError as error:
        raise ValueError("A role with this name already exists.") from error


async def update_role(role_id: int, permissions: list[str]):
    permissions = _validate_permissions(permissions)
    await _ensure_tables()
    async with _get_engine().begin() as connection:
        existing = await connection.execute(
            text("SELECT system_key FROM chat_access_roles WHERE id = :id FOR UPDATE"),
            {"id": role_id},
        )
        if existing.scalar_one_or_none() == WEB_WRITE_ROLE_KEY:
            raise ValueError("Web Write is a managed role.")
        result = await connection.execute(text("""
            UPDATE chat_access_roles SET permissions = CAST(:permissions AS JSONB)
            WHERE id = :id RETURNING id, name, permissions
        """), {"id": role_id, "permissions": json.dumps(permissions)})
        row = result.mappings().one_or_none()
        return dict(row) if row else None


async def set_user_roles(user_id: int, role_ids: list[int]) -> bool:
    if len(role_ids) != len(set(role_ids)):
        raise ValueError("Duplicate role.")
    await _ensure_tables()
    async with _get_engine().begin() as connection:
        user = await connection.execute(text("SELECT id FROM chat_users WHERE id = :id FOR UPDATE"), {"id": user_id})
        if user.scalar_one_or_none() is None:
            return False
        for role_id in role_ids:
            role = await connection.execute(text("SELECT id, system_key FROM chat_access_roles WHERE id = :id FOR SHARE"), {"id": role_id})
            role_row = role.mappings().one_or_none()
            if role_row is None:
                raise ValueError("Role not found.")
            if role_row["system_key"] == WEB_WRITE_ROLE_KEY:
                approval = await connection.execute(text("""
                    SELECT status FROM chat_web_write_requests
                    WHERE user_id = :user_id ORDER BY id DESC LIMIT 1
                """), {"user_id": user_id})
                if approval.scalar_one_or_none() != "approved":
                    raise ValueError("Web Write requires an approved access request.")
        await connection.execute(text("DELETE FROM chat_user_access_roles WHERE user_id = :id"), {"id": user_id})
        for role_id in role_ids:
            await connection.execute(text("""
                INSERT INTO chat_user_access_roles (user_id, role_id) VALUES (:user_id, :role_id)
            """), {"user_id": user_id, "role_id": role_id})
        return True
