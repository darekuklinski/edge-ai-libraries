# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

import json
from typing import Any, Literal

from sqlalchemy import text

from .account_store import _ensure_tables, _get_engine
from .roles import WEB_WRITE_PERMISSION, WEB_WRITE_ROLE_KEY

ACKNOWLEDGMENT_VERSION = "web-write-risks-v1"


async def initialize_web_write(connection) -> None:
    await connection.execute(text("""
        CREATE TABLE IF NOT EXISTS chat_web_write_requests (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES chat_users(id) ON DELETE CASCADE,
            first_name VARCHAR(128) NOT NULL,
            last_name VARCHAR(128) NOT NULL,
            email VARCHAR(254) NOT NULL,
            acknowledgment_version TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'approved', 'denied')),
            requested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            reviewed_at TIMESTAMPTZ,
            reviewed_by BIGINT REFERENCES chat_users(id) ON DELETE SET NULL
        )
    """))
    await connection.execute(text("""
        CREATE UNIQUE INDEX IF NOT EXISTS chat_web_write_one_pending
        ON chat_web_write_requests (user_id) WHERE status = 'pending'
    """))
    await connection.execute(text("""
        CREATE TABLE IF NOT EXISTS chat_web_write_audit (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES chat_users(id),
            model_name TEXT NOT NULL,
            destination TEXT NOT NULL,
            request_data JSONB NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'sent', 'failed', 'indeterminate')),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            completed_at TIMESTAMPTZ
        )
    """))


async def get_web_write_request(user_id: int) -> dict[str, Any] | None:
    await _ensure_tables()
    async with _get_engine().connect() as connection:
        result = await connection.execute(text("""
            SELECT id, status, requested_at, reviewed_at
            FROM chat_web_write_requests WHERE user_id = :user_id
            ORDER BY id DESC LIMIT 1
        """), {"user_id": user_id})
        row = result.mappings().one_or_none()
        return dict(row) if row is not None else None


async def submit_web_write_request(user_id: int) -> dict[str, Any]:
    await _ensure_tables()
    async with _get_engine().begin() as connection:
        result = await connection.execute(text("""
            SELECT first_name, last_name, email FROM chat_users
            WHERE id = :user_id FOR UPDATE
        """), {"user_id": user_id})
        profile = result.mappings().one_or_none()
        if profile is None:
            raise ValueError("Account not found.")
        if not all(profile[field] and profile[field].strip() for field in ("first_name", "last_name", "email")):
            raise ValueError("Complete your first name, surname, and email in your profile before requesting access.")

        membership = await connection.execute(text("""
            SELECT 1 FROM chat_user_access_roles membership
            JOIN chat_access_roles role ON role.id = membership.role_id
            WHERE membership.user_id = :user_id AND role.system_key = :role_key
              AND role.permissions = CAST(:permissions AS JSONB)
        """), {
            "user_id": user_id, "role_key": WEB_WRITE_ROLE_KEY,
            "permissions": json.dumps([WEB_WRITE_PERMISSION]),
        })
        if membership.scalar_one_or_none() is not None:
            raise ValueError("Web Write access is already granted.")
        pending = await connection.execute(text("""
            SELECT id FROM chat_web_write_requests
            WHERE user_id = :user_id AND status = 'pending'
        """), {"user_id": user_id})
        if pending.scalar_one_or_none() is not None:
            raise ValueError("A Web Write request is already pending.")

        result = await connection.execute(text("""
            INSERT INTO chat_web_write_requests
                (user_id, first_name, last_name, email, acknowledgment_version)
            VALUES (:user_id, :first_name, :last_name, :email, :acknowledgment)
            RETURNING id, status, requested_at, reviewed_at
        """), {
            "user_id": user_id,
            "first_name": profile["first_name"],
            "last_name": profile["last_name"],
            "email": profile["email"],
            "acknowledgment": ACKNOWLEDGMENT_VERSION,
        })
        return dict(result.mappings().one())


