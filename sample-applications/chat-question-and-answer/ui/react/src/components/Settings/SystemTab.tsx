// Copyright (C) 2025 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

import { useCallback, useEffect, useState } from "react";
import { Alert, Badge, Button, Group, Modal, Stack, Table, Text } from "@mantine/core";
import client from "../../utils/client";
import { SYSTEM_ADMIN_URL } from "../../config";

type ComponentStatus = {
  name: string;
  status: "healthy" | "unhealthy" | "stopped" | "restarting" | "starting" | "running";
};

type SystemStatus = {
  components: ComponentStatus[];
  operation: { action: string; status: string } | null;
  postgres_ui_url: string | null;
};

export function SystemTab() {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [action, setAction] = useState<"restart" | "shutdown" | null>(null);
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const response = await client.get<SystemStatus>(SYSTEM_ADMIN_URL);
      setStatus(response.data);
      setError("");
    } catch {
      setStatus(null);
      setError("System status is unavailable. Check the maintenance helper configuration.");
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), 10000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  const runOperation = async () => {
    if (!action) return;
    setBusy(true);
    setError("");
    try {
      await client.post(`${SYSTEM_ADMIN_URL}/${action}`);
      setMessage(action === "shutdown"
        ? "Shutdown requested. The stack must be started externally."
        : "Restart requested. The application will temporarily disconnect.");
      setAction(null);
    } catch {
      setError(`Could not request ${action}. Check the maintenance helper.`);
    } finally {
      setBusy(false);
    }
  };

  const downloadBackup = async () => {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const response = await client.post<Blob>(`${SYSTEM_ADMIN_URL}-backup`, null, { responseType: "blob" });
      const url = URL.createObjectURL(response.data);
      const link = document.createElement("a");
      link.href = url;
      link.download = "chatqna-postgres.dump";
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setMessage("Database backup downloaded.");
    } catch {
      setError("Could not create the database backup.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Stack gap="md">
      {error && <Alert color="red">{error}</Alert>}
      {message && <Alert color="blue">{message}</Alert>}
      <Group>
        <Button variant="light" onClick={() => void refresh()}>Refresh status</Button>
        <Button variant="light" onClick={() => void downloadBackup()} disabled={busy || !status}>Download database backup</Button>
        <Button color="orange" onClick={() => setAction("restart")} disabled={busy || !status}>Restart stack</Button>
        <Button color="red" onClick={() => setAction("shutdown")} disabled={busy || !status}>Shut down stack</Button>
        {status?.postgres_ui_url && <Button component="a" href={status.postgres_ui_url} target="_blank" rel="noopener noreferrer" variant="light">Open PostgreSQL UI</Button>}
      </Group>
      <Text size="sm" c="dimmed">Shutdown stops the application and must be reversed from the host. A restart temporarily disconnects the UI.</Text>
      {status?.operation && <Text size="sm">Last operation: {status.operation.action} — {status.operation.status}</Text>}
      {status && (
        <Table>
          <Table.Thead><Table.Tr><Table.Th>Component</Table.Th><Table.Th>Status</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>
            {status.components.map((component) => (
              <Table.Tr key={component.name}>
                <Table.Td>{component.name}</Table.Td>
                <Table.Td><Badge color={component.status === "healthy" ? "green" : component.status === "unhealthy" || component.status === "stopped" ? "red" : "gray"}>{component.status}</Badge></Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
      <Modal opened={action !== null} onClose={() => setAction(null)} title={action === "shutdown" ? "Shut down the stack?" : "Restart the stack?"}>
        <Stack>
          <Text>{action === "shutdown" ? "The application will become unavailable until started from the host." : "All running application components will be stopped and started again."}</Text>
          <Group>
            <Button variant="default" onClick={() => setAction(null)} disabled={busy}>Cancel</Button>
            <Button color={action === "shutdown" ? "red" : "orange"} loading={busy} onClick={() => void runOperation()}>Confirm</Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
