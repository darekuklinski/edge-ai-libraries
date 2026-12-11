import { FormEvent, useCallback, useEffect, useState } from "react";
import {
  Alert,
  Badge,
  Button,
  Checkbox,
  Code,
  Group,
  Modal,
  PasswordInput,
  ScrollArea,
  Select,
  Stack,
  Table,
  Tabs,
  Text,
  TextInput,
  Title,
} from "@mantine/core";
import axios from "axios";
import { ADMIN_USERS_URL, AUTH_URL, SETTINGS_MODELS_URL } from "../../config";
import client from "../../utils/client";
import classes from "./SettingsPage.module.scss";
import { SystemPromptsTab } from "./SystemPromptsTab";
import { WebAccessTab } from "./WebAccessTab";
import { AccessRoles } from "./AccessRoles";
import { WebWriteAudit, WebWriteRequest, WebWriteRequests } from "./WebWriteAccess";
import { PreferencesTab } from "./PreferencesTab";
import { SystemTab } from "./SystemTab";
import { ModelRecommendationsTab, type ModelRecommendation } from "./ModelRecommendationsTab";

type SettingsPageProps = {
  onBack: () => void;
  isAdmin?: boolean;
  currentUserId?: number;
  permissions?: string[];
};

type AccountProfile = {
  first_name: string | null;
  last_name: string | null;
  email: string | null;
};