async def list_web_write_requests() -> list[dict[str, Any]]:
    await _ensure_tables()
    async with _get_engine().connect() as connection:
        result = await connection.execute(text("""
            SELECT request.id, request.user_id, users.username, request.first_name,
                   request.last_name, request.email, request.status, request.requested_at,
                   request.reviewed_at
            FROM chat_web_write_requests request
            JOIN chat_users users ON users.id = request.user_id
            ORDER BY CASE WHEN request.status = 'pending' THEN 0 ELSE 1 END, request.id DESC
        """))
        return [dict(row) for row in result.mappings()]


async def review_web_write_request(
    request_id: int, reviewer_id: int, decision: Literal["approved", "denied"]
) -> dict[str, Any] | None:
    await _ensure_tables()
    async with _get_engine().begin() as connection:
        result = await connection.execute(text("""
            SELECT id, user_id, status FROM chat_web_write_requests
            WHERE id = :id FOR UPDATE
        """), {"id": request_id})
        request = result.mappings().one_or_none()
        if request is None:
            return None
        if request["status"] != "pending":
            raise ValueError("This request has already been reviewed.")
        await connection.execute(
            text("SELECT id FROM chat_users WHERE id = :id FOR UPDATE"),
            {"id": request["user_id"]},
        )
        if decision == "approved":
            role = await connection.execute(text("""
                SELECT id FROM chat_access_roles
                WHERE system_key = :system_key AND permissions = CAST(:permissions AS JSONB)
                FOR SHARE
            """), {"system_key": WEB_WRITE_ROLE_KEY, "permissions": json.dumps([WEB_WRITE_PERMISSION])})
            role_id = role.scalar_one_or_none()
            if role_id is None:
                raise ValueError("The managed Web Write role is missing or has conflicting permissions.")
            await connection.execute(text("""
                INSERT INTO chat_user_access_roles (user_id, role_id)
                VALUES (:user_id, :role_id) ON CONFLICT DO NOTHING
            """), {"user_id": request["user_id"], "role_id": role_id})
        result = await connection.execute(text("""
            UPDATE chat_web_write_requests
            SET status = :status, reviewed_at = NOW(), reviewed_by = :reviewer_id
            WHERE id = :id RETURNING id, user_id, status, requested_at, reviewed_at
        """), {"id": request_id, "reviewer_id": reviewer_id, "status": decision})
        return dict(result.mappings().one())


async def begin_web_write_audit(
    user_id: int, model_name: str, destination: str, request_data: dict[str, Any]
) -> int:
    await _ensure_tables()
    async with _get_engine().begin() as connection:
        result = await connection.execute(text("""
            INSERT INTO chat_web_write_audit (user_id, model_name, destination, request_data)
            VALUES (:user_id, :model_name, :destination, CAST(:request_data AS JSONB))
            RETURNING id
        """), {
            "user_id": user_id, "model_name": model_name, "destination": destination,
            "request_data": json.dumps(request_data),
        })
        return result.scalar_one()


async def finish_web_write_audit(
    audit_id: int, status: Literal["sent", "failed", "indeterminate"]
) -> bool:
    await _ensure_tables()
    async with _get_engine().begin() as connection:
        result = await connection.execute(text("""
            UPDATE chat_web_write_audit SET status = :status, completed_at = NOW()
            WHERE id = :id AND status = 'pending'
        """), {"id": audit_id, "status": status})
        return result.rowcount == 1


async def list_web_write_audit() -> list[dict[str, Any]]:
    await _ensure_tables()
    async with _get_engine().connect() as connection:
        result = await connection.execute(text("""
            SELECT audit.id, audit.user_id, users.username, audit.model_name,
                   audit.destination, audit.request_data, audit.status,
                   audit.created_at, audit.completed_at
            FROM chat_web_write_audit audit
            JOIN chat_users users ON users.id = audit.user_id
            ORDER BY audit.id DESC LIMIT 100
        """))
        return [dict(row) for row in result.mappings()]
