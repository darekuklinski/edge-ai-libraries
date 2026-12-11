# Copyright (C) 2025 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

import asyncio
import hmac
import os
import inspect
import json
import logging
import time
import uvicorn
from fastapi import FastAPI
from fastapi import HTTPException
from fastapi.responses import RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, SecretStr, StrictBool, field_validator
from fastapi.responses import StreamingResponse, JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from .chain import process_chunks
from .web_policy import get_web_rules, save_web_rules, select_web_query
from .roles import PERMISSIONS, create_role, get_permissions, list_roles, set_user_roles, update_role
from .web_write import (
    get_web_write_request,
    list_web_write_audit,
    list_web_write_requests,
    review_web_write_request,
    submit_web_write_request,
)
from .metrics import SystemMonitor
import httpx
from typing import Any, List, Literal
from urllib.parse import urlsplit
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from fastapi import Depends, Request, Response
from .account_store import (
    HFTokenEncryptionUnavailable,
    SESSION_COOKIE_NAME,
    SESSION_MAX_AGE_SECONDS,
    ServiceSetupIncomplete,
    authenticate_account,
    change_account_password,
    create_account,
    create_session,
    delete_managed_model_record,
    delete_session,
    get_session_user,
    get_account_profile,
    get_available_models,
    get_default_model_name,
    get_default_model_for_task,
    get_decision_model_settings,
    get_managed_model_for_removal,
    begin_managed_model_removal,
    cancel_managed_model_removal,
    has_user_huggingface_token,
    get_model_catalog,
    list_user_accounts,
    get_user_conversation_history,
    get_user_conversation_model,
    save_user_conversation_history,
    save_user_huggingface_token,
    set_user_conversation_model,
    delete_user_huggingface_token,
    ensure_service_setup,
    encrypt_model_download_token,
    get_user_huggingface_token,
    register_managed_model,
    get_thinking_preference,
    set_thinking_preference,
    set_default_model,
    set_decision_model,
    set_account_role,
    sync_installed_models,
    update_managed_model,
    update_account_profile,
)
from .model_lifecycle import ModelLifecycleError, model_lifecycle
from .system_prompts import (
    delete_prompt_assignment,
    delete_system_prompt,
    list_system_prompts,
    save_system_prompt,
    set_default_system_prompt,
    set_prompt_assignment,
)

app = FastAPI(title="Chat Question and Answer", root_path="/v1/chatqna")

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ALLOW_ORIGINS", "*").split(
        ","
    ),  # Adjust this to your needs
    allow_credentials=True,
    allow_methods=os.getenv("CORS_ALLOW_METHODS", "*").split(","),
    allow_headers=os.getenv("CORS_ALLOW_HEADERS", "*").split(","),
)

# health check LLM model server
async def check_server_health(host, server_type):
    if host.startswith(("vllm", "text", "tei")):
        return await check_health(f"http://{host}/health", server_type)
    elif host.startswith(("ovms", "openvino")):
        return await check_health(f"http://{host}/v2/health/ready", server_type)
    else:
        raise HTTPException(status_code=503, detail=f"Unknown server type for {server_type}")

async def check_health(url, server_type):
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url)
            if response.status_code == 200:
                return {"status": "healthy", "details": f"{server_type} is ready to serve"}
            else:
                raise HTTPException(status_code=503, detail=f"{server_type} is not ready to accept connections, please try after a few minutes")
        except httpx.RequestError:
            raise HTTPException(status_code=503, detail=f"{server_type} is not ready to accept connections, please try after a few minutes")

@app.get("/")
async def redirect_root_to_docs():
    return RedirectResponse("/docs")


class Message(BaseModel):
    role: str  # "user" or "assistant"
    content: str


class ThinkingBlock(BaseModel):
    """Represents a thinking process block with metadata"""
    type: str  # "reasoning" for LLM reasoning, "retrieval" for RAG, "reranking" for reranker, etc.
    title: str  # Short title for display (e.g., "Retrieving context", "Reranking results")
    details: str  # Detailed thinking/process information
    metadata: dict[str, Any] = Field(default_factory=dict)  # Additional metadata (e.g., num_docs, latency_ms)


class FileAttachment(BaseModel):
    file_name: str = Field(min_length=1, max_length=255)
    bucket_name: str = Field(min_length=1, max_length=63)


class QuestionRequest(BaseModel):
    conversation_messages: List[Message] = Field(min_length=1)
    max_tokens: int
    attachments: List[FileAttachment] = Field(default_factory=list)
    conversation_id: str | None = Field(default=None, min_length=1, max_length=128)
    allow_web: bool = False


class WebRuleRequest(BaseModel):
    kind: Literal["url", "phrase"]
    effect: Literal["allow", "deny"]
    value: str = Field(min_length=1, max_length=2048)
    access: Literal["read", "write"] = "read"


class WebRulesRequest(BaseModel):
    rules: list[WebRuleRequest] = Field(max_length=100)


class RegisterAccountRequest(BaseModel):
    username: str = Field(
        min_length=3,
        max_length=32,
        pattern=r"^[A-Za-z0-9_.-]+$",
    )
    password: str = Field(min_length=8, max_length=128)


