# Copyright (C) 2025 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

import os
import sys
import types
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

chain = types.ModuleType("app.chain")
chain.process_chunks = lambda *_args, **_kwargs: iter([])
sys.modules["app.chain"] = chain

from app import server


class SystemApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(server.app)
        self.env = patch.dict(os.environ, {
            "SYSTEM_MAINTENANCE_URL": "http://system-maintenance:8090",
            "SYSTEM_MAINTENANCE_TOKEN": "test-token-" + "x" * 40,
            "SYSTEM_ALLOWED_ORIGIN": "http://localhost:8101",
        })
        self.env.start()

    def tearDown(self):
        server.app.dependency_overrides.clear()
        self.env.stop()

    def test_non_admin_cannot_use_system_api(self):
        server.app.dependency_overrides[server.require_user] = lambda: {"id": 2, "role": "standard"}
        self.assertEqual(self.client.get("/admin/system").status_code, 403)
        self.assertEqual(
            self.client.post("/admin/system/restart", headers={"Origin": "http://localhost:8101"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post("/admin/system-backup", headers={"Origin": "http://localhost:8101"}).status_code,
            403,
        )

    def test_admin_cannot_send_cross_origin_maintenance_requests(self):
        server.app.dependency_overrides[server.require_admin] = lambda: {"id": 1, "role": "admin"}
        self.assertEqual(
            self.client.post("/admin/system/restart", headers={"Origin": "http://evil.example"}).status_code,
            403,
        )
        self.assertEqual(self.client.post("/admin/system-backup").status_code, 403)

    def test_admin_can_request_restart_with_exact_origin(self):
        server.app.dependency_overrides[server.require_admin] = lambda: {"id": 1, "role": "admin"}
        original_client = httpx.AsyncClient

        def handle(request):
            self.assertEqual(request.url.path, "/operation/restart")
            self.assertEqual(request.headers["Authorization"], "Bearer test-token-" + "x" * 40)
            return httpx.Response(202, json={"action": "restart", "status": "accepted"})

        with patch.object(server.httpx, "AsyncClient", side_effect=lambda **_: original_client(transport=httpx.MockTransport(handle))):
            response = self.client.post("/admin/system/restart", headers={"Origin": "http://localhost:8101"})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["status"], "accepted")

    def test_admin_backup_stream_preserves_bytes(self):
        server.app.dependency_overrides[server.require_admin] = lambda: {"id": 1, "role": "admin"}
        original_client = httpx.AsyncClient
        archive = b"PGDMP\x00test"

        def handle(request):
            self.assertEqual(request.url.path, "/backup")
            return httpx.Response(200, content=archive)

        with patch.object(server.httpx, "AsyncClient", side_effect=lambda **_: original_client(transport=httpx.MockTransport(handle))):
            response = self.client.post("/admin/system-backup", headers={"Origin": "http://localhost:8101"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, archive)
        self.assertEqual(response.headers["cache-control"], "no-store")


if __name__ == "__main__":
    unittest.main()
