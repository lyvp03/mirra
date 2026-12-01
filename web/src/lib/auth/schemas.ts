import { z } from "zod";

// Answers of core-api (B5 3-1).

export const userSchema = z.object({
  id: z.string(),
  email: z.string(),
  full_name: z.string(),
  phone: z.string().nullable(),
  role: z.enum(["CUSTOMER", "STAFF", "ADMIN"]),
  email_verified: z.boolean(),
});

export type User = z.infer<typeof userSchema>;

export const tokenSchema = z.object({
  access_token: z.string().min(1),
  expires_in: z.number().positive(),
});

export type AccessTokenAnswer = z.infer<typeof tokenSchema>;
