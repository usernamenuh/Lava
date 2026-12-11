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

const TOKEN_STORAGE_KEY = "lava_admin_access_token";

function readStoredToken(): string | undefined {
  try {
    const val = window.localStorage.getItem(TOKEN_STORAGE_KEY);
    return val && val.trim() ? val.trim() : undefined;
  } catch {
    return undefined;
  }
}

function writeStoredToken(token: string | undefined) {
  try {
    if (token) {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage failures in restricted browser environments.
  }
}

type Session = { admin?: Admin; reason?: "unauthorized" | "forbidden" };
type Auth = Session & {
  restoring: boolean;
  signIn: (credentials: { email: string; password: string }) => Promise<void>;
  signOut: () => void;
};

const AuthContext = createContext<Auth | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session>({});
  const [restoring, setRestoring] = useState<boolean>(() =>
    Boolean(readStoredToken()),
  );
  const client = useQueryClient();

  const clear = useCallback(
    (reason?: Session["reason"]) => {
      writeStoredToken(undefined);
      setApiSession(undefined);
      void client.cancelQueries();
      client.clear();
      setSession({ reason });
      setRestoring(false);
    },
    [client],
  );

  // Restore persisted admin session on full page reload
  useEffect(() => {
    const savedToken = readStoredToken();
    if (!savedToken) {
      setRestoring(false);
      return;
    }

    const controller = new AbortController();
    setApiSession(savedToken, clear);

    api
      .me(controller.signal)
      .then(({ user }) => {
        if (controller.signal.aborted) return;
        if (user.role !== "admin") {
          clear("forbidden");
          return;
        }
        setSession({ admin: user });
        setRestoring(false);
      })
      .catch((error) => {
        if (controller.signal.aborted) return;
        const kind =
          error instanceof ApiError &&
          (error.kind === "unauthorized" || error.kind === "forbidden")
            ? error.kind
            : undefined;
        clear(kind);
      });

    return () => {
      controller.abort();
    };
  }, [clear]);

  useEffect(() => () => setApiSession(undefined), []);

  async function signIn(credentials: { email: string; password: string }) {
    const { access_token: token } = await api.login(credentials);
    setApiSession(token, clear);
    try {
      const { user } = await api.me();
      if (user.role !== "admin")
        throw new ApiError("forbidden", "Akun ini tidak memiliki akses admin.");
      writeStoredToken(token);
      setSession({ admin: user });
      setRestoring(false);
    } catch (error) {
      writeStoredToken(undefined);
      setApiSession(undefined);
      throw error;
    }
  }

  return (
    <AuthContext.Provider
      value={{ ...session, restoring, signIn, signOut: () => clear() }}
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