class LoginAccountRequest(BaseModel):
    username: str = Field(max_length=32)
    password: str = Field(max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class AccountProfileRequest(BaseModel):
    first_name: str | None = Field(default=None, max_length=128)
    last_name: str | None = Field(default=None, max_length=128)
    email: str | None = Field(default=None, max_length=254)

    @field_validator("first_name", "last_name", "email", mode="before")
    @classmethod
    def normalize_optional_field(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip() or None
        return value


class HuggingFaceTokenRequest(BaseModel):
    token: SecretStr = Field(min_length=1, max_length=4096)


class ConversationHistoryRequest(BaseModel):
    conversations: List[dict[str, Any]]


class ConversationModelRequest(BaseModel):
    model_id: str = Field(min_length=1, max_length=512)


class SystemPromptRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    content: str = Field(min_length=1, max_length=20000)


class SystemPromptAssignmentRequest(BaseModel):
    scope: Literal["model", "family"]
    target: str = Field(min_length=1, max_length=512)
    prompt_id: str = Field(min_length=1, max_length=128)


class DeleteSystemPromptAssignmentRequest(BaseModel):
    scope: Literal["model", "family"]
    target: str = Field(min_length=1, max_length=512)


class ManagedModelRequest(BaseModel):
    model_name: str = Field(
        min_length=3,
        max_length=256,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*)?$",
    )
    task: Literal["llm", "embedding", "reranker"]
    device: Literal["CPU", "GPU", "NPU"] = "CPU"
    precision: Literal["int4", "int8", "fp16", "fp32"] = "int8"
    is_ovms: bool = True

    @field_validator("model_name")
    @classmethod
    def validate_model_name(cls, value: str) -> str:
        if ".." in value:
            raise ValueError("Model name must not contain consecutive periods.")
        return value


class DefaultModelRequest(BaseModel):
    model_id: str = Field(min_length=1, max_length=768)


class DecisionModelRequest(BaseModel):
    model_id: str | None = Field(..., max_length=768)


class AccountRoleRequest(BaseModel):
    role: Literal["admin", "standard"]


class AccessRoleRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    permissions: list[str] = Field(max_length=len(PERMISSIONS))


class AccessRolePermissionsRequest(BaseModel):
    permissions: list[str] = Field(max_length=len(PERMISSIONS))


class UserAccessRolesRequest(BaseModel):
    role_ids: list[int] = Field(max_length=100)


class WebWriteRequest(BaseModel):
    acknowledged: StrictBool


class WebWriteDecision(BaseModel):
    decision: Literal["approved", "denied"]


class DeleteManagedModelRequest(BaseModel):
    model_id: str = Field(min_length=1, max_length=768)


class ModelLeaseRequest(BaseModel):
    model_name: str = Field(min_length=1, max_length=512)
    lease_id: str = Field(min_length=1, max_length=128)


class InstalledModel(BaseModel):
    model_name: str = Field(min_length=1, max_length=512)
    display_name: str = Field(min_length=1, max_length=512)
    task: Literal["llm", "embedding", "reranker"]
    device: str | None = None
    precision: str | None = None
    artifact_location: str = Field(min_length=1, max_length=2048)
    source: str = "ovms"
    status: Literal["ready"] = "ready"


class TimedStreamingResponse(StreamingResponse):
    def __init__(self, content, **kwargs):
        self.start_time = time.time()
        self.end_time = None
        super().__init__(content, **kwargs)


@app.get("/health")
async def health_check():
    """
    Health check endpoint to verify if the LLM and embedding model servers are ready to serve connections.

    Returns:
        The status of the LLM and embedding model servers.
    """
    endpoint_url = os.getenv("ENDPOINT_URL")
    embedding_endpoint = os.getenv("EMBEDDING_ENDPOINT_URL")

    if not endpoint_url or not embedding_endpoint:
        raise HTTPException(status_code=503, detail="ENDPOINT_URL or EMBEDDING_ENDPOINT_URL is not set")

    result = []
    model_host = endpoint_url.split("//")[-1].split("/")[0].lower()
    #health check LLM model server
    result.append(await check_server_health(model_host, "LLM model server"))

    embed_host = embedding_endpoint.split("//")[-1].split("/")[0].lower()
    #health check Embedding model server
    result.append(await check_server_health(embed_host, "Embedding model server"))    
    
    if any(status["status"] != "healthy" for status in result):
        raise HTTPException(status_code=503, detail=f"LLM/Embedding model server is not ready")

    return result

async def require_user(request: Request) -> dict[str, Any]:
    session_token = request.cookies.get(SESSION_COOKIE_NAME)
    if not session_token:
        raise HTTPException(status_code=401, detail="Authentication required")

    try:
        user = await get_session_user(session_token)
        if user:
            user["permissions"] = list(PERMISSIONS) if user.get("role") == "admin" else await get_permissions(user["id"])
    except SQLAlchemyError as e:
        logging.exception("Failed to validate account session")
        raise HTTPException(
            status_code=503, detail="Account storage is unavailable"
        ) from e
    if not user:
        raise HTTPException(status_code=401, detail="Session expired")
    return user


async def require_admin(user: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    return user


def _system_helper_config() -> tuple[str, str]:
    url = os.getenv("SYSTEM_MAINTENANCE_URL", "").rstrip("/")
    token = os.getenv("SYSTEM_MAINTENANCE_TOKEN", "")
    if not url or len(token) < 32:
        raise HTTPException(503, "System maintenance is not configured")
    return url, token


def _require_system_origin(request: Request) -> None:
    allowed = os.getenv("SYSTEM_ALLOWED_ORIGIN", "")
    if not allowed or request.headers.get("origin") != allowed:
        raise HTTPException(403, "Invalid maintenance request origin")


@app.get("/admin/system")
async def get_system_status(_admin: dict[str, Any] = Depends(require_admin)):
    url, token = _system_helper_config()
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=15) as client:
            response = await client.get(f"{url}/status", headers={"Authorization": f"Bearer {token}"})
            response.raise_for_status()
            status = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logging.exception("Could not retrieve system status")
        raise HTTPException(503, "System maintenance helper is unavailable") from exc
    postgres_url = os.getenv("SYSTEM_POSTGRES_UI_URL", "")
    parsed = urlsplit(postgres_url)
    if postgres_url and (parsed.scheme not in {"http", "https"} or not parsed.netloc):
        logging.error("Invalid SYSTEM_POSTGRES_UI_URL")
        raise HTTPException(503, "PostgreSQL UI URL is invalid")
    return {**status, "postgres_ui_url": postgres_url or None}


@app.post("/admin/system/{action}", status_code=202)
async def system_operation(
    action: Literal["restart", "shutdown"],
    request: Request,
    _admin: dict[str, Any] = Depends(require_admin),
):
    _require_system_origin(request)
    url, token = _system_helper_config()
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=15) as client:
            response = await client.post(
                f"{url}/operation/{action}", headers={"Authorization": f"Bearer {token}"}
            )
            if response.status_code == 409:
                raise HTTPException(409, "A maintenance operation is already in progress")
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logging.exception("Could not initiate system %s", action)
        raise HTTPException(503, "Could not initiate system maintenance") from exc


