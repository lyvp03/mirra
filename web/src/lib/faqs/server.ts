// Read on the server like the catalog: for the visitor, with no session, and never kept between
// requests, so what staff change is shown at once.
import { cache } from "react";

import { read } from "@/lib/catalog/server";

import { faqListSchema } from "./schemas";

/** The active questions and policies. */
export const getFaqs = cache(async () => (await read("/faqs", faqListSchema)).items);
