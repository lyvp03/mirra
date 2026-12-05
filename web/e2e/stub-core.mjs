// A stand-in for core-api for the pages Next renders on the server, which Playwright cannot
// intercept. It answers the public catalog routes (B5 3-2) and serves the product photos.
// Run: `node e2e/stub-core.mjs` with STUB_PORT.
import { createServer } from "node:http";
import { pathToFileURL } from "node:url";

import {
  BROKEN_SEARCH,
  BROKEN_VISITOR,
  buildCatalog,
  CATEGORIES,
  drawPhoto,
  FAQS,
  queryProducts,
  REVIEWS,
  reviewPage,
  SETTINGS,
} from "../src/test/catalog-data.mjs";

/**
 * `data` is `{categories, products, settings, faqs, reviews}`; `photo(path)` answers
 * `/media/<path>` with `{type, body}` or null. `GET /__requests` lists what was asked and for which visitor.
 */
export function createStubCore(data, photo) {
  const requests = [];
  return createServer((request, response) => {
    const url = new URL(request.url, "http://stub");
    const send = (status, body, type = "application/json") => {
      response.writeHead(status, { "Content-Type": type });
      response.end(typeof body === "string" || Buffer.isBuffer(body) ? body : JSON.stringify(body));
    };
    const problem = (status, code) =>
      send(status, { code, status }, "application/problem+json");

    if (url.pathname === "/health") return send(200, { status: "ok" });
    if (url.pathname === "/__requests") return send(200, requests);
    if (url.pathname.startsWith("/media/")) {
      const answer = photo(decodeURIComponent(url.pathname.slice("/media/".length)));
      return answer ? send(200, answer.body, answer.type) : problem(404, "NOT_FOUND");
    }

    const path = url.pathname.replace("/api/v1", "");
    requests.push({
      path: `${path}${url.search}`,
      forwardedFor: request.headers["x-forwarded-for"] ?? null,
      authorization: request.headers.authorization ?? null,
    });
    if (path === "/categories") return send(200, { items: data.categories });
    if (path === "/settings/public") return send(200, { settings: data.settings });
    if (path === "/faqs") {
      // A visitor for whom this part of core-api is broken, to show the error screen.
      if (request.headers["x-forwarded-for"] === BROKEN_VISITOR) {
        return problem(500, "INTERNAL_ERROR");
      }
      return send(200, { items: data.faqs ?? [] });
    }
    if (path === "/products") {
      if (url.searchParams.get("q") === BROKEN_SEARCH) return problem(500, "INTERNAL_ERROR");
      return send(200, queryProducts(data.products, url.searchParams));
    }
    // A product's visible reviews (plan C9 section 2): page 1 is read while rendering S04.
    const reviewed = /^\/products\/([^/]+)\/reviews$/.exec(path)?.[1];
    if (reviewed) {
      const page = Number(url.searchParams.get("page") ?? 1);
      const size = Number(url.searchParams.get("page_size") ?? 20);
      return send(200, reviewPage(decodeURIComponent(reviewed), page, size, data.reviews));
    }
    const slug = /^\/products\/([^/]+)$/.exec(path)?.[1];
    const product = slug && data.products.find((item) => item.slug === decodeURIComponent(slug));
    return product ? send(200, product) : problem(404, "NOT_FOUND");
  });
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) {
  const port = Number(process.env.STUB_PORT ?? 3201);
  const products = buildCatalog(`http://127.0.0.1:${port}/media`);
  const data = { categories: CATEGORIES, products, settings: SETTINGS, faqs: FAQS, reviews: REVIEWS };
  createStubCore(data, (path) => ({ type: "image/svg+xml", body: drawPhoto(path) })).listen(
    port,
    "127.0.0.1",
  );
}
