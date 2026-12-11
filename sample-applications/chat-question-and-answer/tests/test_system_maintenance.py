# Copyright (C) 2025 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

import asyncio
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import BackgroundTasks, HTTPException
from fastapi.testclient import TestClient

from app import system_helper as helper


TOKEN = "test-token-" + "x" * 40


def container(name, state="running", health=""):
    return {
        "Id": name,
        "State": state,
        "Status": health,
        "Labels": {
            "io.podman.compose.project": "test-project",
            "io.podman.compose.service": name,
        },
    }


class HelperTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "SYSTEM_MAINTENANCE_TOKEN": TOKEN,
            "SYSTEM_PROJECT_NAME": "test-project",
        })
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def client_for(self, handler):
        return httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async def test_project_filter_and_cross_project_rejection(self):
        foreign = container("other")
        foreign["Labels"]["io.podman.compose.project"] = "other-project"

        def handle(request):
            self.assertIn("test-project", request.url.params["filters"])
            return httpx.Response(200, json=[foreign])

        async with self.client_for(handle) as client:
            with self.assertRaisesRegex(ValueError, "outside"):
                await helper.project_containers(client)

    async def test_invalid_project_does_not_leave_operation_locked(self):
        with patch.dict(os.environ, {"SYSTEM_PROJECT_NAME": ""}), \
             patch.object(helper, "podman_client", side_effect=lambda: self.client_for(lambda _: httpx.Response(200))):
            with self.assertRaises(HTTPException):
                await helper.operation("restart", BackgroundTasks())
        self.assertFalse(helper._operation_lock.locked())

    async def test_starting_an_already_running_container_is_successful(self):
        async with self.client_for(lambda _: httpx.Response(304)) as client:
            await helper.change_container(client, "already-running", "start")

    async def test_status_hides_successful_initializer_but_shows_failed_one(self):
        completed = container("ovms-config-init", state="exited")
        completed["ExitCode"] = 0
        failed = container("failed-init", state="exited")
        failed["ExitCode"] = 1
        containers = [completed, failed]
        client = self.client_for(lambda _: httpx.Response(200))
        with patch.object(helper, "podman_client", return_value=client), \
             patch.object(helper, "project_containers", new_callable=AsyncMock, return_value=containers):
            result = await helper.status()

        statuses = {item["name"]: item["status"] for item in result["components"]}
        self.assertNotIn("ovms-config-init", statuses)
        self.assertEqual(statuses["failed-init"], "stopped")

    async def test_backup_demultiplexes_and_verifies_archive(self):
        archive = b"PGDMP\x00test"
        def frame(stream, payload):
            return bytes([stream, 0, 0, 0]) + struct.pack(">I", len(payload)) + payload

        class FragmentedStream(httpx.AsyncByteStream):
            async def __aiter__(self):
                data = frame(1, archive) + frame(2, b"notice")
                for byte in data:
                    yield bytes([byte])

        def handle(request):
            if request.url.path.endswith("/containers/json"):
                return httpx.Response(200, json=[container("pgvector")])
            if request.url.path.endswith("/containers/pgvector/exec"):
                return httpx.Response(201, json={"Id": "exec1"})
            if request.url.path.endswith("/exec/exec1/start"):
                return httpx.Response(200, stream=FragmentedStream())
            if request.url.path.endswith("/exec/exec1/json"):
                return httpx.Response(200, json={"ExitCode": 0})
            raise AssertionError(request.url.path)

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "backup.dump"
            with patch.object(helper, "podman_client", side_effect=lambda: self.client_for(handle)):
                await helper.dump_database(path)
            self.assertEqual(path.read_bytes(), archive)

    async def test_failed_dump_is_not_treated_as_backup(self):
        def handle(request):
            if request.url.path.endswith("/containers/json"):
                return httpx.Response(200, json=[container("pgvector")])
            if request.url.path.endswith("/containers/pgvector/exec"):
                return httpx.Response(201, json={"Id": "exec1"})
            if request.url.path.endswith("/exec/exec1/start"):
                return httpx.Response(200, content=b"")
            return httpx.Response(200, json={"ExitCode": 1})

        with tempfile.TemporaryDirectory() as directory:
            with patch.object(helper, "podman_client", side_effect=lambda: self.client_for(handle)):
                with self.assertRaisesRegex(RuntimeError, "backup failed"):
                    await helper.dump_database(Path(directory) / "backup.dump")

    async def test_restart_starts_stopped_components_after_one_stop_fails(self):
        containers = [container("system-maintenance"), container("nginx"), container("chatqna")]
        calls = []

        async def change(_client, container_id, action):
            calls.append((container_id, action))
            if container_id == "nginx" and action == "stop":
                raise httpx.ConnectError("unavailable")

        await helper._operation_lock.acquire()
        with patch.object(helper, "podman_client", side_effect=lambda: self.client_for(lambda _: httpx.Response(200))), \
             patch.object(helper, "change_container", side_effect=change), \
             patch.object(helper.asyncio, "sleep", new_callable=AsyncMock):
            await helper.perform_operation("restart", containers)
        self.assertIn(("chatqna", "start"), calls)
        self.assertIn("failed", helper._last_operation["status"])
        self.assertFalse(helper._operation_lock.locked())


class HelperAuthorizationTests(unittest.TestCase):
    def test_authentication_fails_closed(self):
        with patch.dict(os.environ, {"SYSTEM_MAINTENANCE_TOKEN": TOKEN}):
            client = TestClient(helper.app)
            self.assertEqual(client.get("/status").status_code, 401)
            self.assertEqual(client.get("/status", headers={"Authorization": "Bearer wrong"}).status_code, 401)

    def test_status_distinguishes_unchecked_from_healthy(self):
        self.assertEqual(helper.container_status(container("app")), "running")
        self.assertEqual(helper.container_status(container("db", health="unhealthy")), "unhealthy")
        self.assertEqual(helper.container_status(container("db", health="healthy")), "healthy")
        self.assertEqual(helper.container_status(container("app", state="restarting")), "restarting")
        self.assertEqual(helper.container_status(container("app", state="exited")), "stopped")


if __name__ == "__main__":
    unittest.main()
