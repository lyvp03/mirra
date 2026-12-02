// The page a user goes back to after signing in (`/login?next=`). Only a path of this site is
// followed: anything else could send the user to another site that looks like this one.

/** `value` when it is a path of this site, the home page otherwise. */
export function safeNext(value: string | string[] | undefined): string {
  if (typeof value !== "string" || !value.startsWith("/")) return "/";
  // "//host" and "/\host" are read by browsers as another site; control characters never belong.
  if (/^\/[/\\]/.test(value) || /[\u0000-\u001f\u007f]/.test(value)) return "/";
  try {
    const url = new URL(value, "http://mirra.invalid");
    return url.origin === "http://mirra.invalid" ? value : "/";
  } catch {
    return "/";
  }
}

/** The sign-in screen, coming back to `path` afterwards. */
export function loginHref(path: string): string {
  const next = safeNext(path);
  return next === "/" ? "/login" : `/login?next=${encodeURIComponent(next)}`;
}
