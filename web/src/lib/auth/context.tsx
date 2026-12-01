"use client";

import {
  createContext,
  useContext,
  useEffect,
  useSyncExternalStore,
  type ReactNode,
} from "react";

import { coreApi, session, type ApiClient } from "@/lib/api";

import { RESTORING, type Session, type SessionState } from "./session";

/** The session and the client that carries it; replaced in tests. */
export type Auth = { session: Session; coreApi: ApiClient };

const AuthContext = createContext<Auth>({ session, coreApi });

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
