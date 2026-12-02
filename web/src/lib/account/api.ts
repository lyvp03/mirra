// The profile and address routes of core-api (B5 3-1, plan C4 section 2).
import type { ApiClient } from "@/lib/api/client";
import { userSchema, type User } from "@/lib/auth/schemas";

import {
  addressListSchema,
  addressSchema,
  unitListSchema,
  type Address,
  type AddressInput,
  type AdminUnit,
  type ProfileInput,
} from "./schemas";

const TIMEOUT_MS = 15_000;

export type AccountApi = ReturnType<typeof createAccountApi>;

/** @param client core-api with the session's access token (public routes need none). */
export function createAccountApi(client: ApiClient) {
  const signal = () => AbortSignal.timeout(TIMEOUT_MS);
  const address = (id: string) => `/me/addresses/${encodeURIComponent(id)}`;
  return {
    /** E-mail stays as it is; `phone: null` clears the phone. */
    updateProfile: (input: ProfileInput): Promise<User> =>
      client.request("/me", { method: "PATCH", body: input, schema: userSchema, signal: signal() }),
    async listAddresses(): Promise<Address[]> {
      const answer = await client.request("/me/addresses", {
        schema: addressListSchema,
        signal: signal(),
      });
      return answer.items;
    },
    addAddress: (input: AddressInput): Promise<Address> =>
      client.request("/me/addresses", {
        method: "POST",
        body: input,
        schema: addressSchema,
        signal: signal(),
      }),
    /** Only the fields sent change; province and ward go together. */
    updateAddress: (id: string, change: Partial<AddressInput>): Promise<Address> =>
      client.request(address(id), {
        method: "PATCH",
        body: change,
        schema: addressSchema,
        signal: signal(),
      }),
    deleteAddress: (id: string): Promise<void> =>
      client.request(address(id), { method: "DELETE", signal: signal() }),
    async provinces(): Promise<AdminUnit[]> {
      const answer = await client.request("/provinces", {
        schema: unitListSchema,
        signal: signal(),
      });
      return answer.items;
    },
    async wards(province: string): Promise<AdminUnit[]> {
      const answer = await client.request(`/provinces/${encodeURIComponent(province)}/wards`, {
        schema: unitListSchema,
        signal: signal(),
      });
      return answer.items;
    },
  };
}
