import asyncio
import json
import os
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

import app.account_store as account_store
from app import web_policy


RULES = [
    {"kind": "url", "effect": "allow", "value": "https://example.com/article", "access": "read"},
    {"kind": "phrase", "effect": "allow", "value": "Apollo 11", "access": "read"},
]


def test_public_web_read_is_general_and_deny_rules_win():
    assert web_policy.select_web_query("Apollo 11", []) == "Apollo 11"
    assert web_policy.select_web_query("Tell me about APOLLO 11 today", RULES) == "Tell me about APOLLO 11 today"
    assert web_policy.allowed_page("https://example.net/page", [])
    assert web_policy.select_web_query("Summarize https://example.com/article", RULES) == "https://example.com/article"
    assert web_policy.select_web_query("Read https://example.com/other", RULES) == "https://example.com/other"
    denied = RULES + [{"kind": "phrase", "effect": "deny", "value": "secret"}]
    with pytest.raises(ValueError, match="denied phrase"):
        web_policy.select_web_query("Apollo 11 secret", denied)
    denied_url = RULES + [{"kind": "url", "effect": "deny", "value": "https://example.com/article"}]
    assert not web_policy.allowed_page("https://example.com/article", denied_url)
    with pytest.raises(ValueError, match="blocked"):
        web_policy.select_web_query("Read https://example.com/article", denied_url)
    assert not web_policy.allowed_page("https://example.com/article?submit=true", RULES)


def test_allowed_url_with_parentheses_and_sentence_punctuation():
    url = "https://example.com/Article_(topic)"
    rules = web_policy.normalize_rules([{"kind": "url", "effect": "allow", "value": url}])
    assert web_policy.select_web_query(f"Summarize {url}", rules) == rules[0]["value"]
    assert web_policy.select_web_query(f"Summarize {url}.", rules) == rules[0]["value"]
    with pytest.raises(ValueError, match="blocked"):
        web_policy.select_web_query(
            "Read https://example.com/article)",
            web_policy.normalize_rules(
                RULES + [{"kind": "url", "effect": "deny", "value": "https://example.com/article"}]
            ),
        )


def test_write_rules_are_independent_and_do_not_affect_read_access():
    url = RULES[0]["value"]
    write_allow = {"kind": "url", "effect": "allow", "value": url, "access": "write"}
    write_deny = {"kind": "url", "effect": "deny", "value": url, "access": "write"}
    write_phrase = {"kind": "phrase", "effect": "deny", "value": "Apollo", "access": "write"}
    assert web_policy.allowed_page(url, [write_allow])
    assert web_policy.select_web_query("Apollo 11", [write_allow]) == "Apollo 11"
    rules = web_policy.normalize_rules(RULES + [write_allow, write_deny, write_phrase])
    assert web_policy.allowed_page(url, rules)
    assert web_policy.select_web_query("Apollo 11", rules) == "Apollo 11"
    with pytest.raises(ValueError, match="Duplicate"):
        web_policy.normalize_rules([write_allow, write_allow])
    with pytest.raises(ValueError, match="Invalid"):
        web_policy.normalize_rules([{**write_allow, "access": "other"}])


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL is not configured")
def test_rules_persist_separately_for_each_user(monkeypatch):
    async def exercise():
        database_url = os.environ["TEST_DATABASE_URL"]
        schema = "test_web_rules_" + uuid.uuid4().hex
        admin_engine = create_async_engine(database_url)
        async with admin_engine.begin() as connection:
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        engine = create_async_engine(database_url, connect_args={"server_settings": {"search_path": schema}})
        try:
            monkeypatch.setattr(account_store, "_get_engine", lambda: engine)
            monkeypatch.setattr(web_policy, "_get_engine", lambda: engine)
            monkeypatch.setattr(account_store, "_tables_ready", False)
            await account_store._ensure_tables()
            async with engine.begin() as connection:
                await connection.execute(text("""
                    INSERT INTO chat_users (id, username, password_hash)
                    VALUES (1, 'user_one', 'hash'), (2, 'user_two', 'hash')
                """))
            assert await web_policy.get_web_rules(1) == []
            legacy_rules = [{key: value for key, value in rule.items() if key != "access"} for rule in RULES]
            async with engine.begin() as connection:
                await connection.execute(text("""
                    INSERT INTO chat_user_web_rules (user_id, rules)
                    VALUES (1, CAST(:rules AS JSONB))
                """), {"rules": json.dumps(legacy_rules)})
            assert await web_policy.get_web_rules(1) == RULES
            assert await web_policy.save_web_rules(1, RULES, can_add=False, can_remove=False) == RULES
            write_rule = {**RULES[0], "access": "write"}
            assert await web_policy.save_web_rules(1, RULES + [write_rule]) == RULES + [write_rule]
            assert await web_policy.get_web_rules(1) == RULES + [write_rule]
            with pytest.raises(PermissionError):
                await web_policy.save_web_rules(1, RULES, can_remove=False)
            with pytest.raises(PermissionError):
                await web_policy.save_web_rules(1, [write_rule, RULES[1]], can_remove=False)
            assert await web_policy.save_web_rules(1, RULES) == RULES
            assert await web_policy.get_web_rules(1) == RULES
            assert await web_policy.get_web_rules(2) == []
            await web_policy.save_web_rules(2, [{"kind": "phrase", "effect": "deny", "value": "secret"}])
            assert await web_policy.get_web_rules(1) == RULES
            with pytest.raises(ValueError, match="Duplicate"):
                await web_policy.save_web_rules(1, RULES + [RULES[0]])
            assert await web_policy.get_web_rules(1) == RULES
        finally:
            await engine.dispose()
            async with admin_engine.begin() as connection:
                await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await admin_engine.dispose()

    asyncio.run(exercise())