@app.post("/admin/system-backup")
async def system_backup(request: Request, _admin: dict[str, Any] = Depends(require_admin)):
    _require_system_origin(request)
    url, token = _system_helper_config()
    client = httpx.AsyncClient(trust_env=False, timeout=httpx.Timeout(30, read=None))
    try:
        upstream = await client.send(
            client.build_request("POST", f"{url}/backup", headers={"Authorization": f"Bearer {token}"}),
            stream=True,
        )
        upstream.raise_for_status()
    except httpx.HTTPError as exc:
        await client.aclose()
        logging.exception("Could not create database backup")
        raise HTTPException(503, "Could not create database backup") from exc

    async def stream_backup():
        try:
            async for chunk in upstream.aiter_bytes():
                yield chunk
        finally:
            await upstream.aclose()
            await client.aclose()

    return StreamingResponse(
        stream_backup(),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": 'attachment; filename="chatqna-postgres.dump"',
            "Cache-Control": "no-store",
        },
    )


def has_permission(user: dict[str, Any], permission: str) -> bool:
    return user.get("role") == "admin" or permission in user.get("permissions", [])


def require_permission(permission: str):
    async def dependency(user: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        if not has_permission(user, permission):
            raise HTTPException(status_code=403, detail=f"Permission required: {permission}")
        return user
    return dependency


@app.get("/model")
async def get_llm_model(_user: dict[str, Any] = Depends(require_permission("models.read"))):
    try:
        llm_model = await get_default_model_name()
    except SQLAlchemyError as error:
        logging.exception("Failed to load the default model")
        raise HTTPException(status_code=503, detail="Model catalog is unavailable") from error
    if not llm_model:
        llm_model = os.getenv("LLM_MODEL")
    if not llm_model:
        raise HTTPException(status_code=503, detail="No language model is available")
    return {"status": "success", "llm_model": llm_model}


def _model_download_api_config() -> tuple[str, str]:
    base_url = os.getenv("MODEL_DOWNLOAD_API_URL", "").rstrip("/")
    service_token = os.getenv("MODEL_DOWNLOAD_SERVICE_TOKEN", "")
    if not base_url:
        raise HTTPException(
            status_code=503, detail="Model download service URL is not configured"
        )
    if len(service_token) < 32 or not service_token.isascii():
        raise HTTPException(
            status_code=503, detail="Model download service authentication is not configured"
        )
    return base_url, service_token


async def _call_model_download(
    method: str,
    path: str,
    *,
    params: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    base_url, service_token = _model_download_api_config()
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(20.0), follow_redirects=False, trust_env=False
        ) as client:
            response = await client.request(
                method,
                f"{base_url}/{path.lstrip('/')}",
                params=params,
                json=payload,
                headers={"Authorization": f"Bearer {service_token}"},
            )
    except httpx.RequestError as error:
        logging.exception("Model download service request failed")
        raise HTTPException(
            status_code=503, detail="Model download service is unavailable"
        ) from error

    if response.status_code >= 400:
        try:
            detail = response.json().get("detail")
        except (ValueError, AttributeError):
            detail = None
        raise HTTPException(
            status_code=502,
            detail=detail if isinstance(detail, str) else "Model download request failed",
        )
    try:
        result = response.json()
    except ValueError as error:
        raise HTTPException(
            status_code=502, detail="Model download service returned an invalid response"
        ) from error
    if not isinstance(result, dict):
        raise HTTPException(
            status_code=502, detail="Model download service returned an invalid response"
        )
    return result


async def _refresh_managed_model_statuses(models: list[dict[str, Any]]) -> None:
    for model in models:
        if model.get("status") != "downloading":
            continue
        metadata = model.get("metadata")
        job_ids = metadata.get("job_ids") if isinstance(metadata, dict) else None
        if not isinstance(job_ids, list) or not job_ids:
            continue

        jobs: list[dict[str, Any]] = []
        for job_id in job_ids:
            if not isinstance(job_id, str):
                continue
            jobs.append(await _call_model_download("GET", f"/jobs/{job_id}"))

        statuses = [job.get("status") for job in jobs]
        if any(status in {"failed", "canceled"} for status in statuses):
            logs: list[str] = []
            for job_id, status in zip(job_ids, statuses):
                if status in {"failed", "canceled"}:
                    job_logs = await _call_model_download(
                        "GET", f"/jobs/{job_id}/logs"
                    )
                    logs.append(str(job_logs.get("logs", "")))
            await update_managed_model(
                model["id"], "failed", logs="\n\n".join(logs)
            )
        elif statuses and all(status == "completed" for status in statuses):
            await update_managed_model(model["id"], "ready")


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=os.getenv("AUTH_COOKIE_SECURE", "false").lower() == "true",
        samesite="lax",
        path="/v1/chatqna",
    )


