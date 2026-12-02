// WPAC-02/03: what the profile, password and address forms check before sending.
import { describe, expect, it } from "vitest";

import { check } from "@/lib/auth/forms";

import {
  addressFormSchema,
  addressLine,
  passwordChangeSchema,
  profileSchema,
  searchUnits,
} from "./forms";

describe("profileSchema", () => {
  it("trims the name and turns an empty phone into null", () => {
    expect(check(profileSchema, { full_name: "  Thu Hà ", phone: " " }).data).toEqual({
      full_name: "Thu Hà",
      phone: null,
    });
  });

  it("refuses an empty name and a malformed phone", () => {
    expect(check(profileSchema, { full_name: " ", phone: "12ab" }).errors).toEqual({
      full_name: "fullNameRequired",
      phone: "phoneInvalid",
    });
  });
});

describe("passwordChangeSchema", () => {
  it("needs the current password, a long enough new one and the same one twice", () => {
    expect(
      check(passwordChangeSchema, {
        current_password: "",
        new_password: "short",
        confirm_password: "other",
      }).errors,
    ).toEqual({
      current_password: "passwordRequired",
      new_password: "passwordTooShort",
      confirm_password: "passwordMismatch",
    });
  });

  it("asks nothing of the current password's length", () => {
    const values = { current_password: "x", new_password: "long enough", confirm_password: "long enough" };
    expect(check(passwordChangeSchema, values).data).toEqual(values);
  });
});

describe("addressFormSchema", () => {
  const good = {
    receiver_name: " Nguyễn Thu Hà ",
    phone: "0912345678",
    province_code: "99",
    ward_code: "99001",
    street: " Số 12, ngõ 90 ",
    is_default: false,
  };

  it("cleans a good address", () => {
    expect(check(addressFormSchema, good).data).toEqual({
      ...good,
      receiver_name: "Nguyễn Thu Hà",
      street: "Số 12, ngõ 90",
    });
  });

  it("names each missing or wrong field", () => {
    expect(
      check(addressFormSchema, {
        receiver_name: "",
        phone: "",
        province_code: "",
        ward_code: "",
        street: "x".repeat(256),
        is_default: false,
      }).errors,
    ).toEqual({
      receiver_name: "receiverRequired",
      phone: "phoneRequired",
      province_code: "provinceRequired",
      ward_code: "wardRequired",
      street: "streetTooLong",
    });
    expect(check(addressFormSchema, { ...good, phone: "091 234" }).errors).toEqual({
      phone: "phoneInvalid",
    });
  });
});

describe("searchUnits", () => {
  const wards = [
    { code: "1", name: "Phường Hoàng Liệt" },
    { code: "2", name: "Phường Vĩnh Tuy" },
    { code: "3", name: "Xã Đông Anh" },
  ];

  it("finds a ward typed without accents, by every word", () => {
    expect(searchUnits(wards, "hoang liet")).toEqual([wards[0]]);
    expect(searchUnits(wards, "dong")).toEqual([wards[2]]);
    expect(searchUnits(wards, "  ")).toEqual(wards);
  });
});

it("writes an address on one line", () => {
  expect(
    addressLine({ street: "Số 12", ward_name: "Phường Hoàng Liệt", province_name: "Hà Nội" }),
  ).toBe("Số 12, Phường Hoàng Liệt, Hà Nội");
});
