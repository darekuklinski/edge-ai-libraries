import { useCallback, useEffect, useState } from "react";
import { Alert, Button, Checkbox, Code, Group, Stack, Table, Text, Title } from "@mantine/core";
import axios from "axios";
import { ADMIN_WEB_WRITE_AUDIT_URL, ADMIN_WEB_WRITE_REQUESTS_URL, WEB_WRITE_REQUEST_URL } from "../../config";
import client from "../../utils/client";

type RequestStatus = "pending" | "approved" | "denied";
type RequestRecord = {
  id: number;
  status: RequestStatus;
  requested_at: string;
  reviewed_at: string | null;
};
type AdminRequest = RequestRecord & {
  username: string;
  first_name: string;
  last_name: string;
  email: string;
};
type AuditEntry = {
  id: number;
  username: string;
  model_name: string;
  destination: string;
  request_data: unknown;
  status: string;
  created_at: string;
};

function message(error: unknown, fallback: string): string {
  const detail = axios.isAxiosError(error) ? error.response?.data?.detail : undefined;
  return typeof detail === "string" ? detail : fallback;
}

export function WebWriteRequest() {
  const [request, setRequest] = useState<RequestRecord | null>(null);
  const [hasAccess, setHasAccess] = useState(false);
  const [acknowledged, setAcknowledged] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const response = await client.get<{ request: RequestRecord | null; has_access: boolean }>(WEB_WRITE_REQUEST_URL);
      setRequest(response.data.request);
      setHasAccess(response.data.has_access);
      setLoaded(true);
    } catch (requestError) {
      setLoaded(false);
      setError(message(requestError, "Could not load Web Write request status."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const submit = async () => {
    setBusy(true);
    setError("");
    try {
      const response = await client.post<RequestRecord>(WEB_WRITE_REQUEST_URL, { acknowledged });
      setRequest(response.data);
      setAcknowledged(false);
    } catch (requestError) {
      setError(message(requestError, "Could not submit the request."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Stack maw={700} gap="md">
      <Title order={3}>Web Write access</Title>
      <Alert color="yellow" title="Web Write is not yet available">
        Approval prepares access for a future feature. It does not let the AI submit forms or send data to websites now.
      </Alert>
      {error && <Alert color="red">{error}{!loaded && !loading && <Button variant="subtle" size="xs" onClick={() => void load()}>Retry</Button>}</Alert>}
      {loading ? <Text size="sm">Loading request status…</Text> : loaded && <>
        <Text size="sm" role="status">
          {hasAccess ? "Web Write access is approved." :
            request?.status === "pending" ? "Your request is pending administrator review." :
              request?.status === "denied" ? "Your last request was denied. You may submit another." :
                request?.status === "approved" ? "Your previous access was removed. You may submit another request." :
                  "You have not requested Web Write access."}
        </Text>
        {!hasAccess && request?.status !== "pending" && <>
          <Text size="sm">First save your first name, surname, and email in Profile. These details will be shared with administrators reviewing your request.</Text>
          <Alert color="orange" title="Risks of AI web writing">
            AI can send incorrect or sensitive information to third parties, follow malicious instructions, or take unintended and irreversible actions. Data sent to a website may be retained or disclosed.
          </Alert>
          <Checkbox
            label="I understand and accept these risks."
            checked={acknowledged}
            onChange={(event) => setAcknowledged(event.currentTarget.checked)}
          />
          <Group><Button disabled={!acknowledged} loading={busy} onClick={() => void submit()}>Request Web Write access</Button></Group>
        </>}
      </>}
    </Stack>
  );
}

export function WebWriteRequests({ onReviewed }: { onReviewed: () => void }) {
  const [requests, setRequests] = useState<AdminRequest[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const response = await client.get<{ requests: AdminRequest[] }>(ADMIN_WEB_WRITE_REQUESTS_URL);
      setRequests(response.data.requests);
    } catch (requestError) {
      setError(message(requestError, "Could not load Web Write requests."));
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const review = async (id: number, decision: "approved" | "denied") => {
    setBusy(id);
    setError("");
    setSuccess("");
    try {
      await client.put(`${ADMIN_WEB_WRITE_REQUESTS_URL}/${id}`, { decision });
      onReviewed();
      await load();
      setSuccess(`Request ${decision}.`);
    } catch (requestError) {
      setError(message(requestError, "Could not review the request."));
    } finally {
      setBusy(null);
    }
  };

  return (
    <Stack gap="md">
      <Title order={3}>Web Write requests</Title>
      <Text size="sm" c="dimmed">Approval grants the managed role for a future feature; web writing is not enabled yet.</Text>
      {error && <Alert color="red">{error}<Button variant="subtle" size="xs" onClick={() => void load()}>Reload</Button></Alert>}
      {success && <Alert color="green">{success}</Alert>}
      {loading ? <Text>Loading requests…</Text> : requests.length === 0 ? <Text size="sm">No requests.</Text> :
        <Table.ScrollContainer minWidth={720}><Table>
          <Table.Thead><Table.Tr><Table.Th>Account</Table.Th><Table.Th>Profile at request</Table.Th><Table.Th>Requested</Table.Th><Table.Th>Status</Table.Th><Table.Th>Actions</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>{requests.map((request) => <Table.Tr key={request.id}>
            <Table.Td>{request.username}</Table.Td>
            <Table.Td>{request.first_name} {request.last_name}<Text size="xs">{request.email}</Text></Table.Td>
            <Table.Td>{new Date(request.requested_at).toLocaleString()}</Table.Td>
            <Table.Td>{request.status}</Table.Td>
            <Table.Td>{request.status === "pending" && <Group gap="xs">
              <Button size="xs" loading={busy === request.id} disabled={busy !== null} onClick={() => void review(request.id, "approved")}>Approve</Button>
              <Button size="xs" color="red" variant="light" disabled={busy !== null} onClick={() => void review(request.id, "denied")}>Deny</Button>
            </Group>}</Table.Td>
          </Table.Tr>)}</Table.Tbody>
        </Table></Table.ScrollContainer>}
    </Stack>
  );
}

export function WebWriteAudit() {
  const [entries, setEntries] = useState<AuditEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const response = await client.get<{ entries: AuditEntry[] }>(ADMIN_WEB_WRITE_AUDIT_URL);
      setEntries(response.data.entries);
    } catch (requestError) {
      setError(message(requestError, "Could not load the Web Write audit log."));
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  return <Stack gap="md">
    <Title order={3}>Web Write audit log</Title>
    <Text size="sm" c="dimmed">The latest 100 attempts are shown. Audit data may contain sensitive information. No web writing is implemented yet.</Text>
    {error && <Alert color="red">{error}<Button variant="subtle" size="xs" onClick={() => void load()}>Retry</Button></Alert>}
    {loading ? <Text>Loading audit log…</Text> : entries.length === 0 && !error ? <Text size="sm">No Web Write attempts.</Text> :
      entries.map((entry) => <Stack key={entry.id} gap="xs">
        <Text size="sm">{entry.username} · {new Date(entry.created_at).toLocaleString()} · {entry.status}</Text>
        <Text size="sm">Model: {entry.model_name} | Destination: {entry.destination}</Text>
        <Code block style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{JSON.stringify(entry.request_data, null, 2)}</Code>
      </Stack>)}
  </Stack>;
}
