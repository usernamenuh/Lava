import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";
import type { ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import type { Admin } from "../../api/contracts";
import { api, ApiError, setApiSession } from "../../api/client";

type Session = { admin?: Admin; reason?: "unauthorized" | "forbidden" };
type Auth = Session & {
  signIn: (credentials: { email: string; password: string }) => Promise<void>;
  signOut: () => void;
};

const AuthContext = createContext<Auth | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session>({});
  const client = useQueryClient();
  const clear = useCallback(
    (reason?: Session["reason"]) => {
      setApiSession(undefined);
      void client.cancelQueries();
      client.clear();
      setSession({ reason });
    },
    [client],
  );

  useEffect(() => () => setApiSession(undefined), []);

  async function signIn(credentials: { email: string; password: string }) {
    const { access_token: token } = await api.login(credentials);
    setApiSession(token, clear);
    try {
      const { user } = await api.me();
      if (user.role !== "admin")
        throw new ApiError("forbidden", "Akun ini tidak memiliki akses admin.");
      setSession({ admin: user });
    } catch (error) {
      setApiSession(undefined);
      throw error;
    }
  }

  return (
    <AuthContext.Provider
      value={{ ...session, signIn, signOut: () => clear() }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error("AuthProvider is required");
  return value;
}
