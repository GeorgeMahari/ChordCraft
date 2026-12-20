import { create } from "zustand";
import { api } from "../lib/api";
import type { User } from "../lib/types";

/** Current user, resolved from the HttpOnly session cookie via /api/auth/me. */
interface AuthState {
  user: User | null;
  status: "loading" | "ready";
  refresh: () => Promise<void>;
  login: (login: string, password: string) => Promise<User>;
  register: (username: string, email: string, password: string) => Promise<User>;
  logout: () => Promise<void>;
  setUser: (user: User) => void;
}

export const useAuth = create<AuthState>()((set) => ({
  user: null,
  status: "loading",
  refresh: async () => {
    try {
      const user = await api<User | null>("/api/auth/me");
      set({ user, status: "ready" });
    } catch {
      set({ user: null, status: "ready" });
    }
  },
  login: async (login, password) => {
    const user = await api<User>("/api/auth/login", { body: { login, password } });
    set({ user, status: "ready" });
    return user;
  },
  register: async (username, email, password) => {
    const user = await api<User>("/api/auth/register", { body: { username, email, password } });
    set({ user, status: "ready" });
    return user;
  },
  logout: async () => {
    await api("/api/auth/logout", { method: "POST" });
    set({ user: null });
  },
  setUser: (user) => set({ user }),
}));
