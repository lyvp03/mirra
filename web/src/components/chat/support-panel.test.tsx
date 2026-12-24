// SC-06 (ADR 0046): "Liên hệ nhân viên" in the shop's chat: hidden until the conversation has a
// message, the channels that are set, the support code fetched for this conversation, copied, and
// sent by e-mail with the code in the subject; refusals said by their code.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { SupportChannels } from "@/lib/catalog/settings";
import { fakeAi, MESSAGE, memoryStorage, newChat, refusal, SUPPORT_CODE } from "@/test/chat";
import { fakeCore, GUEST_ROUTES } from "@/test/core";
import { renderApp } from "@/test/render";

import vi_ from "../../../messages/vi.json";
import { ChatWidget } from "./chat-widget";

vi.mock("next/navigation", () => ({
  usePathname: () => "/",
  useRouter: () => ({ push: vi.fn() }),
}));

const t = vi_.chat.support;
const ALL: SupportChannels = {
  phone: "0912 345 678",
  zalo: "https://zalo.me/mirra",
  email: "cskh@mirra.vn",
  hours: "8:00–21:00 hằng ngày",
};
const NONE: SupportChannels = { phone: "", zalo: "", email: "", hours: "" };

const clipboard = { writeText: vi.fn<(text: string) => Promise<void>>() };
beforeEach(() => {
  clipboard.writeText.mockReset().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", { value: clipboard, configurable: true });
});
afterEach(() => {
  Object.defineProperty(navigator, "clipboard", { value: undefined, configurable: true });
});

const chatPanel = () => within(screen.getByRole("dialog", { name: "Mirra" }));
const control = () => chatPanel().queryByRole("button", { name: t.open });
const supportPanel = () => within(screen.getByRole("dialog", { name: t.title }));

async function chatting(
  support: SupportChannels | null = ALL,
  routes: Parameters<typeof fakeAi>[0] = {},
  said = true,
) {
  const api = fakeAi(routes);
  const { chat } = newChat(api, memoryStorage());
  renderApp(<ChatWidget support={support} />, fakeCore(GUEST_ROUTES), "vi", chat);
  fireEvent.click(await screen.findByRole("button", { name: "Hỏi Mirra" }));
  const field = chatPanel().getByRole("textbox", { name: "Nhắn cho Mirra" });
  await waitFor(() => expect(field).toBeEnabled());
  if (said) {
    fireEvent.change(field, { target: { value: "Đơn của mình giao sai size" } });
    fireEvent.click(chatPanel().getByRole("button", { name: "Gửi" }));
    await chatPanel().findByText("Chào bạn");
  }
  return { api, chat };
}

async function openSupport(...args: Parameters<typeof chatting>) {
  const made = await chatting(...args);
  fireEvent.click(await chatPanel().findByRole("button", { name: t.open }));
  await screen.findByRole("dialog", { name: t.title });
  return made;
}

