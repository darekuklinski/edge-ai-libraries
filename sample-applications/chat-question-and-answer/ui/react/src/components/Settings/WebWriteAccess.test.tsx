import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MantineProvider } from "@mantine/core";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import client from "../../utils/client";
import { WebWriteAudit, WebWriteRequest, WebWriteRequests } from "./WebWriteAccess";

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
afterEach(() => vi.unstubAllGlobals());

it("requires the risk acknowledgment before requesting access", async () => {
  vi.mocked(client.get).mockResolvedValue({ data: { request: null, has_access: false } } as never);
  vi.mocked(client.post).mockResolvedValue({
    data: { id: 1, status: "pending", requested_at: "2026-01-01T00:00:00Z", reviewed_at: null },
  } as never);
  render(<MantineProvider><WebWriteRequest /></MantineProvider>);
  expect(await screen.findByText(/AI can send incorrect or sensitive information/)).toBeTruthy();
  const submit = screen.getByRole("button", { name: "Request Web Write access" });
  expect(submit).toHaveProperty("disabled", true);
  fireEvent.click(screen.getByRole("checkbox", { name: "I understand and accept these risks." }));
  fireEvent.click(submit);
  await waitFor(() => expect(client.post).toHaveBeenCalledWith(
    expect.stringContaining("/auth/web-write-request"), { acknowledged: true },
  ));
  expect(await screen.findByText("Your request is pending administrator review.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Request Web Write access" })).toBeNull();
});

it("shows a denied request and permits another request", async () => {
  vi.mocked(client.get).mockResolvedValue({
    data: { request: { id: 1, status: "denied" }, has_access: false },
  } as never);
  render(<MantineProvider><WebWriteRequest /></MantineProvider>);
  expect(await screen.findByText("Your last request was denied. You may submit another.")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Request Web Write access" })).toHaveProperty("disabled", true);
});

it("allows an administrator to approve a request and refreshes the role list", async () => {
  const request = {
    id: 7, username: "member", first_name: "Ada", last_name: "Lovelace",
    email: "ada@example.com", status: "pending", requested_at: "2026-01-01T00:00:00Z", reviewed_at: null,
  };
  vi.mocked(client.get)
    .mockResolvedValueOnce({ data: { requests: [request] } } as never)
    .mockResolvedValueOnce({ data: { requests: [{ ...request, status: "approved" }] } } as never);
  vi.mocked(client.put).mockResolvedValue({ data: {} } as never);
  const onReviewed = vi.fn();
  render(<MantineProvider><WebWriteRequests onReviewed={onReviewed} /></MantineProvider>);
  expect(await screen.findByText("ada@example.com")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Approve" }));
  await waitFor(() => expect(client.put).toHaveBeenCalledWith(
    expect.stringMatching(/\/admin\/web-write-requests\/7$/), { decision: "approved" },
  ));
  expect(await screen.findByText("Request approved.")).toBeTruthy();
  expect(onReviewed).toHaveBeenCalledOnce();
  expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
});

it("displays the audit data for administrator review", async () => {
  vi.mocked(client.get).mockResolvedValue({
    data: { entries: [{
      id: 5, username: "member", model_name: "example/model", destination: "https://example.com/",
      request_data: { body: "test data" }, status: "sent", created_at: "2026-01-01T00:00:00Z",
    }] },
  } as never);
  render(<MantineProvider><WebWriteAudit /></MantineProvider>);
  expect(await screen.findByText(/example\/model/)).toBeTruthy();
  expect(screen.getByText(/test data/)).toBeTruthy();
});