@app.post("/auth/register")
async def register_account(payload: RegisterAccountRequest, response: Response):
    try:
        await ensure_service_setup()
        user = await create_account(
            payload.username, payload.password, role="standard"
        )
        token = await create_session(user["id"])
        set_session_cookie(response, token)
        user["permissions"] = await get_permissions(user["id"])
        return user
    except ServiceSetupIncomplete as e:
        logging.error(
            "Service setup is incomplete; configure CHATQNA_ADMIN_PASSWORD before "
            "enabling account registration."
        )
        raise HTTPException(
            status_code=503, detail="Service setup error."
        ) from e
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except SQLAlchemyError as e:
        logging.exception("Failed to register account")
        raise HTTPException(
            status_code=503, detail="Account storage is unavailable"
        ) from e


@app.post("/auth/login")
async def login_account(payload: LoginAccountRequest, response: Response):
    try:
        await ensure_service_setup()
        user = await authenticate_account(payload.username, payload.password)
        if not user:
            raise HTTPException(status_code=401, detail="Invalid username or password")
        token = await create_session(user["id"])
        set_session_cookie(response, token)
        user["permissions"] = list(PERMISSIONS) if user["role"] == "admin" else await get_permissions(user["id"])
        return user
    except ServiceSetupIncomplete as e:
        logging.error(
            "Service setup is incomplete; configure CHATQNA_ADMIN_PASSWORD before "
            "enabling account login."
        )
        raise HTTPException(
            status_code=503, detail="Service setup error."
        ) from e
    except SQLAlchemyError as e:
        logging.exception("Failed to log in")
        raise HTTPException(
            status_code=503, detail="Account storage is unavailable"
        ) from e


@app.get("/auth/me")
async def get_current_user(user: dict[str, Any] = Depends(require_user)):
    return user


@app.get("/auth/profile")
async def get_profile(user: dict[str, Any] = Depends(require_user)):
    try:
        profile = await get_account_profile(user["id"])
    except SQLAlchemyError as error:
        logging.exception("Failed to load account profile")
        raise HTTPException(
            status_code=503, detail="Account storage is unavailable"
        ) from error
    if profile is None:
        raise HTTPException(status_code=404, detail="Account not found")
    return profile


@app.put("/auth/profile")
async def put_profile(
    payload: AccountProfileRequest, user: dict[str, Any] = Depends(require_user)
):
    try:
        profile = await update_account_profile(
            user["id"], payload.first_name, payload.last_name, payload.email
        )
    except SQLAlchemyError as error:
        logging.exception("Failed to update account profile")
        raise HTTPException(
            status_code=503, detail="Account storage is unavailable"
        ) from error
    if profile is None:
        raise HTTPException(status_code=404, detail="Account not found")
    return profile


@app.get("/auth/preferences")
async def get_preferences(user: dict[str, Any] = Depends(require_user)):
    try:
        show_thinking = await get_thinking_preference(user["id"])
        return {"show_thinking_process": show_thinking}
    except SQLAlchemyError as error:
        logging.exception("Failed to load user preferences")
        raise HTTPException(
            status_code=503, detail="Account storage is unavailable"
        ) from error


class PreferencesRequest(BaseModel):
    show_thinking_process: bool


@app.put("/auth/preferences")
async def put_preferences(
    payload: PreferencesRequest, user: dict[str, Any] = Depends(require_user)
):
    try:
        await set_thinking_preference(user["id"], payload.show_thinking_process)
        return {"show_thinking_process": payload.show_thinking_process}
    except SQLAlchemyError as error:
        logging.exception("Failed to update user preferences")
        raise HTTPException(
            status_code=503, detail="Account storage is unavailable"
        ) from error


@app.get("/admin/users")
async def get_admin_users(_admin: dict[str, Any] = Depends(require_admin)):
    try:
        return {"users": await list_user_accounts()}
    except SQLAlchemyError as error:
        logging.exception("Failed to load user accounts")
        raise HTTPException(
            status_code=503, detail="Account storage is unavailable"
        ) from error


@app.get("/auth/web-write-request")
async def get_own_web_write_request(user: dict[str, Any] = Depends(require_user)):
    try:
        request = await get_web_write_request(user["id"])
        return {"request": request, "has_access": has_permission(user, "web_access.write")}
    except SQLAlchemyError as error:
        logging.exception("Failed to load Web Write request")
        raise HTTPException(status_code=503, detail="Account storage is unavailable") from error


@app.post("/auth/web-write-request", status_code=201)
async def request_web_write(
    payload: WebWriteRequest, user: dict[str, Any] = Depends(require_user)
):
    if not payload.acknowledged:
        raise HTTPException(status_code=422, detail="You must acknowledge the risks.")
    if has_permission(user, "web_access.write"):
        raise HTTPException(status_code=409, detail="Web Write access is already granted.")
    try:
        return await submit_web_write_request(user["id"])
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to submit Web Write request")
        raise HTTPException(status_code=503, detail="Account storage is unavailable") from error


@app.get("/admin/web-write-requests")
async def get_web_write_requests(_admin: dict[str, Any] = Depends(require_admin)):
    try:
        return {"requests": await list_web_write_requests()}
    except SQLAlchemyError as error:
        logging.exception("Failed to load Web Write requests")
        raise HTTPException(status_code=503, detail="Account storage is unavailable") from error


@app.put("/admin/web-write-requests/{request_id}")
async def review_web_write(
    request_id: int, payload: WebWriteDecision, admin: dict[str, Any] = Depends(require_admin)
):
    try:
        request = await review_web_write_request(request_id, admin["id"], payload.decision)
        if request is None:
            raise HTTPException(status_code=404, detail="Request not found.")
        return request
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to review Web Write request")
        raise HTTPException(status_code=503, detail="Account storage is unavailable") from error


