// WID-02: what the account forms accept before anything is sent.
import { describe, expect, it } from "vitest";

import { ApiError } from "@/lib/api/errors";

import {
  check,
  lockTime,
  loginSchema,
  newPasswordSchema,
  refusedFields,
  registerSchema,
} from "./forms";

const VALID = {
  full_name: "Nguyễn Thu Hà",
  email: "thuha.ng@gmail.com",
  phone: "",
  password: "matkhau12",
  confirm_password: "matkhau12",
  accept_terms: true,
};

function problems(changes: Partial<typeof VALID>) {
  return check(registerSchema, { ...VALID, ...changes }).errors;
}

describe("register", () => {
  it("accepts a complete form and trims what core-api trims", () => {
    const checked = check(registerSchema, {
      ...VALID,
      full_name: "  Hà  ",
      email: " thuha.ng@gmail.com ",
      phone: " +84912345678 ",
    });

    expect(checked.data).toMatchObject({
      full_name: "Hà",
      email: "thuha.ng@gmail.com",
      phone: "+84912345678",
      password: "matkhau12",
    });
  });

  it("names every empty field at once", () => {
    const errors = problems({
      full_name: " ",
      email: "",
      password: "",
      confirm_password: "x",
      accept_terms: false,
    });

    expect(errors).toEqual({
      full_name: "fullNameRequired",
      email: "emailRequired",
      password: "passwordTooShort",
      confirm_password: "passwordMismatch",
      accept_terms: "termsRequired",
    });
  });

  it.each(["ha", "ha@gmail", "ha ng@gmail.com", "ha@@gmail.com"])("refuses %s", (email) => {
    expect(problems({ email })).toEqual({ email: "emailInvalid" });
  });

  // The pattern of core-api: dots join two parts, so none leads, ends or follows another.
  it.each([
    "ha..ng@gmail.com",
    ".ha@gmail.com",
    "ha.@gmail.com",
    "ha@.gmail.com",
    "ha@gmail..com",
    "ha@gmail.com.",
    "ha,ng@gmail.com",
    "<ha@gmail.com>",
    "ha\u0000@gmail.com",
  ])("refuses %j as core-api does", (email) => {
    expect(problems({ email })).toEqual({ email: "emailInvalid" });
  });

  it.each(["h.a.ng@mail.gmail.com.vn", "ha+shop@gmail.com", "nguyễn@thư.vn"])(
    "accepts %s",
    (email) => {
      expect(problems({ email })).toBeNull();
    },
  );

  it.each(["123456789", "+84912345678", "0912345678"])("accepts the phone %s", (phone) => {
    expect(problems({ phone })).toBeNull();
  });

  it.each(["12345678", "0912 345 678", "09123456789012345", "phone"])(
    "refuses the phone %s",
    (phone) => {
      expect(problems({ phone })).toEqual({ phone: "phoneInvalid" });
    },
  );

  it.each([
    ["a".repeat(7), "passwordTooShort"],
    ["a".repeat(8), null],
    ["a".repeat(128), null],
    ["a".repeat(129), "passwordTooLong"],
    ["🌸".repeat(4), "passwordTooShort"], // four characters, as core-api counts them
    ["🌸".repeat(128), null],
  ])("measures the password %s in characters", (password, problem) => {
    const errors = problems({ password, confirm_password: password });
    expect(errors).toEqual(problem && { password: problem });
  });
});

describe("login and new password", () => {
  it("does not judge the length of an existing password", () => {
    expect(check(loginSchema, { email: "a@b.vn", password: "x" }).errors).toBeNull();
    expect(check(loginSchema, { email: "a@b.vn", password: "" }).errors).toEqual({
      password: "passwordRequired",
    });
  });

  it("wants the new password twice", () => {
    const values = { new_password: "matkhaumoi1", confirm_password: "matkhaumoi" };
    expect(check(newPasswordSchema, values).errors).toEqual({
      confirm_password: "passwordMismatch",
    });
  });
});

describe("refusedFields", () => {
  const error = new ApiError("VALIDATION_ERROR", 422, [
    { field: "email", message: "String should match pattern" },
    { field: "toString", message: "unknown" },
  ]);

  it("maps the known fields to our texts", () => {
    expect(refusedFields(error, { email: "emailInvalid" })).toEqual({ email: "emailInvalid" });
  });

  it("says nothing about other errors", () => {
    expect(refusedFields(new ApiError("EMAIL_TAKEN", 409), { email: "emailInvalid" })).toEqual({});
  });
});

describe("lockTime", () => {
  const local = (hours: number, minutes: number, seconds = 0) =>
    new Date(2026, 11, 1, hours, minutes, seconds).toISOString();

  it("shows the device's clock", () => {
    expect(lockTime(local(15, 42), "vi")).toBe("15:42");
    expect(lockTime(local(0, 5), "en")).toBe("00:05");
  });

  it("rounds up, so the lock is over at the time shown", () => {
    expect(lockTime(local(15, 41, 1), "vi")).toBe("15:42");
  });

  it.each([undefined, 12, "soon"])("gives nothing for %s", (value) => {
    expect(lockTime(value, "vi")).toBeNull();
  });
});
