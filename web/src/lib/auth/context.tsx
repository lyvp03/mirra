"use client";

import {
  createContext,
  useContext,
  useEffect,
  useSyncExternalStore,
  type ReactNode,
} from "react";

import { aiApi, coreApi, session, type ApiClient } from "@/lib/api";

import { RESTORING, type Session, type SessionState } from "./session";

/**
 * The session and the clients that carry it; replaced in tests. `aiApi` is ai-service with the
 * same session (the staff's product drafts); the app's own one when left out.
 */
export type Auth = { session: Session; coreApi: ApiClient; aiApi?: ApiClient };

const AuthContext = createContext<Auth>({ session, coreApi, aiApi });

export function AuthProvider({ value, children }: { value?: Auth; children: ReactNode }) {
  const inherited = useContext(AuthContext);
  const auth = value ?? inherited;
  useEffect(() => {
    void auth.session.restore(); // never fails
  }, [auth.session]);
  return <AuthContext value={auth}>{children}</AuthContext>;
}

export function useAuth(): Auth {
  return useContext(AuthContext);
}

/** `restoring` on the server and until the refresh cookie has been tried. */
export function useSession(): SessionState {
  const { session } = useAuth();
  return useSyncExternalStore(session.subscribe, session.getState, () => RESTORING);
}