@app.get("/admin/web-write-audit")
async def get_web_write_audit(_admin: dict[str, Any] = Depends(require_admin)):
    try:
        return {"entries": await list_web_write_audit()}
    except SQLAlchemyError as error:
        logging.exception("Failed to load Web Write audit log")
        raise HTTPException(status_code=503, detail="Account storage is unavailable") from error


@app.get("/admin/access-roles")
async def get_access_roles(_admin: dict[str, Any] = Depends(require_admin)):
    try:
        roles, memberships = await list_roles()
        return {"roles": roles, "memberships": memberships, "permissions": PERMISSIONS}
    except SQLAlchemyError as error:
        logging.exception("Failed to load access roles")
        raise HTTPException(status_code=503, detail="Role storage is unavailable") from error


@app.post("/admin/access-roles", status_code=201)
async def post_access_role(payload: AccessRoleRequest, _admin: dict[str, Any] = Depends(require_admin)):
    try:
        return await create_role(payload.name, payload.permissions)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to create access role")
        raise HTTPException(status_code=503, detail="Role storage is unavailable") from error


@app.put("/admin/access-roles/{role_id}")
async def put_access_role(role_id: int, payload: AccessRolePermissionsRequest, _admin: dict[str, Any] = Depends(require_admin)):
    try:
        role = await update_role(role_id, payload.permissions)
        if role is None:
            raise HTTPException(status_code=404, detail="Role not found.")
        return role
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to update access role")
        raise HTTPException(status_code=503, detail="Role storage is unavailable") from error


@app.put("/admin/users/{user_id}/access-roles")
async def put_user_access_roles(user_id: int, payload: UserAccessRolesRequest, _admin: dict[str, Any] = Depends(require_admin)):
    try:
        if not await set_user_roles(user_id, payload.role_ids):
            raise HTTPException(status_code=404, detail="User not found.")
        return {"status": "success"}
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to update user access roles")
        raise HTTPException(status_code=503, detail="Role storage is unavailable") from error


@app.post("/admin/users", status_code=201)
async def create_admin_account(
    payload: RegisterAccountRequest,
    _admin: dict[str, Any] = Depends(require_admin),
):
    try:
        return await create_account(payload.username, payload.password, role="admin")
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to create administrator account")
        raise HTTPException(
            status_code=503, detail="Account storage is unavailable"
        ) from error


@app.put("/admin/users/{user_id}/role")
async def update_account_role(
    user_id: int,
    payload: AccountRoleRequest,
    _admin: dict[str, Any] = Depends(require_admin),
):
    try:
        user = await set_account_role(user_id, payload.role, _admin["id"])
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to update account group")
        raise HTTPException(
            status_code=503, detail="Account storage is unavailable"
        ) from error
    if user is None:
        raise HTTPException(status_code=404, detail="Account not found")
    return user


@app.post("/auth/change-password")
async def change_password(
    payload: ChangePasswordRequest,
    user: dict[str, Any] = Depends(require_user),
):
    try:
        changed = await change_account_password(
            user["id"], payload.current_password, payload.new_password
        )
    except SQLAlchemyError as error:
        logging.exception("Failed to change account password")
        raise HTTPException(
            status_code=503, detail="Account storage is unavailable"
        ) from error
    if not changed:
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    return {"status": "success"}


@app.get("/auth/huggingface-token")
async def get_huggingface_token_status(
    user: dict[str, Any] = Depends(require_user),
):
    try:
        configured = await has_user_huggingface_token(user["id"])
    except SQLAlchemyError as error:
        logging.exception("Failed to load Hugging Face token status")
        raise HTTPException(
            status_code=503, detail="Account storage is unavailable"
        ) from error
    return {"configured": configured}


@app.put("/auth/huggingface-token")
async def put_huggingface_token(
    payload: HuggingFaceTokenRequest,
    user: dict[str, Any] = Depends(require_user),
):
    try:
        await save_user_huggingface_token(
            user["id"], payload.token.get_secret_value()
        )
    except HFTokenEncryptionUnavailable as error:
        logging.error("Hugging Face token encryption is not configured correctly")
        raise HTTPException(
            status_code=503,
            detail="Secure token storage is not configured. Contact the administrator.",
        ) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to save Hugging Face token")
        raise HTTPException(
            status_code=503, detail="Account storage is unavailable"
        ) from error
    return {"status": "success"}


@app.delete("/auth/huggingface-token")
async def remove_huggingface_token(
    user: dict[str, Any] = Depends(require_user),
):
    try:
        await delete_user_huggingface_token(user["id"])
    except SQLAlchemyError as error:
        logging.exception("Failed to delete Hugging Face token")
        raise HTTPException(
            status_code=503, detail="Account storage is unavailable"
        ) from error
    return {"status": "success"}


@app.get("/internal/model-download/users/{user_id}/huggingface-token")
async def exchange_huggingface_token(user_id: int, request: Request):
    service_token = os.getenv("MODEL_DOWNLOAD_SERVICE_TOKEN")
    authorization = request.headers.get("authorization", "")
    supplied_token = authorization.removeprefix("Bearer ").strip()
    if not service_token or len(service_token) < 32 or not service_token.isascii():
        raise HTTPException(
            status_code=503, detail="Service authentication is not configured"
        )
    if (
        not supplied_token
        or not supplied_token.isascii()
        or not hmac.compare_digest(supplied_token, service_token)
    ):
        raise HTTPException(status_code=401, detail="Service authentication required")

    try:
        token = await get_user_huggingface_token(user_id)
        if token is None:
            raise HTTPException(
                status_code=404, detail="No Hugging Face token is configured"
            )
        encrypted_token = encrypt_model_download_token(token)
    except HFTokenEncryptionUnavailable as error:
        logging.error("Hugging Face token exchange encryption is unavailable")
        raise HTTPException(
            status_code=503, detail="Secure token exchange is not configured"
        ) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to load Hugging Face token for model download")
        raise HTTPException(
            status_code=503, detail="Account storage is unavailable"
        ) from error
    return {"encrypted_token": encrypted_token}


