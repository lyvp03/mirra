"use server";

import { cookies } from "next/headers";

import { LOCALE_COOKIE, toLocale } from "./config";

const ONE_YEAR_SECONDS = 365 * 24 * 60 * 60;

export async function setLocale(locale: string): Promise<void> {
  (await cookies()).set(LOCALE_COOKIE, toLocale(locale), {
    path: "/",
    maxAge: ONE_YEAR_SECONDS,
    sameSite: "lax",
  });
}
