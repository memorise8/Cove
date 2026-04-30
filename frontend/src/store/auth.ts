import { create } from "zustand";

interface User {
  id: number;
  username: string;
  display_name: string;
  is_admin: boolean;
}

interface AuthState {
  user: User | null;
  ready: boolean;
  setUser: (user: User | null) => void;
  setReady: (ready: boolean) => void;
  clearAuth: () => void;
}

export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  ready: false,
  setUser: (user) => set({ user }),
  setReady: (ready) => set({ ready }),
  clearAuth: () => set({ user: null, ready: true }),
}));