def _require_model_lifecycle_service(request: Request) -> None:
    service_token = os.getenv("MODEL_DOWNLOAD_SERVICE_TOKEN", "")
    authorization = request.headers.get("authorization", "")
    supplied_token = authorization.removeprefix("Bearer ").strip()
    if not model_lifecycle.enabled:
        raise HTTPException(
            status_code=503, detail="OVMS model lifecycle is not enabled"
        )
    if len(service_token) < 32 or not service_token.isascii():
        raise HTTPException(
            status_code=503, detail="Service authentication is not configured"
        )
    if (
        not supplied_token
        or not supplied_token.isascii()
        or not hmac.compare_digest(supplied_token, service_token)
    ):
        raise HTTPException(status_code=401, detail="Service authentication required")


@app.post("/internal/model-runtime/leases", status_code=204)
async def acquire_model_runtime_lease(
    payload: ModelLeaseRequest, request: Request
):
    _require_model_lifecycle_service(request)
    try:
        await model_lifecycle.acquire(payload.model_name, payload.lease_id)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except ModelLifecycleError as error:
        logging.exception("Could not load OVMS model for runtime lease")
        raise HTTPException(status_code=503, detail=str(error)) from error


@app.delete("/internal/model-runtime/leases/{lease_id}", status_code=204)
async def release_model_runtime_lease(lease_id: str, request: Request):
    _require_model_lifecycle_service(request)
    try:
        await model_lifecycle.release(lease_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@app.post("/auth/logout")
async def logout_account(request: Request, response: Response):
    session_token = request.cookies.get(SESSION_COOKIE_NAME)
    if session_token:
        try:
            await delete_session(session_token)
        except SQLAlchemyError as e:
            logging.exception("Failed to end account session")
            raise HTTPException(
                status_code=503, detail="Account storage is unavailable"
            ) from e
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        httponly=True,
        secure=os.getenv("AUTH_COOKIE_SECURE", "false").lower() == "true",
        samesite="lax",
        path="/v1/chatqna",
    )
    return {"status": "success"}


@app.get("/conversations")
async def get_conversations(user: dict[str, Any] = Depends(require_user)):
    try:
        exists, conversations = await get_user_conversation_history(user["id"])
        return {"exists": exists, "conversations": conversations}
    except SQLAlchemyError as e:
        logging.exception("Failed to load conversation history")
        raise HTTPException(
            status_code=503, detail="Conversation history storage is unavailable"
        ) from e


@app.get("/models")
async def list_models(_user: dict[str, Any] = Depends(require_permission("models.read"))):
    try:
        return {"models": await get_available_models()}
    except SQLAlchemyError as error:
        logging.exception("Failed to load available models")
        raise HTTPException(status_code=503, detail="Model catalog is unavailable") from error


@app.get("/settings/models")
async def list_managed_models(_user: dict[str, Any] = Depends(require_permission("models.read"))):
    try:
        installed_response = await _call_model_download("GET", "/models/available")
        installed_models = installed_response.get("models")
        if not isinstance(installed_models, list):
            raise HTTPException(
                status_code=502,
                detail="Model download service returned an invalid model catalog",
            )
        validated_models = [
            InstalledModel.model_validate(item).model_dump()
            for item in installed_models
        ]
        await sync_installed_models(validated_models)
        models = await get_model_catalog()
        await _refresh_managed_model_statuses(models)
        return {"models": await get_model_catalog()}
    except HTTPException:
        raise
    except SQLAlchemyError as error:
        logging.exception("Failed to load managed models")
        raise HTTPException(
            status_code=503, detail="Model catalog is unavailable"
        ) from error
    except (ValueError, TypeError) as error:
        logging.exception("Model download service returned invalid catalog data")
        raise HTTPException(
            status_code=502, detail="Model download service returned invalid catalog data"
        ) from error


@app.get("/settings/web-access")
async def get_web_access_settings(user: dict[str, Any] = Depends(require_permission("web_access.read"))):
    try:
        return {"rules": await get_web_rules(user["id"])}
    except SQLAlchemyError as error:
        logging.exception("Failed to load web access rules")
        raise HTTPException(status_code=503, detail="Web settings storage is unavailable") from error


@app.put("/settings/web-access")
async def update_web_access_settings(
    payload: WebRulesRequest, user: dict[str, Any] = Depends(require_user)
):
    try:
        can_add = has_permission(user, "web_access.add")
        can_remove = has_permission(user, "web_access.remove")
        if not can_add and not can_remove:
            raise HTTPException(status_code=403, detail="Permission required to change web access rules")
        return {"rules": await save_web_rules(
            user["id"], [rule.model_dump() for rule in payload.rules],
            can_add=can_add, can_remove=can_remove,
        )}
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to save web access rules")
        raise HTTPException(status_code=503, detail="Web settings storage is unavailable") from error


@app.get("/settings/system-prompts")
async def get_system_prompt_settings(_admin: dict[str, Any] = Depends(require_permission("system_prompt.read"))):
    try:
        prompts, assignments = await list_system_prompts()
        return {"prompts": prompts, "assignments": assignments}
    except SQLAlchemyError as error:
        logging.exception("Failed to load system prompts")
        raise HTTPException(status_code=503, detail="System prompt storage is unavailable") from error


@app.post("/settings/system-prompts", status_code=201)
async def create_system_prompt(
    payload: SystemPromptRequest, _admin: dict[str, Any] = Depends(require_permission("system_prompt.add"))
):
    try:
        return {"id": await save_system_prompt(payload.name, payload.content)}
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to create system prompt")
        raise HTTPException(status_code=503, detail="System prompt storage is unavailable") from error


