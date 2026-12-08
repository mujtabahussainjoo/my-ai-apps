import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import "@/tests-setup";

// jsdom lacks scrollIntoView
beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn();
});
import { beforeAll, describe, expect, it, vi } from "vitest";

import { ChatWindow } from "@/components/chat-window";
import { useChat } from "@/hooks/use-chat";

const CONFIG = {
  store_name: "Widget Store",
  primary_color: "#4f46e5",
  welcome_message: "Hi! How can we help?",
  agent_name: "Assistant",
};

describe("ChatWindow", () => {
  it("renders the welcome message and header", () => {
    const fakeChat = {
      config: CONFIG,
      messages: [
        { id: "welcome", role: "assistant", content: "Hi! How can we help?" },
        { id: "c1", role: "customer", content: "Where is my order?" },
        { id: "m1", role: "assistant", content: "Processing.", rating: null },
      ],
      isStreaming: false,
      error: null,
      send: vi.fn(),
      rate: vi.fn(),
      sessionId: "sess",
    };
    render(<ChatWindow chat={fakeChat as unknown as ReturnType<typeof useChat>} open onClose={() => {}} />);
    expect(screen.getByText("Assistant")).toBeInTheDocument();
    expect(screen.getByText("Where is my order?")).toBeInTheDocument();
    expect(screen.getByText("Processing.")).toBeInTheDocument();
  });

  it("sends a message through the form", async () => {
    const send = vi.fn().mockResolvedValue(undefined);
    const fakeChat = {
      config: CONFIG,
      messages: [],
      isStreaming: false,
      error: null,
      send,
      rate: vi.fn(),
      sessionId: "sess",
    };
    render(<ChatWindow chat={fakeChat as unknown as ReturnType<typeof useChat>} open onClose={() => {}} />);
    const input = screen.getByLabelText("Type a message");
    fireEvent.change(input, { target: { value: "Hello" } });
    fireEvent.click(screen.getByLabelText("Send message"));
    await waitFor(() => expect(send).toHaveBeenCalledWith("Hello"));
  });

  it("allows feedback on assistant messages", async () => {
    const rate = vi.fn().mockResolvedValue(undefined);
    const fakeChat = {
      config: CONFIG,
      messages: [{ id: "m1", role: "assistant", content: "Answer", rating: null }],
      isStreaming: false,
      error: null,
      send: vi.fn(),
      rate,
      sessionId: "sess",
    };
    render(<ChatWindow chat={fakeChat as unknown as ReturnType<typeof useChat>} open onClose={() => {}} />);
    fireEvent.click(screen.getByLabelText("Helpful"));
    await waitFor(() => expect(rate).toHaveBeenCalledWith("m1", 1));
  });

  it("does not render when closed", () => {
    const fakeChat = {
      config: CONFIG, messages: [], isStreaming: false, error: null,
      send: vi.fn(), rate: vi.fn(), sessionId: "sess",
    };
    const { container } = render(
      <ChatWindow chat={fakeChat as unknown as ReturnType<typeof useChat>} open={false} onClose={() => {}} />,
    );
    expect(container.querySelector(".spw-window")).toBeNull();
  });
});

describe("collect-details form", () => {
  const FORM_MESSAGE = {
    id: "m2",
    role: "assistant",
    content: "To find your order I need a few details.",
    required_details: [
      { key: "name", label: "Name", type: "text", placeholder: "Your full name", required: false },
      { key: "email", label: "Email", type: "email", placeholder: "you@example.com", required: true },
    ],
  };

  function formChat(send: ReturnType<typeof vi.fn>) {
    return {
      config: CONFIG,
      messages: [FORM_MESSAGE],
      isStreaming: false,
      error: null,
      send,
      rate: vi.fn(),
      sessionId: "sess",
    };
  }

  it("renders labeled inputs for required_details", () => {
    render(
      <ChatWindow chat={formChat(vi.fn()) as unknown as ReturnType<typeof useChat>} open onClose={() => {}} />,
    );
    expect(screen.getByText("Name")).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Submit" })).toBeInTheDocument();
  });

  it("submits structured details with labeled display text", async () => {
    const send = vi.fn().mockResolvedValue(undefined);
    render(
      <ChatWindow chat={formChat(send) as unknown as ReturnType<typeof useChat>} open onClose={() => {}} />,
    );
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Mujtaba" } });
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "m@example.io" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit" }));
    await waitFor(() =>
      expect(send).toHaveBeenCalledWith("Name: Mujtaba\nEmail: m@example.io", {
        name: "Mujtaba",
        email: "m@example.io",
      }),
    );
  });

  it("does not submit with empty fields", async () => {
    const send = vi.fn();
    render(
      <ChatWindow chat={formChat(send) as unknown as ReturnType<typeof useChat>} open onClose={() => {}} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Submit" }));
    await waitFor(() => expect(send).not.toHaveBeenCalled());
  });
});

describe("quick-reply chips", () => {
  const CHIPS = [
    { label: "Create a support ticket", type: "action", intent: "create_ticket" },
    { label: "What is your return policy?", type: "prompt", intent: "return_policy" },
  ];

  it("renders suggestions as clickable chips and sends on click", async () => {
    const send = vi.fn().mockResolvedValue(undefined);
    const fakeChat = {
      config: CONFIG,
      messages: [
        {
          id: "m1",
          role: "assistant",
          content: "However, for privacy and security reasons…",
          suggestions: CHIPS,
        },
      ],
      isStreaming: false,
      error: null,
      send,
      rate: vi.fn(),
      sessionId: "sess",
    };
    render(<ChatWindow chat={fakeChat as unknown as ReturnType<typeof useChat>} open onClose={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Create a support ticket" }));
    await waitFor(() => expect(send).toHaveBeenCalledWith("Create a support ticket"));
  });

  it("hides chips while streaming (duplicate prevention)", () => {
    const send = vi.fn();
    const fakeChat = {
      config: CONFIG,
      messages: [{ id: "m1", role: "assistant", content: "…", suggestions: CHIPS }],
      isStreaming: true,
      error: null,
      send,
      rate: vi.fn(),
      sessionId: "sess",
    };
    render(<ChatWindow chat={fakeChat as unknown as ReturnType<typeof useChat>} open onClose={() => {}} />);
    expect(screen.queryByRole("button", { name: "Create a support ticket" })).not.toBeInTheDocument();
    expect(send).not.toHaveBeenCalled();
  });

  it("shows conversation starters on the welcome bubble", () => {
    const fakeChat = {
      config: CONFIG,
      messages: [
        {
          id: "welcome",
          role: "assistant",
          content: "Hi! How can we help?",
          suggestions: [
            { label: "Track my order", type: "prompt", intent: "order_tracking" },
            { label: "Find products", type: "prompt", intent: null },
          ],
        },
      ],
      isStreaming: false,
      error: null,
      send: vi.fn(),
      rate: vi.fn(),
      sessionId: "sess",
    };
    render(<ChatWindow chat={fakeChat as unknown as ReturnType<typeof useChat>} open onClose={() => {}} />);
    expect(screen.getByRole("button", { name: "Track my order" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Find products" })).toBeInTheDocument();
  });
});
