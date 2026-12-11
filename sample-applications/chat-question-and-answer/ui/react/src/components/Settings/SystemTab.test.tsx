import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MantineProvider } from "@mantine/core";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import client from "../../utils/client";
import { SystemTab } from "./SystemTab";

vi.mock("../../utils/client", () => ({
  default: { get: vi.fn(), post: vi.fn() },
}));

describe("SystemTab", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({
      matches: false, addListener: vi.fn(), removeListener: vi.fn(),
      addEventListener: vi.fn(), removeEventListener: vi.fn(),
    }));
    vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    vi.mocked(client.get).mockResolvedValue({
      data: {
        components: [{ name: "pgvector", status: "healthy" }, { name: "chatqna", status: "stopped" }],
        operation: null,
        postgres_ui_url: "https://db.example.test",
      },
    } as never);
  });

  afterEach(() => vi.unstubAllGlobals());

  it("shows component health and requires confirmation before restart", async () => {
    vi.mocked(client.post).mockResolvedValue({ data: { status: "accepted" } } as never);
    render(<MantineProvider><SystemTab /></MantineProvider>);
    expect(await screen.findByText("pgvector")).toBeTruthy();
    expect(screen.getByText("healthy")).toBeTruthy();
    expect(screen.getByText("stopped")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open PostgreSQL UI" }).getAttribute("href")).toBe("https://db.example.test");
    fireEvent.click(screen.getByRole("button", { name: "Restart stack" }));
    expect(client.post).not.toHaveBeenCalled();
    fireEvent.click(await screen.findByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(client.post).toHaveBeenCalledWith(expect.stringContaining("/admin/system/restart")));
    expect(await screen.findByText(/Restart requested/)).toBeTruthy();
  });

  it("reports an unavailable helper and disables maintenance actions", async () => {
    vi.mocked(client.get).mockRejectedValue(new Error("offline"));
    render(<MantineProvider><SystemTab /></MantineProvider>);
    expect(await screen.findByText(/System status is unavailable/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Shut down stack" })).toHaveProperty("disabled", true);
  });
});