@app.put("/settings/system-prompts/assignments")
async def put_system_prompt_assignment(
    payload: SystemPromptAssignmentRequest, _admin: dict[str, Any] = Depends(require_permission("system_prompt.write"))
):
    try:
        await set_prompt_assignment(payload.scope, payload.target, payload.prompt_id)
        return {"status": "success"}
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to save system prompt assignment")
        raise HTTPException(status_code=503, detail="System prompt storage is unavailable") from error


@app.delete("/settings/system-prompts/assignments")
async def remove_system_prompt_assignment(
    payload: DeleteSystemPromptAssignmentRequest, _admin: dict[str, Any] = Depends(require_permission("system_prompt.remove"))
):
    try:
        await delete_prompt_assignment(payload.scope, payload.target)
        return {"status": "success"}
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to delete system prompt assignment")
        raise HTTPException(status_code=503, detail="System prompt storage is unavailable") from error


@app.put("/settings/system-prompts/{prompt_id}")
async def update_system_prompt(
    prompt_id: str, payload: SystemPromptRequest, _admin: dict[str, Any] = Depends(require_permission("system_prompt.write"))
):
    try:
        await save_system_prompt(payload.name, payload.content, prompt_id)
        return {"status": "success"}
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to update system prompt")
        raise HTTPException(status_code=503, detail="System prompt storage is unavailable") from error


@app.put("/settings/system-prompts/{prompt_id}/default")
async def make_system_prompt_default(
    prompt_id: str, _admin: dict[str, Any] = Depends(require_permission("system_prompt.write"))
):
    try:
        await set_default_system_prompt(prompt_id)
        return {"status": "success"}
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to update default system prompt")
        raise HTTPException(status_code=503, detail="System prompt storage is unavailable") from error


@app.delete("/settings/system-prompts/{prompt_id}")
async def remove_system_prompt(
    prompt_id: str, _admin: dict[str, Any] = Depends(require_permission("system_prompt.remove"))
):
    try:
        await delete_system_prompt(prompt_id)
        return {"status": "success"}
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to delete system prompt")
        raise HTTPException(status_code=503, detail="System prompt storage is unavailable") from error


@app.post("/settings/models", status_code=202)
async def request_managed_model(
    payload: ManagedModelRequest,
    user: dict[str, Any] = Depends(require_permission("models.add")),
):
    task_to_model_type = {
        "llm": "llm",
        "embedding": "embeddings",
        "reranker": "rerank",
    }
    try:
        has_huggingface_token = await has_user_huggingface_token(user["id"])
    except SQLAlchemyError as error:
        logging.exception("Failed to load Hugging Face token status for model request")
        raise HTTPException(
            status_code=503, detail="Account storage is unavailable"
        ) from error

    try:
        model_id = await register_managed_model(
            payload.model_name,
            payload.task,
            payload.device,
            payload.precision,
            payload.is_ovms,
            user["id"],
        )
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to register requested model")
        raise HTTPException(
            status_code=503, detail="Model catalog is unavailable"
        ) from error

    try:
        response = await _call_model_download(
            "POST",
            "/models/download",
            params={"download_path": "settings-managed"},
            payload={
                "models": [
                    {
                        "name": payload.model_name,
                        "hub": "huggingface",
                        "type": task_to_model_type[payload.task],
                        "is_ovms": payload.is_ovms,
                        "config": {
                            "device": payload.device,
                            "precision": payload.precision,
                        },
                    }
                ],
                "credential_user_id": user["id"] if has_huggingface_token else None,
            },
        )
        job_ids = response.get("job_ids")
        if (
            not isinstance(job_ids, list)
            or not job_ids
            or not all(isinstance(job_id, str) for job_id in job_ids)
        ):
            raise HTTPException(
                status_code=502,
                detail="Model download service did not return valid job IDs",
            )
        await update_managed_model(model_id, "downloading", job_ids=job_ids)
    except HTTPException as error:
        try:
            await update_managed_model(
                model_id, "failed", logs=str(error.detail)
            )
        except SQLAlchemyError:
            logging.exception("Failed to persist model download failure")
        raise
    except SQLAlchemyError as error:
        logging.exception("Failed to save model download job")
        raise HTTPException(
            status_code=503, detail="Model download request could not be saved"
        ) from error
    return {"model_id": model_id, "job_ids": job_ids, "status": "downloading"}


@app.put("/settings/models/default")
async def update_default_model(
    payload: DefaultModelRequest,
    _user: dict[str, Any] = Depends(require_permission("models.write")),
):
    try:
        await set_default_model(payload.model_id)
        return {"status": "success"}
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to update default model")
        raise HTTPException(
            status_code=503, detail="Model catalog is unavailable"
        ) from error


@app.put("/settings/models/decision")
async def update_decision_model(
    payload: DecisionModelRequest,
    _user: dict[str, Any] = Depends(require_permission("models.write")),
):
    try:
        await set_decision_model(payload.model_id)
        settings = await get_decision_model_settings()
        return {"status": "success", "decision_model": settings}
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to update decision model")
        raise HTTPException(
            status_code=503, detail="Model catalog is unavailable"
        ) from error


