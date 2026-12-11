import { FormEvent, useCallback, useEffect, useState } from "react";
import { Alert, Button, Checkbox, Group, MultiSelect, Select, SimpleGrid, Stack, Tabs, Text, TextInput, Title } from "@mantine/core";
import axios from "axios";
import { ADMIN_ROLES_URL, ADMIN_USERS_URL } from "../../config";
import client from "../../utils/client";

type Role = { id: number; name: string; permissions: string[]; system_key?: string | null };
type User = { id: number; username: string; role: "admin" | "standard" };
type Membership = { user_id: number; role_id: number };

export function AccessRoles({ users }: { users: User[] }) {
  const [roles, setRoles] = useState<Role[]>([]);
  const [memberships, setMemberships] = useState<Membership[]>([]);
  const [permissions, setPermissions] = useState<string[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [grants, setGrants] = useState<string[]>([]);
  const [userId, setUserId] = useState<string | null>(null);
  const [userRoles, setUserRoles] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const managedRole = roles.find((role) => String(role.id) === selected)?.system_key === "web_write";

  const load = useCallback(async () => {
    const response = await client.get<{ roles: Role[]; memberships: Membership[]; permissions: string[] }>(ADMIN_ROLES_URL);
    setRoles(response.data.roles);
    setMemberships(response.data.memberships);
    setPermissions(response.data.permissions);
    setLoaded(true);
  }, []);

  useEffect(() => {
    void load().catch(() => setError("Could not load access roles."));
  }, [load]);

  const run = async (action: () => Promise<void>, message: string) => {
    setError("");
    setSuccess("");
    setBusy(true);
    try {
      await action();
      await load();
      setSuccess(message);
    } catch (requestError) {
      const detail = axios.isAxiosError(requestError) ? requestError.response?.data?.detail : undefined;
      setError(typeof detail === "string" ? detail : "Could not update access roles.");
    } finally {
      setBusy(false);
    }
  };

  const selectRole = (id: string | null) => {
    setSelected(id);
    setName("");
    setGrants(roles.find((role) => String(role.id) === id)?.permissions ?? []);
  };

  const saveRole = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void run(async () => {
      if (selected) {
        await client.put(`${ADMIN_ROLES_URL}/${selected}`, { permissions: grants });
      } else {
        await client.post(ADMIN_ROLES_URL, { name, permissions: grants });
      }
      selectRole(null);
    }, "Role saved.");
  };

  const feedback = <>
    {error && <Alert color="red">{error}</Alert>}
    {success && <Alert color="green">{success}</Alert>}
    {!loaded && !error && <Text>Loading access roles…</Text>}
  </>;

  return (
    <>
    <Tabs.Panel value="roles" pt="md">
    <Stack gap="md">
      <Title order={3}>Access roles</Title>
      <Text size="sm" c="dimmed">
        Users receive the union of their assigned roles. Administrators always have all permissions.
        New accounts receive the Standard role. Model removal remains administrator-only.
        Grant read permission as well as action permissions to manage items in Settings.
        Refresh the page after your access changes.
      </Text>
      {feedback}
      {loaded &&
        <form onSubmit={saveRole}>
          <Stack maw={600}>
            <Select label="Edit role" placeholder="Create a new role" clearable value={selected}
              data={roles.map((role) => ({ value: String(role.id), label: role.name }))} onChange={selectRole} />
            {!selected && <TextInput label="New role name" value={name} onChange={(event) => setName(event.currentTarget.value)} maxLength={64} required />}
            {managedRole && <Text size="sm">This role is managed through Web Write access requests.</Text>}
            <Checkbox.Group label="Permissions" value={grants} onChange={setGrants}>
              <SimpleGrid cols={{ base: 1, sm: 2, md: 3 }} spacing="xs" mt="xs">
                {permissions.filter((permission) => permission !== "web_access.write" || managedRole).map((permission) => <Checkbox key={permission} value={permission} label={permission} disabled={managedRole} />)}
              </SimpleGrid>
            </Checkbox.Group>
            <Group><Button type="submit" loading={busy} disabled={managedRole}>{selected ? "Save permissions" : "Create role"}</Button></Group>
          </Stack>
        </form>}
    </Stack>
    </Tabs.Panel>
    <Tabs.Panel value="assign-roles" pt="md">
      <Stack gap="md">
        <Title order={3}>Assign user roles</Title>
        {feedback}
        {loaded &&
        <form onSubmit={(event) => {
          event.preventDefault();
          if (userId) void run(async () => {
            await client.put(`${ADMIN_USERS_URL}/${userId}/access-roles`, { role_ids: userRoles.map(Number) });
          }, "User roles updated.");
        }}>
          <Stack maw={600}>
            <Select label="User" value={userId} data={users.map((user) => ({ value: String(user.id), label: user.username }))}
              onChange={(value) => {
                setUserId(value);
                setUserRoles(memberships.filter((item) => String(item.user_id) === value).map((item) => String(item.role_id)));
              }} />
            <MultiSelect label="Assigned roles" value={userRoles} onChange={setUserRoles}
              data={roles.map((role) => ({ value: String(role.id), label: role.name }))} disabled={!userId} />
            <Group><Button type="submit" disabled={!userId} loading={busy}>Save user roles</Button></Group>
          </Stack>
        </form>}
      </Stack>
    </Tabs.Panel>
    </>
  );
}
