import { createContext, useContext, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, request } from "../api";
import type { Auth } from "../api";

type SessionState = {
  auth: Auth | null; identity: Auth | null; expired: boolean; loading: boolean; error: unknown;
  login: (email: string, password: string) => Promise<boolean>; logout: () => Promise<void>; retry: () => void;
  buffers: Map<string, unknown>;
};
const SessionContext = createContext<SessionState | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const previous = useRef<Auth | null>(null);
  const [expired, setExpired] = useState(false);
  const buffers = useRef(new Map<string, unknown>()).current;
  const query = useQuery({ queryKey: ["session"], queryFn: async ({ signal }) => {
    try { return await request<Auth>("/auth/me", { signal }); }
    catch (error) { if (error instanceof ApiError && error.status === 401) return null; throw error; }
  }, staleTime: Infinity, refetchOnWindowFocus: false });
  const auth = query.data ?? null;
  if (auth) previous.current = auth;

  async function clearWorkspace() {
    await client.cancelQueries({ queryKey: ["workspace"] });
    client.removeQueries({ queryKey: ["workspace"] });
  }
  useEffect(() => {
    function expire() {
      if (!previous.current) return;
      setExpired(true);
      client.setQueryData(["session"], null);
      void clearWorkspace();
    }
    window.addEventListener("hr:session-expired", expire);
    return () => window.removeEventListener("hr:session-expired", expire);
  }, [client]);

  async function login(email: string, password: string) {
    const result = await request<Auth>("/auth/login", { method: "POST", body: { email, password } });
    const changedUser = previous.current !== null && previous.current.user.id !== result.user.id;
    await clearWorkspace();
    if (changedUser) buffers.clear();
    previous.current = result;
    client.setQueryData(["session"], result);
    setExpired(false);
    return changedUser;
  }
  async function logout() {
    if (!auth) return;
    await request("/auth/logout", { method: "POST", csrf: auth.csrf_token });
    await clearWorkspace();
    buffers.clear(); previous.current = null; setExpired(false);
    client.setQueryData(["session"], null);
  }
  return <SessionContext.Provider value={{ auth, identity: auth ?? (expired ? previous.current : null), expired, loading: query.isPending, error: query.error, login, logout, retry: () => { void query.refetch(); }, buffers }}>{children}</SessionContext.Provider>;
}
export function useSession() { const value = useContext(SessionContext); if (!value) throw new Error("Session provider is missing"); return value; }

export function useWorkspaceQuery<T>(path: string, allowed = true) {
  const session = useSession();
  return useQuery({ queryKey: ["workspace", session.identity?.user.id, path], queryFn: ({ signal }) => request<T>(path, { signal }), enabled: !!session.auth && allowed });
}
