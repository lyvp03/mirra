// What an answer sets in bold (the owner, 2026-12-23: "hiển thị nổi bật tên sp và các thông tin cần thiết").
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { ChatCard } from "@/lib/chat/schemas";

import { Highlighted, named, namesIn } from "./highlight";

const bold = (container: HTMLElement) =>
  [...container.querySelectorAll("strong")].map((node) => node.textContent);

describe("the bold in an answer", () => {
  it("sets the names, amounts and sizes in bold and nothing else", () => {
    const text =
      "Simone Maxi Dress, giá khuyến mãi 1.190.000đ. Evelyn Midi Dress giá 1.090.000 đ. Cả hai có size S, M, L.";
    const { container } = render(
      <p>
        <Highlighted text={text} names={["Simone Maxi Dress", "Evelyn Midi Dress"]} />
      </p>,
    );

    expect(bold(container)).toEqual([
      "Simone Maxi Dress",
      "1.190.000đ",
      "Evelyn Midi Dress",
      "1.090.000 đ",
      "size S, M, L",
    ]);
    // The words between are untouched, in order.
    expect(container.textContent).toBe(text);
  });

  it("prefers the longer name and ignores names that no card carries", () => {
    const { container } = render(
      <p>
        <Highlighted
          text="Mirra chọn Poppy Skirt Be, hoặc Poppy Skirt, còn Lạ Dress thì không."
          names={["Poppy Skirt", "Poppy Skirt Be"]}
        />
      </p>,
    );

    expect(bold(container)).toEqual(["Poppy Skirt Be", "Poppy Skirt"]);
  });

  it("never reads the text as markup, and a name with symbols is only text", () => {
    const text = "<b>đậm</b> **đậm** [a](http://evil.test) Mix (A+B) Dress";
    const { container } = render(
      <p>
        <Highlighted text={text} names={["Mix (A+B) Dress"]} />
      </p>,
    );

    expect(container.querySelector("b, a")).toBeNull();
    expect(bold(container)).toEqual(["Mix (A+B) Dress"]);
    expect(container.textContent).toBe(text);
  });

  it("takes the names from the products and the outfits of a turn", () => {
    const item = {
      product_id: "p",
      slug: "s",
      thumbnail_url: "",
      price: 1,
      sale_price: null,
      in_stock: true,
    };
    const cards = [
      {
        type: "products",
        action: "view",
        items: [{ ...item, name: "Naomi Midi Dress" }],
      },
      {
        type: "outfit",
        outfit_id: "o",
        sets: [
          {
            index: 0,
            reason: "",
            items: [{ name: "Lulu Tee" }, { name: "Molly Skirt" }],
          },
        ],
      },
      { type: "orders" },
    ] as unknown as ChatCard[];

    expect(namesIn(cards)).toEqual(["Naomi Midi Dress", "Lulu Tee", "Molly Skirt"]);
  });
});

describe("the products a card shows", () => {
  const items = ["Diana Maxi Dress", "Naomi Midi Dress", "Angelica Maxi Dress"].map((name) => ({
    name,
  }));

  it("keeps the ones the answer names, in the order it names them", () => {
    const said = "Mirra chọn Angelica Maxi Dress, hoặc Diana Maxi Dress cho tiệc ban ngày.";

    expect(named(items, said).map((item) => item.name)).toEqual([
      "Angelica Maxi Dress",
      "Diana Maxi Dress",
    ]);
  });

  it("shows them all when the answer names none, or is not whole yet", () => {
    expect(named(items, "Bạn thích dáng nào?")).toHaveLength(3);
    expect(named(items, undefined)).toHaveLength(3);
    expect(named(items, "")).toHaveLength(3);
  });
});