describe("the chat's \"Liên hệ nhân viên\" (ADR 0046)", () => {
  it("is named exactly as the assistant's prompts quote it", () => {
    // role_customer.md and role_guest.md tell the customer to tap this label: renaming it here
    // must change the prompts too.
    expect(vi_.chat.support.open).toBe("Liên hệ nhân viên");
  });

  it("is hidden until the conversation has a message", async () => {
    await chatting(ALL, {}, false);
    expect(control()).not.toBeInTheDocument();

    const field = chatPanel().getByRole("textbox", { name: "Nhắn cho Mirra" });
    fireEvent.change(field, { target: { value: "Cho mình gặp nhân viên" } });
    fireEvent.click(chatPanel().getByRole("button", { name: "Gửi" }));
    await waitFor(() => expect(control()).toBeInTheDocument());
  });

  it("lists only the channels the shop has set, with their links, and asks for nothing yet", async () => {
    const { api } = await openSupport({ ...ALL, email: "", hours: "" });

    const channels = within(supportPanel().getByLabelText(t.channels));
    expect(channels.getByText(t.phone)).toBeInTheDocument();
    expect(channels.getByText(t.zalo)).toBeInTheDocument();
    expect(channels.queryByText(t.email)).not.toBeInTheDocument();
    expect(channels.queryByText(t.hours)).not.toBeInTheDocument();
    expect(supportPanel().getByRole("link", { name: "0912 345 678" })).toHaveAttribute("href", "tel:0912345678");
    expect(supportPanel().getByRole("link", { name: "https://zalo.me/mirra" })).toHaveAttribute(
      "href",
      "https://zalo.me/mirra",
    );
    expect(supportPanel().getByText(t.warning)).toBeInTheDocument();
    expect(supportPanel().queryByText(t.none)).not.toBeInTheDocument();
    expect(api.supportCode).not.toHaveBeenCalled();
  });

  it("says when no channel is set, and still offers the code", async () => {
    await openSupport(NONE);

    expect(supportPanel().getByText(t.none)).toBeInTheDocument();
    expect(supportPanel().queryByRole("link")).not.toBeInTheDocument();
    expect(supportPanel().getByRole("button", { name: t.get })).toBeEnabled();
  });

  it("says when the channels could not be read", async () => {
    await openSupport(null);

    expect(supportPanel().getByText(t.unknown)).toBeInTheDocument();
    expect(supportPanel().getByRole("button", { name: t.get })).toBeEnabled();
  });

  it("fetches the code of this conversation, shows it, copies it, and puts it in the e-mail", async () => {
    const { api } = await openSupport();

    fireEvent.click(supportPanel().getByRole("button", { name: t.get }));
    expect(await supportPanel().findByText(SUPPORT_CODE)).toBeInTheDocument();
    expect(api.supportCode).toHaveBeenCalledWith("session-1", MESSAGE(1));
    expect(supportPanel().queryByRole("button", { name: t.get })).not.toBeInTheDocument();

    fireEvent.click(supportPanel().getByRole("button", { name: t.copy }));
    expect(await supportPanel().findByText(t.copied)).toBeInTheDocument();
    expect(clipboard.writeText).toHaveBeenCalledWith(SUPPORT_CODE);

    const mail = supportPanel().getByRole("link", { name: t.mail });
    const href = mail.getAttribute("href")!;
    expect(href.startsWith("mailto:cskh@mirra.vn?subject=")).toBe(true);
    expect(decodeURIComponent(href.split("subject=")[1])).toBe(`Mirra – mã hỗ trợ ${SUPPORT_CODE}`);
  });

  it("offers no e-mail without an address, and says when copying failed", async () => {
    clipboard.writeText.mockRejectedValue(new Error("denied"));
    await openSupport({ ...ALL, email: "" });

    fireEvent.click(supportPanel().getByRole("button", { name: t.get }));
    await supportPanel().findByText(SUPPORT_CODE);
    expect(supportPanel().queryByRole("link", { name: t.mail })).not.toBeInTheDocument();
    fireEvent.click(supportPanel().getByRole("button", { name: t.copy }));
    expect(await supportPanel().findByText(t.copyFailed)).toBeInTheDocument();
  });

  it("says a refusal by its code, and lets the customer try again", async () => {
    const supportCode = vi
      .fn()
      .mockRejectedValueOnce(refusal(403, "FORBIDDEN"))
      .mockResolvedValueOnce(SUPPORT_CODE);
    await openSupport(ALL, { supportCode });

    fireEvent.click(supportPanel().getByRole("button", { name: t.get }));
    expect(await supportPanel().findByRole("alert")).toHaveTextContent(vi_.errors.FORBIDDEN);
    fireEvent.click(supportPanel().getByRole("button", { name: t.get }));
    expect(await supportPanel().findByText(SUPPORT_CODE)).toBeInTheDocument();
    expect(supportPanel().queryByRole("alert")).not.toBeInTheDocument();
  });
});
