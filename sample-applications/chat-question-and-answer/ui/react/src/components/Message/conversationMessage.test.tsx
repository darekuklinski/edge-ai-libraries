import { fireEvent, render, screen } from "@testing-library/react"
import { MantineProvider } from "@mantine/core"
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest"
import { ConversationMessage } from "./conversationMessage"

beforeEach(() => {
  vi.stubGlobal(
    "matchMedia",
    vi.fn().mockImplementation((media: string) => ({
      matches: false,
      media,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  )
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe("ConversationMessage markdown", () => {
  test("renders tables whose rows are separated by blank lines", () => {
    const message = [
      "## Saga gier Resident Evil",
      "",
      "### Główne serie",
      "",
      "| Seria | Kluczowe tytuły | Platformy |",
      "",
      "|-------|-----------------|-----------|",
      "",
      "| **Seria główna** | *Requiem*, *Village* | PS5, PC |",
      "",
      "| **Revelations** | *Revelations* (2013) | PC, PS3 |",
    ].join("\\n")

    const { container } = render(
      <ConversationMessage message={message} human={false} date={0} />,
    )

    const table = container.querySelector("table")
    expect(table).not.toBeNull()
    expect(table?.parentElement?.className).toContain("tableWrapper")
    expect(table?.querySelectorAll("tbody tr")).toHaveLength(2)
    expect(table?.querySelector("th")?.textContent).toBe("Seria")
    expect(table?.querySelector("strong")?.textContent).toBe("Seria główna")
    expect(container.querySelectorAll("p")).toHaveLength(0)
  })

  test("shows collapsible thinking status only when enabled", () => {
    const thinkingBlocks = [{
      type: "retrieval",
      title: "Retrieving relevant documents",
      details: "Searching the knowledge base.",
      metadata: { num_docs: 3 },
    }]
    const { rerender } = render(
      <MantineProvider>
        <ConversationMessage
          message="**Answer**"
          human={false}
          date={0}
          thinkingBlocks={thinkingBlocks}
          showThinking
        />
      </MantineProvider>,
    )

    const trigger = screen.getByRole("button", { name: /Retrieving relevant documents/ })
    expect(trigger).toHaveAttribute("aria-expanded", "false")
    expect(screen.queryByText("Searching the knowledge base.")).toBeNull()
    fireEvent.click(trigger)
    expect(trigger).toHaveAttribute("aria-expanded", "true")
    expect(screen.getByRole("region", { name: "Retrieving relevant documents details" })).toHaveTextContent(
      "Searching the knowledge base.",
    )

    rerender(
      <MantineProvider>
        <ConversationMessage
          message="**Answer**"
          human={false}
          date={0}
          thinkingBlocks={thinkingBlocks}
        />
      </MantineProvider>,
    )
    expect(screen.queryByRole("button", { name: /Retrieving relevant documents/ })).toBeNull()
  })
})
