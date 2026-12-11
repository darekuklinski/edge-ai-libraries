# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

import json
import re
from typing import Literal, TypedDict

from sqlalchemy import text

from .account_store import _ensure_tables, _get_engine
from .read_only_web import PageFetchError, normalize_page_url


class _WebRuleFields(TypedDict):
    kind: Literal["url", "phrase"]
    effect: Literal["allow", "deny"]
    value: str


class WebRule(_WebRuleFields, total=False):
    access: Literal["read", "write"]


def normalize_rules(rules: list[WebRule]) -> list[WebRule]:
    if len(rules) > 100:
        raise ValueError("At most 100 web rules are allowed.")
    normalized: list[WebRule] = []
    seen = set()
    for rule in rules:
        value = rule["value"].strip()
        access = rule.get("access", "read")
        if rule["kind"] not in ("url", "phrase") or rule["effect"] not in ("allow", "deny") or access not in ("read", "write"):
            raise ValueError("Invalid web rule.")
        if not value or any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError("A rule value is required and cannot contain control characters.")
        if rule["kind"] == "url":
            if len(value) > 2048:
                raise ValueError("URL is too long.")
            try:
                value = normalize_page_url(value)
            except PageFetchError as error:
                raise ValueError(str(error)) from error
        elif len(value) > 160 or "://" in value:
            raise ValueError("Search phrases must be at most 160 characters and cannot contain URLs.")
        key = (rule["kind"], rule["effect"], access, value.casefold() if rule["kind"] == "phrase" else value)
        if key in seen:
            raise ValueError("Duplicate web rule.")
        seen.add(key)
        normalized.append({"kind": rule["kind"], "effect": rule["effect"], "value": value, "access": access})
    return normalized


async def initialize_web_policy(connection) -> None:
    await connection.execute(text("""
        CREATE TABLE IF NOT EXISTS chat_user_web_rules (
            user_id BIGINT PRIMARY KEY REFERENCES chat_users(id) ON DELETE CASCADE,
            rules JSONB NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
    """))


async def get_web_rules(user_id: int) -> list[WebRule]:
    await _ensure_tables()
    async with _get_engine().connect() as connection:
        result = await connection.execute(
            text("SELECT rules FROM chat_user_web_rules WHERE user_id = :user_id"),
            {"user_id": user_id},
        )
        rules = result.scalar_one_or_none() or []
        return [{**rule, "access": rule.get("access", "read")} for rule in rules]


async def save_web_rules(
    user_id: int, rules: list[WebRule], *, can_add: bool = True, can_remove: bool = True,
) -> list[WebRule]:
    rules = normalize_rules(rules)
    await _ensure_tables()
    async with _get_engine().begin() as connection:
        await connection.execute(text("SELECT id FROM chat_users WHERE id = :user_id FOR UPDATE"), {"user_id": user_id})
        existing = await connection.execute(text(
            "SELECT rules FROM chat_user_web_rules WHERE user_id = :user_id"
        ), {"user_id": user_id})
        old_rules = existing.scalar_one_or_none() or []
        key = lambda rule: (rule["kind"], rule["effect"], rule["value"], rule.get("access", "read"))
        old = {key(rule) for rule in old_rules}
        new = {key(rule) for rule in rules}
        if (new - old and not can_add) or (old - new and not can_remove):
            raise PermissionError("Insufficient permission to change web access rules.")
        await connection.execute(text("""
            INSERT INTO chat_user_web_rules (user_id, rules)
            VALUES (:user_id, CAST(:rules AS JSONB))
            ON CONFLICT (user_id) DO UPDATE SET rules = EXCLUDED.rules, updated_at = NOW()
        """), {"user_id": user_id, "rules": json.dumps(rules)})
    return rules


def allowed_page(url: str, rules: list[WebRule]) -> bool:
    try:
        normalized = normalize_page_url(url)
    except PageFetchError:
        return False
    return not any(
        rule.get("access", "read") == "read"
        and rule["kind"] == "url"
        and rule["effect"] == "deny"
        and rule["value"] == normalized
        for rule in rules
    )


def select_web_query(question: str, rules: list[WebRule]) -> str:
    rules = [rule for rule in rules if rule.get("access", "read") == "read"]
    lowered = question.casefold()
    if any(rule["kind"] == "phrase" and rule["effect"] == "deny" and rule["value"].casefold() in lowered for rule in rules):
        raise ValueError("Web access is blocked by a denied phrase in Settings.")
    urls = re.findall(r"https://[^\s<>\"']+", question, flags=re.IGNORECASE)
    if urls:
        if len(urls) != 1:
            raise ValueError("Ask about one public HTTPS URL at a time.")
        url = urls[0].rstrip(".,;")
        while url.endswith((")", "]")):
            opening, closing = ("(", ")") if url.endswith(")") else ("[", "]")
            if url.count(closing) <= url.count(opening):
                break
            url = url[:-1]
        try:
            normalized = normalize_page_url(url)
        except PageFetchError as error:
            raise ValueError("The requested URL must be a public HTTPS page.") from error
        if any(
            rule["kind"] == "url" and rule["effect"] == "deny" and rule["value"] == normalized
            for rule in rules
        ):
            raise ValueError("The requested URL is blocked by your web settings.")
        return normalized
    if not question.strip():
        raise ValueError("A web search query is required.")
    return question.strip()
