#!/usr/bin/env bash
# Smoke test of a deployed Mirra through Caddy (plan C11 section 5). Read-only: it creates
# nothing. Runs from the VPS (deploy.sh calls it) or from any machine with curl.
#
#   smoke.sh <domain>           e.g. smoke.sh mirra.example.vn
#
# SMOKE_INSECURE=1 accepts an untrusted certificate (Let's Encrypt staging); the TLS check then
# fails on purpose, so the run still ends in FAIL until a trusted certificate is in place.
# pass and fail always return 0, so `test && pass || fail` is an if-then-else here.
# shellcheck disable=SC2015
set -uo pipefail

DOMAIN="${1:-${DOMAIN:-}}"
[[ -n "$DOMAIN" ]] || { echo "usage: $0 <domain>" >&2; exit 2; }
SITE="https://$DOMAIN"
MEDIA="https://media.$DOMAIN"
CURL=(curl -sS --max-time 20 --retry 2 --retry-delay 2)
[[ "${SMOKE_INSECURE:-0}" == 1 ]] && CURL+=(-k)
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
failures=0

pass() { printf 'PASS  %s\n' "$1"; }
fail() { printf 'FAIL  %s%s\n' "$1" "${2:+ ($2)}"; failures=$((failures + 1)); }

# fetch NAME URL [curl args...]: body in $WORK/NAME.body, headers in $WORK/NAME.head; prints the
# status code (000 when the request itself failed).
fetch() {
  local name="$1" url="$2"
  shift 2
  : >"$WORK/$name.body"; : >"$WORK/$name.head"
  "${CURL[@]}" -o "$WORK/$name.body" -D "$WORK/$name.head" -w '%{http_code}' "$@" "$url" 2>"$WORK/$name.err" || true
}

header() { grep -i "^$2:" "$WORK/$1.head" | tail -n 1 | cut -d: -f2- | tr -d '\r' | sed 's/^ *//'; }

expect() {  # expect LABEL WANT GOT [detail]
  if [[ "$3" == "$2" ]]; then pass "$1"; else fail "$1" "want $2, got $3${4:+; $4}"; fi
}

# 1. TLS: a certificate the system trusts, for both hosts, and HTTP redirected to HTTPS.
for host in "$DOMAIN" "media.$DOMAIN"; do
  if curl -sS --max-time 20 -o /dev/null "https://$host/" 2>"$WORK/tls.err"; then
    pass "TLS certificate of $host is trusted"
  else
    fail "TLS certificate of $host is trusted" "$(tr -d '\n' <"$WORK/tls.err")"
  fi
done
if command -v openssl >/dev/null; then
  expiry="$(openssl s_client -connect "$DOMAIN:443" -servername "$DOMAIN" </dev/null 2>/dev/null \
    | openssl x509 -noout -enddate 2>/dev/null | cut -d= -f2)"
  [[ -n "$expiry" ]] && pass "certificate valid until $expiry" || fail "read the certificate expiry"
fi
code="$(curl -sS --max-time 20 -o /dev/null -w '%{http_code}' "http://$DOMAIN/" 2>/dev/null || true)"
expect "http:// redirects to https://" 308 "$code"

# 2. Home page (web through Caddy) and the security headers.
code="$(fetch home "$SITE/")"
expect "GET / (home page)" 200 "$code"
grep -qi '<html' "$WORK/home.body" && pass "home page is HTML" || fail "home page is HTML"
[[ -n "$(header home strict-transport-security)" ]] && pass "HSTS header" || fail "HSTS header"
[[ "$(header home x-content-type-options)" == nosniff ]] && pass "nosniff header" || fail "nosniff header"
if [[ -n "$(header home content-security-policy)" ]]; then
  pass "CSP enforced"
elif [[ -n "$(header home content-security-policy-report-only)" ]]; then
  pass "CSP report-only (switch CSP_HEADER to enforce after staging)"
else
  fail "CSP header"
fi
[[ -z "$(header home server)" ]] && pass "no Server header" || fail "no Server header" "$(header home server)"

# 3. core-api: catalog and JWKS.
code="$(fetch categories "$SITE/api/v1/categories")"
expect "GET /api/v1/categories" 200 "$code"
code="$(fetch jwks "$SITE/api/v1/.well-known/jwks.json")"
expect "GET /api/v1/.well-known/jwks.json" 200 "$code"
grep -q '"RS256"' "$WORK/jwks.body" && pass "JWKS publishes an RS256 key" || fail "JWKS publishes an RS256 key"

# 4. ai-service through Caddy: /health stays internal, so ask a route that needs a login and
# expect ai's own RFC 9457 answer.
code="$(fetch ai "$SITE/ai/v1/tryon/consent")"
expect "GET /ai/v1/tryon/consent without a token answers 401" 401 "$code"
grep -q 'UNAUTHENTICATED' "$WORK/ai.body" && pass "ai-service answered (problem+json)" \
  || fail "ai-service answered (problem+json)" "$(head -c 200 "$WORK/ai.body")"

# 5. Media host: one product photo, read-only, no listing, nothing internal.
code="$(fetch products "$SITE/api/v1/products")"
expect "GET /api/v1/products" 200 "$code"
photo="$(grep -o "$MEDIA/products/[^\"]*" "$WORK/products.body" | head -n 1)"
if [[ -n "$photo" ]]; then
  code="$(fetch photo "$photo")"
  expect "GET a product photo from media.$DOMAIN" 200 "$code"
  [[ "$(header photo content-type)" == image/* ]] && pass "photo is an image" \
    || fail "photo is an image" "$(header photo content-type)"
  code="$(fetch put "$MEDIA/products/smoke-test.txt" -X PUT --data-binary smoke)"
  expect "PUT on media.$DOMAIN is refused" 405 "$code"
else
  fail "a product photo URL on media.$DOMAIN in /api/v1/products" "catalog empty or MINIO_PUBLIC_ENDPOINT wrong"
fi
code="$(fetch listing "$MEDIA/products/")"
expect "bucket listing is closed" 403 "$code"
code="$(fetch tryon "$MEDIA/tryon/")"
expect "private bucket tryon is closed" 403 "$code"
code="$(fetch minio "$MEDIA/minio/health/live")"
expect "MinIO internals are hidden" 404 "$code"

# 6. Service-to-service routes never leave the Docker network (B5 2-5).
code="$(fetch internal "$SITE/internal/v1/usage/summary")"
expect "GET /internal/v1/... answers 404" 404 "$code"

echo
if ((failures)); then
  echo "smoke: $failures check(s) failed"
  exit 1
fi
echo "smoke: all checks passed"
