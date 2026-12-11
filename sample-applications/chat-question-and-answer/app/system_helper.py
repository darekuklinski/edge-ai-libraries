# Copyright (C) 2025 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

"""Restricted Podman control service for the optional maintenance deployment."""

import asyncio
import hmac
import json
import logging
import os
import re
import struct
import tempfile
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse

logger = logging.getLogger(__name__)
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
SOCKET = "/run/podman/podman.sock"
API = "http://podman/v4.0.0/libpod"
COMPAT_API = "http://podman/v1.41"
_operation_lock = asyncio.Lock()
_last_operation: dict[str, str] | None = None


def authorize(authorization: str = Header(default="")) -> None:
    token = os.environ.get("SYSTEM_MAINTENANCE_TOKEN", "")
    if len(token) < 32:
        raise HTTPException(503, "Maintenance helper is not configured")
    if not hmac.compare_digest(authorization, f"Bearer {token}"):
        raise HTTPException(401, "Maintenance authentication required")


def project_name() -> str:
    name = os.environ.get("SYSTEM_PROJECT_NAME", "")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", name):
        raise HTTPException(503, "Maintenance project name is not configured")
    return name


def podman_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.AsyncHTTPTransport(uds=SOCKET),
        timeout=httpx.Timeout(30, read=120),
        trust_env=False,
    )


