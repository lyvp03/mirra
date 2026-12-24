// The shop's contact channels as the chat's support panel lists them (ADR 0046). core-api checks
// each value when the Admin saves it; a value that still does not fit is shown as text, never
// turned into a link.
import type { SupportChannels } from "@/lib/catalog/settings";

export type ChannelKind = keyof SupportChannels;

export type Channel = {
  kind: ChannelKind;
  text: string;
  /** Where a press leads; `null`: text only (the hours, or a value that fits no link). */
  href: string | null;
};

// The patterns of `core_api/domain/settings.py`, without the empty value.
const PHONE = /^\+?\d[\d .]{6,18}\d$/;
const ZALO_LINK = /^https:\/\/zalo\.me\/[^\s"'<>]+$/;
// Stricter than core: nothing that would start a query or a fragment of the `mailto:` address.
const EMAIL = /^[^@\s?&#]+@[^@\s?&#]+\.[^@\s?&#]+$/;

const digits = (phone: string) => phone.replace(/[ .]/g, "");

function link(kind: ChannelKind, value: string): string | null {
  switch (kind) {
    case "phone":
      return PHONE.test(value) ? `tel:${digits(value)}` : null;
    case "zalo":
      if (ZALO_LINK.test(value)) return value;
      return PHONE.test(value) ? `https://zalo.me/${digits(value).replace(/^\+/, "")}` : null;
    case "email":
      return EMAIL.test(value) ? `mailto:${value}` : null;
    case "hours":
      return null;
  }
}

const ORDER: ChannelKind[] = ["phone", "zalo", "email", "hours"];

/** The channels the shop has set, in a fixed order; an empty one is left out. */
export function contactChannels(channels: SupportChannels): Channel[] {
  return ORDER.filter((kind) => channels[kind].trim() !== "").map((kind) => {
    const text = channels[kind].trim();
    return { kind, text, href: link(kind, text) };
  });
}

/** An e-mail to the shop whose subject carries the code; `null` without a usable address. */
export function supportMailto(email: string, subject: string): string | null {
  const address = email.trim();
  if (!EMAIL.test(address)) return null;
  return `mailto:${address}?subject=${encodeURIComponent(subject)}`;
}
