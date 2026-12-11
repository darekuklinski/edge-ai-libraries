import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MantineProvider, Tabs } from "@mantine/core";
import { beforeEach, expect, it, vi } from "vitest";
import client from "../../utils/client";
import { AccessRoles } from "./AccessRoles";

vi.mock("../../utils/client", () => ({
  default: { get: vi.fn(), post: vi.fn(), put: vi.fn() },
}));

beforeEach(() => {
  vi.clearAllMocks();
  vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({
    matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn(),
    addListener: vi.fn(), removeListener: vi.fn(),
  }));
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
});

function renderRoles(users: Parameters<typeof AccessRoles>[0]["users"] = []) {
  return render(<MantineProvider><Tabs defaultValue="roles">
    <Tabs.List><Tabs.Tab value="roles">Access roles</Tabs.Tab><Tabs.Tab value="assign-roles">Assign user roles</Tabs.Tab></Tabs.List>
    <AccessRoles users={users} />
  </Tabs></MantineProvider>);
}

it("creates a role with selected permissions", async () => {
  vi.mocked(client.get).mockResolvedValue({
    data: { roles: [], memberships: [], permissions: ["models.read", "models.execute"] },
  } as never);
  vi.mocked(client.post).mockResolvedValue({ data: {} } as never);
  renderRoles();
  fireEvent.change(await screen.findByLabelText(/New role name/), { target: { value: "Operators" } });
  fireEvent.click(screen.getByLabelText("models.execute"));
  fireEvent.click(screen.getByRole("button", { name: "Create role" }));
  await waitFor(() => expect(client.post).toHaveBeenCalledWith(
    expect.stringContaining("/admin/access-roles"), { name: "Operators", permissions: ["models.execute"] },
  ));
  expect(await screen.findByText("Role saved.")).toBeTruthy();
});

it("shows role load errors without exposing an empty editor", async () => {
  vi.mocked(client.get).mockRejectedValue(new Error("offline"));
  renderRoles();
  expect(await screen.findByText("Could not load access roles.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Create role" })).toBeNull();
});

it("removes a user's assigned role", async () => {
  vi.mocked(client.get).mockResolvedValue({
    data: {
      roles: [{ id: 2, name: "Reader", permissions: ["models.read"] }],
      memberships: [{ user_id: 7, role_id: 2 }],
      permissions: ["models.read"],
    },
  } as never);
  vi.mocked(client.put).mockResolvedValue({ data: {} } as never);
  renderRoles([{ id: 7, username: "member", role: "standard" }]);
  fireEvent.click(screen.getByRole("tab", { name: "Assign user roles" }));
  fireEvent.click(await screen.findByRole("combobox", { name: "User" }));
  fireEvent.click(await screen.findByRole("option", { name: "member" }));
  fireEvent.click(screen.getByRole("combobox", { name: "Assigned roles" }));
  fireEvent.click(await screen.findByRole("option", { name: "Reader" }));
  fireEvent.click(screen.getByRole("button", { name: "Save user roles" }));
  await waitFor(() => expect(client.put).toHaveBeenCalledWith(
    expect.stringContaining("/admin/users/7/access-roles"), { role_ids: [] },
  ));
});