async def project_containers(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    project = project_name()
    filters = json.dumps({"label": [f"io.podman.compose.project={project}"]})
    response = await client.get(f"{API}/containers/json", params={"all": "true", "filters": filters})
    response.raise_for_status()
    containers = response.json()
    if not isinstance(containers, list):
        raise ValueError("Invalid Podman container list")
    for container in containers:
        labels = container.get("Labels") or {}
        if labels.get("io.podman.compose.project") != project:
            raise ValueError("Podman returned a container outside the configured project")
    return containers


def service_name(container: dict[str, Any]) -> str:
    return container.get("Labels", {}).get("io.podman.compose.service", "unknown")


def container_status(container: dict[str, Any]) -> str:
    state = container.get("State", "")
    health = str(container.get("Status", "")).lower()
    if state == "restarting":
        return "restarting"
    if state != "running":
        return "stopped"
    if "unhealthy" in health:
        return "unhealthy"
    if "starting" in health:
        return "starting"
    if "healthy" in health:
        return "healthy"
    return "running"


@app.get("/status", dependencies=[Depends(authorize)])
async def status() -> dict[str, Any]:
    try:
        async with podman_client() as client:
            containers = await project_containers(client)
    except (httpx.HTTPError, ValueError, OSError) as exc:
        logger.exception("Could not inspect the Podman project")
        raise HTTPException(503, "Could not inspect the Podman project") from exc
    visible_containers = [
        container for container in containers
        if not (
            service_name(container) == "ovms-config-init"
            and container.get("State") == "exited"
            and container.get("ExitCode") == 0
        )
    ]
    return {
        "components": sorted(
            ({"name": service_name(c), "status": container_status(c)} for c in visible_containers),
            key=lambda c: c["name"],
        ),
        "operation": _last_operation,
    }


async def change_container(client: httpx.AsyncClient, container_id: str, action: str) -> None:
    response = await client.post(f"{API}/containers/{container_id}/{action}")
    if response.status_code == 304:
        return
    response.raise_for_status()


async def perform_operation(action: Literal["restart", "shutdown"], containers: list[dict[str, Any]]) -> None:
    global _last_operation
    try:
        # Allow the accepted response to reach the browser before stopping its gateway.
        await asyncio.sleep(2)
        helper = next(c for c in containers if service_name(c) == "system-maintenance")
        running = [
            c for c in containers
            if c["Id"] != helper["Id"] and c.get("State") in {"running", "restarting"}
        ]
        priority = {"nginx": 0, "chatqna": 1, "dataprep_pgvector": 2, "pgvector": 100}
        running.sort(key=lambda c: priority.get(service_name(c), 10))
        stopped: list[dict[str, Any]] = []
        failures: list[str] = []
        async with podman_client() as client:
            for container in running:
                try:
                    await change_container(client, container["Id"], "stop")
                    stopped.append(container)
                except (httpx.HTTPError, OSError):
                    logger.exception("Could not stop %s", service_name(container))
                    failures.append(f"stop {service_name(container)}")
            if action == "shutdown":
                if failures:
                    _last_operation = {"action": action, "status": "failed: " + ", ".join(failures)}
                    return
                _last_operation = {"action": action, "status": "stopping helper"}
                await change_container(client, helper["Id"], "stop")
                return
            for container in reversed(stopped):
                try:
                    await change_container(client, container["Id"], "start")
                    if service_name(container) == "pgvector":
                        for _ in range(60):
                            current = await project_containers(client)
                            database = next((c for c in current if c["Id"] == container["Id"]), None)
                            if database and container_status(database) == "healthy":
                                break
                            await asyncio.sleep(1)
                        else:
                            raise RuntimeError("PostgreSQL did not become healthy after restart")
                except (httpx.HTTPError, OSError, RuntimeError, ValueError):
                    logger.exception("Could not start %s", service_name(container))
                    failures.append(f"start {service_name(container)}")
        _last_operation = {
            "action": action,
            "status": "failed: " + ", ".join(failures) if failures else "completed",
        }
    except Exception:
        logger.exception("System %s failed", action)
        _last_operation = {"action": action, "status": "failed; inspect maintenance helper logs"}
    finally:
        _operation_lock.release()


@app.post("/operation/{action}", status_code=202, dependencies=[Depends(authorize)])
async def operation(action: Literal["restart", "shutdown"], background: BackgroundTasks) -> dict[str, str]:
    global _last_operation
    if _operation_lock.locked():
        raise HTTPException(409, "A maintenance operation is already in progress")
    await _operation_lock.acquire()
    try:
        async with podman_client() as client:
            containers = await project_containers(client)
        helpers = [c for c in containers if service_name(c) == "system-maintenance" and c.get("State") == "running"]
        if len(helpers) != 1:
            raise ValueError("Expected exactly one running maintenance helper in the project")
    except (httpx.HTTPError, ValueError, OSError) as exc:
        _operation_lock.release()
        logger.exception("Could not prepare maintenance operation")
        raise HTTPException(503, "Could not prepare maintenance operation") from exc
    except BaseException:
        _operation_lock.release()
        raise
    _last_operation = {"action": action, "status": "accepted"}
    background.add_task(perform_operation, action, containers)
    return _last_operation


async def dump_database(path: Path) -> None:
    async with podman_client() as client:
        containers = await project_containers(client)
        databases = [c for c in containers if service_name(c) == "pgvector" and c.get("State") == "running"]
        if len(databases) != 1:
            raise RuntimeError("Expected exactly one running pgvector container")
        response = await client.post(
            f"{COMPAT_API}/containers/{databases[0]['Id']}/exec",
            json={
                "AttachStdout": True,
                "AttachStderr": True,
                "Tty": False,
                "Cmd": ["sh", "-c", 'exec pg_dump --format=custom --username="$POSTGRES_USER" --dbname="$POSTGRES_DB"'],
            },
        )
        response.raise_for_status()
        exec_id = response.json()["Id"]
        stderr = bytearray()
        async with client.stream(
            "POST", f"{COMPAT_API}/exec/{exec_id}/start", json={"Detach": False, "Tty": False},
            timeout=httpx.Timeout(30, read=None),
        ) as stream:
            stream.raise_for_status()
            buffer = bytearray()
            with path.open("wb") as output:
                async for chunk in stream.aiter_bytes():
                    buffer.extend(chunk)
                    while len(buffer) >= 8:
                        length = struct.unpack(">I", buffer[4:8])[0]
                        if length > 16 * 1024 * 1024:
                            raise ValueError("Invalid Podman exec frame")
                        if len(buffer) < 8 + length:
                            break
                        stream_id = buffer[0]
                        payload = buffer[8:8 + length]
                        if stream_id == 1:
                            output.write(payload)
                        elif stream_id == 2:
                            stderr.extend(payload[: max(0, 4096 - len(stderr))])
                        else:
                            raise ValueError("Invalid Podman exec stream")
                        del buffer[:8 + length]
                if buffer:
                    raise ValueError("Truncated Podman exec stream")
        result = await client.get(f"{COMPAT_API}/exec/{exec_id}/json")
        result.raise_for_status()
        if result.json().get("ExitCode") != 0:
            logger.error("pg_dump failed: %s", stderr.decode(errors="replace"))
            raise RuntimeError("Database backup failed")
        with path.open("rb") as output:
            if output.read(5) != b"PGDMP":
                raise ValueError("Database backup is not a PostgreSQL custom archive")


@app.post("/backup", dependencies=[Depends(authorize)])
async def backup() -> FileResponse:
    fd, filename = tempfile.mkstemp(prefix="chatqna-backup-", suffix=".dump")
    os.close(fd)
    path = Path(filename)
    try:
        await dump_database(path)
    except asyncio.CancelledError:
        path.unlink(missing_ok=True)
        raise
    except (httpx.HTTPError, OSError, RuntimeError, ValueError, KeyError) as exc:
        path.unlink(missing_ok=True)
        logger.exception("Could not create database backup")
        raise HTTPException(503, "Could not create database backup") from exc
    from starlette.background import BackgroundTask
    return FileResponse(
        path, media_type="application/octet-stream", filename="chatqna-postgres.dump",
        headers={"Cache-Control": "no-store"}, background=BackgroundTask(path.unlink, missing_ok=True),
    )
