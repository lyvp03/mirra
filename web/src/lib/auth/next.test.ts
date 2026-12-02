// Where the sign-in screen sends a user afterwards (`?next=`): paths of this site only.
import { describe, expect, it } from "vitest";

import { loginHref, safeNext } from "./next";

describe("safeNext", () => {
  it.each([
    ["/account/profile", "/account/profile"],
    ["/cart?x=1#top", "/cart?x=1#top"],
    [undefined, "/"],
    ["", "/"],
    [["/a", "/b"], "/"],
    ["https://evil.test/", "/"],
    ["//evil.test/", "/"],
    ["/\\evil.test/", "/"],
    ["javascript:alert(1)", "/"],
    ["/line\nbreak", "/"],
    ["account", "/"],
  ])("%j goes to %j", (value, expected) => {
    expect(safeNext(value)).toBe(expected);
  });
});

describe("loginHref", () => {
  it("names the page to come back to, and nothing for the home page", () => {
    expect(loginHref("/account/addresses")).toBe("/login?next=%2Faccount%2Faddresses");
    expect(loginHref("/")).toBe("/login");
  });
});
