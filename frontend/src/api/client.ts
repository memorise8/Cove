import axios from "axios";
import { useAuthStore } from "../store/auth";

const api = axios.create({
  baseURL: "/api",
  withCredentials: true,
  headers: {
    "X-Requested-With": "XMLHttpRequest",
  },
});

let logoutInFlight = false;

api.interceptors.response.use(
  (res) => res,
  async (err) => {
    if (err.response?.status === 401) {
      useAuthStore.getState().clearAuth();
      if (!logoutInFlight) {
        logoutInFlight = true;
        try {
          await window.fetch("/api/auth/logout", {
            method: "POST",
            credentials: "include",
            headers: { "X-Requested-With": "XMLHttpRequest" },
          });
        } catch {
          // Ignore cleanup failures; local auth state is already cleared.
        } finally {
          logoutInFlight = false;
        }
      }
      if (window.location.pathname !== "/login") {
        window.location.assign("/login");
      }
    }
    return Promise.reject(err);
  }
);

export default api;
