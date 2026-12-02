// `GET /faqs` of core-api (ADR 0017). It mirrors `core_api/src/core_api/schemas/faqs.py`.
import { z } from "zod";

export const faqListSchema = z.object({
  items: z.array(
    z.object({
      id: z.string(),
      kind: z.enum(["FAQ", "POLICY"]),
      question: z.string(),
      answer: z.string(), // plain text, as staff wrote it
      updated_at: z.string(),
    }),
  ),
});

export type Faq = z.infer<typeof faqListSchema>["items"][number];