@app.delete("/settings/models")
async def delete_managed_model(
    payload: DeleteManagedModelRequest,
    _admin: dict[str, Any] = Depends(require_admin),
):
    try:
        model = await get_managed_model_for_removal(payload.model_id)
        if model is None:
            raise HTTPException(status_code=404, detail="Model not found")
        if model["is_default"]:
            raise HTTPException(
                status_code=409,
                detail="Change the default model before removing it.",
            )
        if model.get("is_decision_model", False):
            raise HTTPException(
                status_code=409,
                detail="Clear the decision model before removing it.",
            )
        if (
            model["status"] != "ready"
            or model["backend"] != "ovms"
            or not model["artifact_location"]
        ):
            raise HTTPException(
                status_code=409,
                detail="Only ready, installed OVMS models can be removed.",
            )

        if not await begin_managed_model_removal(payload.model_id):
            raise HTTPException(
                status_code=409,
                detail="The model changed while it was being removed. Refresh and retry.",
            )
        if model_lifecycle.enabled:
            try:
                deactivated = await model_lifecycle.deactivate_model(
                    model["model_name"]
                )
            except ModelLifecycleError as error:
                await cancel_managed_model_removal(payload.model_id)
                logging.exception("Could not unload OVMS model before removal")
                raise HTTPException(
                    status_code=503, detail="Model server could not unload the model"
                ) from error
            if not deactivated:
                await cancel_managed_model_removal(payload.model_id)
                raise HTTPException(
                    status_code=409,
                    detail="The model is in use and cannot be removed right now.",
                )
        try:
            await _call_model_download(
                "DELETE",
                "/models/available",
                payload={
                    "model_name": model["model_name"],
                    "artifact_location": model["artifact_location"],
                },
            )
        except HTTPException:
            try:
                await cancel_managed_model_removal(payload.model_id)
            except SQLAlchemyError:
                logging.exception("Failed to restore model status after removal failed")
            raise
        if not await delete_managed_model_record(payload.model_id):
            raise HTTPException(
                status_code=409,
                detail="The model changed while it was being removed. Refresh and retry.",
            )
        return {"status": "success"}
    except HTTPException:
        raise
    except SQLAlchemyError as error:
        logging.exception("Failed to remove managed model")
        raise HTTPException(
            status_code=503, detail="Model catalog is unavailable"
        ) from error


@app.put("/conversations/{conversation_id}/model")
async def put_conversation_model(
    conversation_id: str,
    payload: ConversationModelRequest,
    user: dict[str, Any] = Depends(require_permission("models.read")),
):
    try:
        await set_user_conversation_model(
            user["id"], conversation_id, payload.model_id
        )
        return {"status": "success"}
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to save conversation model selection")
        raise HTTPException(
            status_code=503, detail="Conversation settings storage is unavailable"
        ) from error


@app.put("/conversations")
async def put_conversations(
    payload: ConversationHistoryRequest,
    user: dict[str, Any] = Depends(require_user),
):
    try:
        await save_user_conversation_history(user["id"], payload.conversations)
        return {"status": "success"}
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as e:
        logging.exception("Failed to save conversation history")
        raise HTTPException(
            status_code=503, detail="Conversation history storage is unavailable"
        ) from e



async def add_timing_to_generator(generator_func, *args, **kwargs):
    """Add timing to a generator function"""
    start_time = time.time()
    
    async def timed_generator():
        last_chunk_time = start_time
        
        try:
            async for chunk in generator_func(*args, **kwargs):
                last_chunk_time = time.time()
                yield chunk
            
            # Add timing info
            total_time = round((last_chunk_time - start_time) * 1000, 2)
            timing_data = f"data: {json.dumps({'response_time_ms': total_time, 'finished': True})}\n\n"
            yield timing_data
            
        except Exception as e:
            error_time = time.time()
            error_response_time = round((error_time - start_time) * 1000, 2)
            error_data = f"data: {json.dumps({'error': str(e), 'response_time_ms': error_response_time})}\n\n"
            yield error_data
    
    return timed_generator()

@app.post("/chat", response_class=StreamingResponse)
async def query_chain(
    payload: QuestionRequest,
    _user: dict[str, Any] = Depends(require_permission("models.execute")),
):
    try:
        conversation_messages = payload.conversation_messages
        logging.info(conversation_messages)
        question_text = conversation_messages[-1].content

        max_tokens = payload.max_tokens if payload.max_tokens else 32768
        if max_tokens > 131073:
            raise HTTPException(status_code=422, detail="max tokens cannot be greater than 131073")
        if not question_text or question_text == "":
            raise HTTPException(status_code=422, detail="Question is required")
        
        if len(question_text.strip()) == 0:
            raise HTTPException(status_code=422, detail="Question cannot be empty or whitespace only")

        model_name = None
        if payload.conversation_id:
            model_name = await get_user_conversation_model(
                _user["id"], payload.conversation_id
            )

        if payload.allow_web and not has_permission(_user, "web_access.read"):
            raise HTTPException(status_code=403, detail="Permission required: web_access.read")
        web_rules = await get_web_rules(_user["id"]) if payload.allow_web else []
        web_search = select_web_query(question_text, web_rules) if payload.allow_web else None

        # Add timing to the generator
        timed_generator = await add_timing_to_generator(
            process_chunks, 
            conversation_messages, 
            max_tokens,
            [attachment.model_dump() for attachment in payload.attachments],
            model_name,
            web_search,
            web_rules,
        )
        
        return StreamingResponse(timed_generator, media_type="text/event-stream")
        
    except HTTPException:
        raise
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        logging.exception("Failed to load the conversation model selection")
        raise HTTPException(
            status_code=503, detail="Conversation settings storage is unavailable"
        ) from error
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")

  
    
@app.get("/metrics", tags=["metrics"], summary="Get system metrics")
async def get_system_metrics(ram_type: str):

    try:
        monitor = SystemMonitor()
        return StreamingResponse(monitor.return_all(), media_type="text/event-stream")
        
    
    except Exception as e:
        logging.error(f"Error getting system metrics. {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Error getting system metrics: {str(e)}",
        )
    

FastAPIInstrumentor.instrument_app(app)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8080, reload=True)