function AccountProfileTab() {
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [email, setEmail] = useState("");
  const [loading, setLoading] = useState(true);
  const [loaded, setLoaded] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const applyProfile = (profile: AccountProfile) => {
    setFirstName(profile.first_name ?? "");
    setLastName(profile.last_name ?? "");
    setEmail(profile.email ?? "");
  };

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const response = await client.get<AccountProfile>(`${AUTH_URL}/profile`);
      applyProfile(response.data);
      setLoaded(true);
    } catch {
      setLoaded(false);
      setError("Could not load your account details. Please retry.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError("");
    setSuccess("");
    setSaving(true);
    try {
      const response = await client.put<AccountProfile>(`${AUTH_URL}/profile`, {
        first_name: firstName,
        last_name: lastName,
        email,
      });
      applyProfile(response.data);
      setSuccess("Your account details have been saved.");
    } catch {
      setError("Could not save your account details. Please try again.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Stack maw={480} gap="md">
      <Text c="dimmed" size="sm">These account details are optional.</Text>
      {error && <Alert color="red">{error}{!loaded && !loading && (
        <Button size="xs" variant="subtle" onClick={() => void load()}>Retry</Button>
      )}</Alert>}
      {success && <Alert color="green">{success}</Alert>}
      {loading ? <Text size="sm">Loading account details…</Text> : loaded && (
        <form onSubmit={save}>
          <Stack gap="md">
            <TextInput label="First name" autoComplete="given-name" maxLength={128} disabled={saving}
              value={firstName} onChange={(event) => setFirstName(event.currentTarget.value)} />
            <TextInput label="Surname" autoComplete="family-name" maxLength={128} disabled={saving}
              value={lastName} onChange={(event) => setLastName(event.currentTarget.value)} />
            <TextInput label="Email address" type="email" autoComplete="email" maxLength={254} disabled={saving}
              value={email} onChange={(event) => setEmail(event.currentTarget.value)} />
            <Group><Button type="submit" loading={saving}>Save account details</Button></Group>
          </Stack>
        </form>
      )}
    </Stack>
  );
}

function AccountTab() {
  const [section, setSection] = useState<string | null>("profile");
  return (
    <Tabs value={section} onChange={setSection}>
      <Tabs.List aria-label="Account sections">
        <Tabs.Tab value="profile">Profile</Tabs.Tab>
        <Tabs.Tab value="password">Password</Tabs.Tab>
        <Tabs.Tab value="web-write">Web Write access</Tabs.Tab>
      </Tabs.List>
      <Tabs.Panel value="profile" pt="md"><AccountProfileTab /></Tabs.Panel>
      <Tabs.Panel value="password" pt="md"><ChangePasswordTab /></Tabs.Panel>
      <Tabs.Panel value="web-write" pt="md">{section === "web-write" && <WebWriteRequest />}</Tabs.Panel>
    </Tabs>
  );
}

function ChangePasswordTab() {
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError("");
    setSuccess("");

    if (newPassword !== confirmPassword) {
      setError("New password and confirmation do not match.");
      return;
    }

    setIsSubmitting(true);
    try {
      await client.post(`${AUTH_URL}/change-password`, {
        current_password: currentPassword,
        new_password: newPassword,
      });
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setSuccess("Your password has been changed.");
    } catch (requestError) {
      if (axios.isAxiosError(requestError)) {
        const detail = requestError.response?.data?.detail;
        setError(
          typeof detail === "string"
            ? detail
            : "Could not change your password. Please try again.",
        );
      } else {
        setError("Could not change your password. Please try again.");
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <form onSubmit={submit}>
      <Stack maw={480} gap="md">
        <Text c="dimmed" size="sm">
          Enter your current password, then choose and confirm a new password.
        </Text>
        {error && <Alert color="red">{error}</Alert>}
        {success && <Alert color="green">{success}</Alert>}
        <PasswordInput
          label="Current password"
          autoComplete="current-password"
          value={currentPassword}
          onChange={(event) => setCurrentPassword(event.currentTarget.value)}
          maxLength={128}
          required
        />
        <PasswordInput
          label="New password"
          autoComplete="new-password"
          value={newPassword}
          onChange={(event) => setNewPassword(event.currentTarget.value)}
          minLength={8}
          maxLength={128}
          required
        />
        <PasswordInput
          label="Confirm new password"
          autoComplete="new-password"
          value={confirmPassword}
          onChange={(event) => setConfirmPassword(event.currentTarget.value)}
          minLength={8}
          maxLength={128}
          required
        />
        <Group>
          <Button type="submit" loading={isSubmitting}>
            Change password
          </Button>
        </Group>
      </Stack>
    </form>
  );
}

function HuggingFaceTokenTab({
  onConfiguredChange,
}: {
  onConfiguredChange: (configured: boolean) => void;
}) {
  const [token, setToken] = useState("");
  const [isConfigured, setIsConfigured] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const refreshStatus = useCallback(async () => {
    setError("");
    try {
      const response = await client.get<{ configured: boolean }>(
        `${AUTH_URL}/huggingface-token`,
      );
      setIsConfigured(response.data.configured);
      onConfiguredChange(response.data.configured);
    } catch (requestError) {
      if (axios.isAxiosError(requestError)) {
        const detail = requestError.response?.data?.detail;
        setError(
          typeof detail === "string"
            ? detail
            : "Could not load token status. Please try again.",
        );
      } else {
        setError("Could not load token status. Please try again.");
      }
    } finally {
      setIsLoading(false);
    }
  }, [onConfiguredChange]);

  useEffect(() => {
    void refreshStatus();
  }, [refreshStatus]);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError("");
    setSuccess("");
    setIsSubmitting(true);
    try {
      await client.put(`${AUTH_URL}/huggingface-token`, { token });
      setToken("");
      setIsConfigured(true);
      onConfiguredChange(true);
      setSuccess("Your Hugging Face token has been saved securely.");
    } catch (requestError) {
      if (axios.isAxiosError(requestError)) {
        const detail = requestError.response?.data?.detail;
        setError(
          typeof detail === "string"
            ? detail
            : "Could not save your token. Please try again.",
        );
      } else {
        setError("Could not save your token. Please try again.");
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  const removeToken = async () => {
    setError("");
    setSuccess("");
    setIsSubmitting(true);
    try {
      await client.delete(`${AUTH_URL}/huggingface-token`);
      setIsConfigured(false);
      onConfiguredChange(false);
      setToken("");
      setSuccess("Your saved Hugging Face token has been removed.");
    } catch (requestError) {
      if (axios.isAxiosError(requestError)) {
        const detail = requestError.response?.data?.detail;
        setError(
          typeof detail === "string"
            ? detail
            : "Could not remove your token. Please try again.",
        );
      } else {
        setError("Could not remove your token. Please try again.");
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Stack maw={520} gap="md">
      <Text c="dimmed" size="sm">
        Save a Hugging Face token for future model downloads. The token is never
        shown again after saving.
      </Text>
      {isLoading ? (
        <Text size="sm">Checking saved token…</Text>
      ) : (
        <Text size="sm" role="status">
          {isConfigured ? "A token is saved." : "No token is saved."}
        </Text>
      )}
      {error && <Alert color="red">{error}</Alert>}
      {success && <Alert color="green">{success}</Alert>}
      <form onSubmit={submit}>
        <Stack gap="md">
          <PasswordInput
            label="Hugging Face API token"
            aria-label="Hugging Face API token"
            autoComplete="new-password"
            value={token}
            onChange={(event) => setToken(event.currentTarget.value)}
            maxLength={4096}
            placeholder={isConfigured ? "Enter a new token to replace it" : "hf_…"}
            required
          />
          <Group>
            <Button type="submit" loading={isSubmitting} disabled={isLoading || !token}>
              Save token
            </Button>
            {isConfigured && (
              <Button
                type="button"
                color="red"
                variant="light"
                loading={isSubmitting}
                onClick={() => void removeToken()}
              >
                Remove token
              </Button>
            )}
          </Group>
        </Stack>
      </form>
    </Stack>
  );
}

type ManagedAccount = {
  id: number;
  username: string;
  role: "admin" | "standard";
};

function AdminManagementTab({ currentUserId }: { currentUserId?: number }) {
  const [section, setSection] = useState<string | null>("users");
  const [roleRevision, setRoleRevision] = useState(0);
  const [users, setUsers] = useState<ManagedAccount[]>([]);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [updatingUserId, setUpdatingUserId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const loadUsers = useCallback(async () => {
    try {
      const response = await client.get<{ users: ManagedAccount[] }>(ADMIN_USERS_URL);
      setUsers(response.data.users);
      setError("");
    } catch (requestError) {
      const detail = axios.isAxiosError(requestError)
        ? requestError.response?.data?.detail
        : undefined;
      setError(typeof detail === "string" ? detail : "Could not load user accounts.");
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadUsers();
  }, [loadUsers]);

  const createAdmin = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError("");
    setSuccess("");
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }

    setIsSubmitting(true);
    try {
      await client.post(ADMIN_USERS_URL, { username, password });
      setUsername("");
      setPassword("");
      setConfirmPassword("");
      setSuccess(`Administrator account "${username}" was created.`);
      await loadUsers();
    } catch (requestError) {
      const detail = axios.isAxiosError(requestError)
        ? requestError.response?.data?.detail
        : undefined;
      setError(typeof detail === "string" ? detail : "Could not create the administrator account.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const changeRole = async (user: ManagedAccount) => {
    const role = user.role === "admin" ? "standard" : "admin";
    setError("");
    setSuccess("");
    setUpdatingUserId(user.id);
    try {
      await client.put(`${ADMIN_USERS_URL}/${user.id}/role`, { role });
      setSuccess(`${user.username} is now in the ${role} group.`);
      await loadUsers();
    } catch (requestError) {
      const detail = axios.isAxiosError(requestError)
        ? requestError.response?.data?.detail
        : undefined;
      setError(typeof detail === "string" ? detail : "Could not update the account group.");
    } finally {
      setUpdatingUserId(null);
    }
  };

  return (
    <Stack gap="md">
      {error && <Alert color="red">{error}</Alert>}
      {success && <Alert color="green">{success}</Alert>}
      <Tabs value={section} onChange={setSection}>
        <Tabs.List aria-label="Admin sections">
          <Tabs.Tab value="users">User accounts</Tabs.Tab>
          <Tabs.Tab value="roles">Access roles</Tabs.Tab>
          <Tabs.Tab value="assign-roles">Assign user roles</Tabs.Tab>
          <Tabs.Tab value="web-write-requests">Web Write requests</Tabs.Tab>
          <Tabs.Tab value="web-write-audit">Web Write audit</Tabs.Tab>
          <Tabs.Tab value="system">System</Tabs.Tab>
          <Tabs.Tab value="create">Create admin</Tabs.Tab>
        </Tabs.List>
      <Tabs.Panel value="users" pt="md">
      <Stack gap="xs">
        <Title order={3}>User accounts</Title>
        <Text c="dimmed" size="sm">
          Admins can promote standard users or move administrators back to the standard group.
        </Text>
        {isLoading ? (
          <Text size="sm">Loading user accounts…</Text>
        ) : users.length === 0 ? (
          <Text c="dimmed" size="sm">No user accounts found.</Text>
        ) : (
          <Table withTableBorder withColumnBorders>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Username</Table.Th>
                <Table.Th>Group</Table.Th>
                <Table.Th>Action</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {users.map((user) => (
                <Table.Tr key={user.id}>
                  <Table.Td>{user.username}</Table.Td>
                  <Table.Td>
                    <Badge color={user.role === "admin" ? "blue" : "gray"}>
                      {user.role === "admin" ? "Admin" : "Standard"}
                    </Badge>
                  </Table.Td>
                  <Table.Td>
                    <Button
                      size="xs"
                      variant="light"
                      color={user.role === "admin" ? "gray" : "blue"}
                      loading={updatingUserId === user.id}
                      disabled={user.id === currentUserId && user.role === "admin"}
                      onClick={() => void changeRole(user)}
                    >
                      {user.role === "admin" ? "Demote to standard" : "Promote to admin"}
                    </Button>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
      </Stack>
      </Tabs.Panel>

      <AccessRoles key={roleRevision} users={users} />

      <Tabs.Panel value="web-write-requests" pt="md">
        {section === "web-write-requests" && <WebWriteRequests onReviewed={() => setRoleRevision((revision) => revision + 1)} />}
      </Tabs.Panel>
      <Tabs.Panel value="web-write-audit" pt="md">
        {section === "web-write-audit" && <WebWriteAudit />}
      </Tabs.Panel>

      <Tabs.Panel value="system" pt="md">
        {section === "system" && <SystemTab />}
      </Tabs.Panel>

      <Tabs.Panel value="create" pt="md">
      <Stack gap="xs">
        <Title order={3}>Create administrator account</Title>
        <Text c="dimmed" size="sm">
          The new account will be created directly in the admin group.
        </Text>
        <form onSubmit={createAdmin}>
          <Stack maw={480} gap="md">
            <TextInput
              label="Username"
              autoComplete="username"
              value={username}
              onChange={(event) => setUsername(event.currentTarget.value)}
              minLength={3}
              maxLength={32}
              pattern="[A-Za-z0-9_.-]+"
              required
            />
            <PasswordInput
              label="Temporary password"
              autoComplete="new-password"
              value={password}
              onChange={(event) => setPassword(event.currentTarget.value)}
              minLength={8}
              maxLength={128}
              required
            />
            <PasswordInput
              label="Confirm password"
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(event) => setConfirmPassword(event.currentTarget.value)}
              minLength={8}
              maxLength={128}
              required
            />
            <Group>
              <Button type="submit" loading={isSubmitting}>
                Create admin account
              </Button>
            </Group>
          </Stack>
        </form>
      </Stack>
      </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}

type ManagedModel = {
  id: string;
  model_name: string;
  display_name: string;
  task: "llm" | "embedding" | "reranker";
  status: "queued" | "downloading" | "ready" | "failed" | "deleting";
  is_default: boolean;
  is_decision_model: boolean;
  backend: string | null;
  artifact_location: string | null;
  metadata: {
    device?: string;
    precision?: string;
    is_ovms?: boolean;
    requested_at?: string;
    logs?: string;
  };
};

type ModelDownloadRequest = {
  model_name: string;
  task: ManagedModel["task"];
  device: "CPU" | "GPU" | "NPU";
  precision: "int4" | "int8" | "fp16" | "fp32";
  is_ovms: boolean;
};

function ModelManagementTab({ isAdmin, canWrite, canAdd }: { isAdmin: boolean; canWrite: boolean; canAdd: boolean }) {
  const [models, setModels] = useState<ManagedModel[]>([]);
  const [modelName, setModelName] = useState("");
  const [task, setTask] = useState<ModelDownloadRequest["task"]>("llm");
  const [device, setDevice] = useState<ModelDownloadRequest["device"]>("CPU");
  const [precision, setPrecision] = useState<ModelDownloadRequest["precision"]>("int8");
  const [isOvms, setIsOvms] = useState(true);
  const [hasHuggingFaceToken, setHasHuggingFaceToken] = useState<boolean | null>(null);
  const [submittingModelName, setSubmittingModelName] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [selectedFailure, setSelectedFailure] = useState<ManagedModel | null>(null);
  const [selectedRemoval, setSelectedRemoval] = useState<ManagedModel | null>(null);
  const [isRemoving, setIsRemoving] = useState(false);
  const [isSavingDecisionModel, setIsSavingDecisionModel] = useState(false);
  const [dismissedNotifications, setDismissedNotifications] = useState<string[]>([]);

  const loadModels = useCallback(async () => {
    try {
      const response = await client.get<{ models: ManagedModel[] }>(
        SETTINGS_MODELS_URL,
      );
      setModels(response.data.models);
      setError("");
    } catch (requestError) {
      if (axios.isAxiosError(requestError)) {
        const detail = requestError.response?.data?.detail;
        setError(
          typeof detail === "string"
            ? detail
            : "Could not load models. Check that the model download service is available.",
        );
      } else {
        setError("Could not load models. Check that the model download service is available.");
      }
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadModels();
    const timer = window.setInterval(() => void loadModels(), 4000);
    return () => window.clearInterval(timer);
  }, [loadModels]);

  const requestModel = async (request: ModelDownloadRequest) => {
    setError("");
    setSuccess("");
    setIsSubmitting(true);
    setSubmittingModelName(request.model_name);
    try {
      await client.post(SETTINGS_MODELS_URL, request);
      setSuccess(`A request to add ${request.model_name} was submitted.`);
      await loadModels();
      return true;
    } catch (requestError) {
      let requestMessage: string;
      if (axios.isAxiosError(requestError)) {
        const detail = requestError.response?.data?.detail;
        requestMessage = typeof detail === "string"
          ? detail
          : "Could not submit the model request. Please try again.";
      } else {
        requestMessage = "Could not submit the model request. Please try again.";
      }
      await loadModels();
      setError(requestMessage);
      return false;
    } finally {
      setIsSubmitting(false);
      setSubmittingModelName(null);
    }
  };

  const submitModel = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const submitted = await requestModel({
      model_name: modelName.trim(),
      task,
      device,
      precision,
      is_ovms: isOvms,
    });
    if (submitted) {
      setModelName("");
    }
  };

  const makeDefault = async (model: ManagedModel) => {
    setError("");
    setSuccess("");
    try {
      await client.put(`${SETTINGS_MODELS_URL}/default`, { model_id: model.id });
      setSuccess(`${model.display_name} is now the default ${model.task} model.`);
      await loadModels();
    } catch (requestError) {
      if (axios.isAxiosError(requestError)) {
        const detail = requestError.response?.data?.detail;
        setError(typeof detail === "string" ? detail : "Could not update the default model.");
      } else {
        setError("Could not update the default model.");
      }
    }
  };

  const setDecisionModel = async (model: ManagedModel | null) => {
    setError("");
    setSuccess("");
    setIsSavingDecisionModel(true);
    try {
      await client.put(`${SETTINGS_MODELS_URL}/decision`, {
        model_id: model?.id ?? null,
      });
      setSuccess(
        model
          ? `${model.display_name} will select context for answers.`
          : "The decision model was cleared.",
      );
      await loadModels();
    } catch (requestError) {
      if (axios.isAxiosError(requestError)) {
        const detail = requestError.response?.data?.detail;
        setError(typeof detail === "string" ? detail : "Could not update the decision model.");
      } else {
        setError("Could not update the decision model.");
      }
    } finally {
      setIsSavingDecisionModel(false);
    }
  };

  const removeModel = async () => {
    if (!selectedRemoval) {
      return;
    }
    setError("");
    setSuccess("");
    setIsRemoving(true);
    try {
      await client.delete(SETTINGS_MODELS_URL, {
        data: { model_id: selectedRemoval.id },
      });
      setSuccess(`${selectedRemoval.display_name} was removed from the server.`);
      setSelectedRemoval(null);
      await loadModels();
    } catch (requestError) {
      if (axios.isAxiosError(requestError)) {
        const detail = requestError.response?.data?.detail;
        setError(typeof detail === "string" ? detail : "Could not remove the model.");
      } else {
        setError("Could not remove the model.");
      }
    } finally {
      setIsRemoving(false);
    }
  };

  const notifications = models.filter(
    (model) =>
      model.metadata.requested_at &&
      !dismissedNotifications.includes(model.id) &&
      (model.status === "ready" || model.status === "failed" || model.status === "downloading"),
  );
  const modelTable = (title: string, rows: ManagedModel[]) => (
    <Stack gap="xs">
      <Title order={4}>{title}</Title>
      {rows.length === 0 ? (
        <Text c="dimmed" size="sm">No models found.</Text>
      ) : (
        <Table.ScrollContainer minWidth={720}>
          <Table
            striped
            stripedColor="var(--app-table-stripe)"
            highlightOnHover
            highlightOnHoverColor="var(--app-table-hover)"
            withTableBorder
            withColumnBorders
            borderColor="var(--app-border)"
          >
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Model</Table.Th>
                <Table.Th>Device</Table.Th>
                <Table.Th>Precision</Table.Th>
                <Table.Th>Status</Table.Th>
                <Table.Th>Default</Table.Th>
                <Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {rows.map((model) => (
                <Table.Tr key={model.id}>
                  <Table.Td>
                    <Text fw={500}>{model.display_name}</Text>
                    <Text size="xs" c="dimmed">{model.model_name}</Text>
                  </Table.Td>
                  <Table.Td>{model.metadata.device ?? "—"}</Table.Td>
                  <Table.Td>{model.metadata.precision ?? "—"}</Table.Td>
                  <Table.Td>
                    <Badge color={
                      model.status === "ready" ? "green" :
                        model.status === "failed" ? "red" : "blue"
                    }>
                      {model.status}
                    </Badge>
                  </Table.Td>
                  <Table.Td>{model.is_default ? <Badge>Default</Badge> : "—"}</Table.Td>
                  <Table.Td>
                    <Group gap="xs" wrap="nowrap">
                      {canWrite && model.status === "ready" && !model.is_default && (
                        <Button size="xs" variant="light" onClick={() => void makeDefault(model)}>
                          Set default
                        </Button>
                      )}
                      {canWrite && model.task === "llm" && model.status === "ready" && model.backend === "ovms" && (
                        <Button
                          size="xs"
                          variant={model.is_decision_model ? "filled" : "light"}
                          loading={isSavingDecisionModel}
                          onClick={() => void setDecisionModel(model.is_decision_model ? null : model)}
                        >
                          {model.is_decision_model ? "Clear decision model" : "Use for context selection"}
                        </Button>
                      )}
                      {isAdmin && model.artifact_location && (
                        <Button
                          size="xs"
                          variant="light"
                          color="red"
                          disabled={model.status !== "ready" || model.is_default || model.is_decision_model}
                          onClick={() => setSelectedRemoval(model)}
                        >
                          {model.is_default ? "Change default first" : model.is_decision_model ? "Clear decision model first" : "Remove"}
                        </Button>
                      )}
                    </Group>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
    </Stack>
  );

  return (
    <Stack gap="md">
      {error && <Alert color="red">{error}</Alert>}
      {success && <Alert color="green">{success}</Alert>}
      <Tabs defaultValue="llm">
        <Tabs.List aria-label="Model sections">
          <Tabs.Tab value="llm">LLM models</Tabs.Tab>
          <Tabs.Tab value="embedding">Embedding models</Tabs.Tab>
          <Tabs.Tab value="reranker">Reranker models</Tabs.Tab>
          <Tabs.Tab value="recommendations">Recommendations</Tabs.Tab>
          <Tabs.Tab value="huggingface">Hugging Face token</Tabs.Tab>
          <Tabs.Tab value="notifications">Notifications{notifications.length > 0 ? ` (${notifications.length})` : ""}</Tabs.Tab>
          {canAdd && <Tabs.Tab value="add">Add model</Tabs.Tab>}
        </Tabs.List>
      <Tabs.Panel value="notifications" pt="md">
      <Stack gap="xs">
        <Title order={3}>Model notifications</Title>
        {notifications.length === 0 ? (
          <Text c="dimmed" size="sm">No recent model requests.</Text>
        ) : notifications.map((model) => (
          <Alert
            key={model.id}
            color={model.status === "failed" ? "red" : model.status === "ready" ? "green" : "blue"}
            title={
              model.status === "failed"
                ? `Model request failed: ${model.display_name}`
                : model.status === "ready"
                  ? `Model available: ${model.display_name}`
                  : `Model request in progress: ${model.display_name}`
            }
            withCloseButton
            onClose={() => setDismissedNotifications((current) => [...current, model.id])}
          >
            {model.status === "failed" ? (
              <Button
                size="xs"
                variant="subtle"
                color="red"
                onClick={() => setSelectedFailure(model)}
              >
                View failure log
              </Button>
            ) : model.status === "ready" ? (
              <Text size="sm">The model is ready to use.</Text>
            ) : (
              <Text size="sm">This page checks for updates automatically.</Text>
            )}
          </Alert>
        ))}
      </Stack>
      </Tabs.Panel>

      <Tabs.Panel value="llm" pt="md">
      <Stack gap="xs">
        <Title order={3}>Available models</Title>
        <Text c="dimmed" size="sm">
          Models are shared across users and listed from the OVMS model directory. An optional
          decision model selects up to four relevant context documents when more are available.
          Its response is validated as document indices only; it cannot execute code or tools.
        </Text>
        {isLoading ? (
          <Text size="sm">Loading model catalog…</Text>
        ) : (
          modelTable("LLM", models.filter((model) => model.task === "llm"))
        )}
      </Stack>
      </Tabs.Panel>

      <Tabs.Panel value="embedding" pt="md">
        <Stack gap="xs">
          <Text c="dimmed" size="sm">Changing the embedding default may require re-indexing existing documents.</Text>
          {isLoading ? <Text size="sm">Loading model catalog…</Text> :
            modelTable("Embedding", models.filter((model) => model.task === "embedding"))}
        </Stack>
      </Tabs.Panel>
      <Tabs.Panel value="reranker" pt="md">
        {isLoading ? <Text size="sm">Loading model catalog…</Text> :
          modelTable("Reranker", models.filter((model) => model.task === "reranker"))}
      </Tabs.Panel>
      <Tabs.Panel value="recommendations" pt="md">
        <ModelRecommendationsTab
          models={models}
          hasHuggingFaceToken={hasHuggingFaceToken}
          canAdd={canAdd}
          modelsLoading={isLoading}
          isSubmitting={isSubmitting}
          submittingModelName={submittingModelName}
          onDownload={(recommendation: ModelRecommendation) => {
            void requestModel({
              model_name: recommendation.modelName,
              task: recommendation.task,
              device: recommendation.device,
              precision: recommendation.precision,
              is_ovms: true,
            });
          }}
        />
      </Tabs.Panel>
      <Tabs.Panel value="huggingface" pt="md">
        <HuggingFaceTokenTab onConfiguredChange={setHasHuggingFaceToken} />
      </Tabs.Panel>

      {canAdd && <Tabs.Panel value="add" pt="md"><Stack gap="xs">
        <Title order={3}>Add a Hugging Face model</Title>
        <Text c="dimmed" size="sm">
          The model download service will download or convert the repository using the selected settings.
        </Text>
        <form onSubmit={submitModel}>
          <Stack maw={560} gap="md">
            <TextInput
              label="Hugging Face model name"
              placeholder="deepseek-ai/dspark_qwen3_4b_block7"
              value={modelName}
              onChange={(event) => setModelName(event.currentTarget.value)}
              maxLength={256}
              required
            />
            <Select
              label="Model task"
              data={[
                { value: "llm", label: "LLM" },
                { value: "embedding", label: "Embedding" },
                { value: "reranker", label: "Reranker" },
              ]}
              value={task}
              onChange={(value) => {
                if (value === "llm" || value === "embedding" || value === "reranker") {
                  setTask(value);
                }
              }}
              allowDeselect={false}
            />
            <Group grow>
              <Select
                label="Device"
                data={["CPU", "GPU", "NPU"]}
                value={device}
                onChange={(value) => {
                  if (value === "CPU" || value === "GPU" || value === "NPU") {
                    setDevice(value);
                  }
                }}
                allowDeselect={false}
              />
              <Select
                label="Precision"
                data={["int4", "int8", "fp16", "fp32"]}
                value={precision}
                onChange={(value) => {
                  if (value === "int4" || value === "int8" || value === "fp16" || value === "fp32") {
                    setPrecision(value);
                  }
                }}
                allowDeselect={false}
              />
            </Group>
            <Checkbox
              label="Convert model for OVMS (is_ovms)"
              checked={isOvms}
              onChange={(event) => setIsOvms(event.currentTarget.checked)}
            />
            <Group>
              <Button type="submit" loading={isSubmitting} disabled={isLoading}>
                Request model
              </Button>
            </Group>
          </Stack>
        </form>
      </Stack></Tabs.Panel>}
      </Tabs>

      <Modal
        opened={selectedFailure !== null}
        onClose={() => setSelectedFailure(null)}
        title={`Failure details: ${selectedFailure?.display_name ?? ""}`}
        size="lg"
      >
        <Stack>
          <Text size="sm">Download/conversion log</Text>
          <ScrollArea h={360} type="auto" offsetScrollbars>
            <Code block style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
              {selectedFailure?.metadata.logs || "No detailed log was captured."}
            </Code>
          </ScrollArea>
        </Stack>
      </Modal>
      <Modal
        opened={selectedRemoval !== null}
        onClose={() => setSelectedRemoval(null)}
        title="Remove model from server?"
      >
        <Stack>
          <Text size="sm">
            This permanently deletes the installed files for{" "}
            <strong>{selectedRemoval?.model_name}</strong> and removes its catalog entry.
          </Text>
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setSelectedRemoval(null)}>
              Cancel
            </Button>
            <Button color="red" loading={isRemoving} onClick={() => void removeModel()}>
              Remove model
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}

export function SettingsPage({
  onBack,
  isAdmin = false,
  currentUserId,
  permissions,
}: SettingsPageProps) {
  const can = (permission: string) => isAdmin || permissions?.includes(permission) === true;
  const settingsTabs = [
    {
      value: "account",
      label: "Account",
      panel: <AccountTab />,
    },
    {
      value: "preferences",
      label: "Preferences",
      panel: <PreferencesTab />,
    },
    ...(can("models.read") ? [{
      value: "models",
      label: "Models",
      panel: <ModelManagementTab isAdmin={isAdmin} canWrite={can("models.write")} canAdd={can("models.add")} />,
    }] : []),
    ...(can("web_access.read") ? [{
      value: "web-access",
      label: "Web access",
      panel: <WebAccessTab canAdd={can("web_access.add")} canRemove={can("web_access.remove")} />,
    }] : []),
    ...(can("system_prompt.read")
      ? [{
          value: "system-prompts",
          label: "System prompts",
          panel: <SystemPromptsTab canWrite={can("system_prompt.write")} canAdd={can("system_prompt.add")} canRemove={can("system_prompt.remove")} canReadModels={can("models.read")} />,
        }]
      : []),
    ...(isAdmin ? [{
          value: "admin",
          label: "Admin",
          panel: <AdminManagementTab currentUserId={currentUserId} />,
        }]
      : []),
  ];
  const [activeTab, setActiveTab] = useState<string | null>("account");

  return (
    <main
      className={classes.settingsPage}
      style={{ width: "100%", overflowY: "auto", padding: "32px" }}
    >
      <Stack maw={900} mx="auto" gap="xl">
        <Group justify="space-between">
          <Title order={2}>Settings</Title>
          <Button variant="subtle" onClick={onBack}>
            Back to chat
          </Button>
        </Group>
        <Tabs value={activeTab} onChange={setActiveTab}>
          <Tabs.List>
            {settingsTabs.map((tab) => (
              <Tabs.Tab key={tab.value} value={tab.value}>
                {tab.label}
              </Tabs.Tab>
            ))}
          </Tabs.List>
        </Tabs>
        <div style={{ paddingTop: "var(--mantine-spacing-xl)" }}>
          {settingsTabs.find((tab) => tab.value === activeTab)?.panel}
        </div>
      </Stack>
    </main>
  );
}
