import asyncio
import os
import uuid

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

import app.account_store as account_store
import app.roles as roles
import app.server as server
import app.system_prompts as system_prompts
import app.web_policy as web_policy
import app.web_write as web_write


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL is not configured")
def test_roles_migrate_persist_and_enforce_web_rule_changes(monkeypatch):
    async def exercise():
        admin_engine = create_async_engine(os.environ["TEST_DATABASE_URL"])
        schema = "test_roles_" + uuid.uuid4().hex
        async with admin_engine.begin() as connection:
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        engine = create_async_engine(os.environ["TEST_DATABASE_URL"], connect_args={"server_settings": {"search_path": schema}})
        try:
            monkeypatch.setattr(account_store, "_get_engine", lambda: engine)
            monkeypatch.setattr(roles, "_get_engine", lambda: engine)
            monkeypatch.setattr(web_policy, "_get_engine", lambda: engine)
            monkeypatch.setattr(web_write, "_get_engine", lambda: engine)
            monkeypatch.setattr(system_prompts, "_get_engine", lambda: engine)
            monkeypatch.setattr(account_store, "_tables_ready", False)
            async with engine.begin() as connection:
                await connection.execute(text("""
                    CREATE TABLE chat_users (
                        id BIGSERIAL PRIMARY KEY, username VARCHAR(32) NOT NULL UNIQUE,
                        password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'standard',
                        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                """))
                await connection.execute(text("INSERT INTO chat_users (id, username, password_hash) VALUES (10, 'existing', 'hash')"))
                await connection.execute(text("""
                    CREATE TABLE chat_access_roles (
                        id BIGSERIAL PRIMARY KEY, name VARCHAR(64) NOT NULL UNIQUE,
                        permissions JSONB NOT NULL
                    )
                """))
                await connection.execute(text("""
                    INSERT INTO chat_access_roles (name, permissions)
                    VALUES ('Web Write', '["models.read"]'::JSONB)
                """))
            await account_store._ensure_tables()
            assert set(await roles.get_permissions(10)) == set(roles.STANDARD_PERMISSIONS)
            reader = await roles.create_role("Reader", ["system_prompt.read", "web_access.read"])
            writer = await roles.create_role("Writer", ["web_access.add"])
            assert await roles.set_user_roles(10, [reader["id"], writer["id"]])
            assert set(await roles.get_permissions(10)) == {"system_prompt.read", "web_access.read", "web_access.add"}
            await roles.update_role(writer["id"], ["web_access.remove"])
            assert "web_access.add" not in await roles.get_permissions(10)
            async with engine.begin() as connection:
                await roles.initialize_roles(connection)
            assert "models.execute" not in await roles.get_permissions(10)
            new_user = await account_store.create_account("new-user", "password123")
            assert set(await roles.get_permissions(new_user["id"])) == set(roles.STANDARD_PERMISSIONS)
            with pytest.raises(ValueError, match="Complete your first name"):
                await web_write.submit_web_write_request(10)
            await account_store.update_account_profile(10, "Ada", "Lovelace", "ada@example.com")
            first_request = await web_write.submit_web_write_request(10)
            with pytest.raises(ValueError, match="already pending"):
                await web_write.submit_web_write_request(10)
            async with engine.connect() as connection:
                web_write_role = (await connection.execute(
                    text("SELECT id FROM chat_access_roles WHERE system_key = 'web_write'")
                )).scalar_one()
                existing_role = (await connection.execute(
                    text("SELECT id, permissions FROM chat_access_roles WHERE name = 'Web Write'")
                )).one()
                assert existing_role.permissions == ["models.read"]
            await roles.update_role(existing_role.id, ["models.execute"])
            with pytest.raises(ValueError, match="approved access request"):
                await roles.set_user_roles(10, [web_write_role])
            assert (await web_write.review_web_write_request(first_request["id"], new_user["id"], "denied"))["status"] == "denied"
            second_request = await web_write.submit_web_write_request(10)
            assert (await web_write.review_web_write_request(second_request["id"], new_user["id"], "approved"))["status"] == "approved"
            assert roles.WEB_WRITE_PERMISSION in await roles.get_permissions(10)
            assert "system_prompt.read" in await roles.get_permissions(10)
            async with engine.connect() as connection:
                assigned_ids = set((await connection.execute(
                    text("SELECT role_id FROM chat_user_access_roles WHERE user_id = 10")
                )).scalars())
            assert assigned_ids == {reader["id"], writer["id"], web_write_role}
            with pytest.raises(ValueError, match="already been reviewed"):
                await web_write.review_web_write_request(second_request["id"], new_user["id"], "approved")
            with pytest.raises(ValueError, match="managed role"):
                await roles.update_role(web_write_role, [])
            entries = await web_write.list_web_write_requests()
            assert entries[0]["first_name"] == "Ada" and entries[0]["status"] == "approved"
            audit_id = await web_write.begin_web_write_audit(10, "test-model", "https://example.com/", {"body": "test data"})
            assert await web_write.finish_web_write_audit(audit_id, "sent")
            assert not await web_write.finish_web_write_audit(audit_id, "failed")
            audit = (await web_write.list_web_write_audit())[0]
            assert (audit["user_id"], audit["model_name"], audit["destination"], audit["request_data"], audit["status"]) == (
                10, "test-model", "https://example.com/", {"body": "test data"}, "sent"
            )
            with pytest.raises(ValueError, match="Role not found"):
                await roles.set_user_roles(10, [999999])
            assert "system_prompt.read" in await roles.get_permissions(10)
            rule = {"kind": "phrase", "effect": "allow", "value": "Apollo 11", "access": "read"}
            await web_policy.save_web_rules(10, [rule], can_add=True, can_remove=False)
            with pytest.raises(PermissionError):
                await web_policy.save_web_rules(10, [], can_add=True, can_remove=False)
            with pytest.raises(PermissionError):
                await web_policy.save_web_rules(10, [rule, {"kind": "phrase", "effect": "deny", "value": "secret"}], can_add=False, can_remove=True)
            assert await web_policy.get_web_rules(10) == [rule]
            await web_policy.save_web_rules(10, [], can_add=False, can_remove=True)

            async def session_user(token):
                return {"id": 10, "role": "standard"} if token == "member" else {"id": new_user["id"], "role": "admin"}

            monkeypatch.setattr(server, "get_session_user", session_user)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://test") as client:
                admin_cookie = {"chatqna_session": "admin"}
                member_cookie = {"chatqna_session": "member"}
                created = await client.post("/admin/access-roles", cookies=admin_cookie, json={
                    "name": "Prompt reader", "permissions": ["system_prompt.read"],
                })
                assert created.status_code == 201
                role_id = created.json()["id"]
                assigned = await client.put("/admin/users/10/access-roles", cookies=admin_cookie, json={"role_ids": [role_id]})
                assert assigned.status_code == 200
                assert (await client.get("/settings/system-prompts", cookies=member_cookie)).status_code == 200
                assert (await client.post("/settings/system-prompts", cookies=member_cookie, json={"name": "No", "content": "No"})).status_code == 403
                assert (await client.put(f"/admin/access-roles/{role_id}", cookies=admin_cookie, json={"permissions": []})).status_code == 200
                assert (await client.get("/settings/system-prompts", cookies=member_cookie)).status_code == 403
        finally:
            await engine.dispose()
            async with admin_engine.begin() as connection:
                await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await admin_engine.dispose()

    asyncio.run(exercise())


def test_invalid_role_permissions_are_rejected():
    with pytest.raises(ValueError, match="Invalid"):
        roles._validate_permissions(["models.unknown"])
    with pytest.raises(ValueError, match="duplicate"):
        roles._validate_permissions(["models.read", "models.read"])
    with pytest.raises(ValueError, match="access requests"):
        roles._validate_permissions(["web_access.write"])
